"""Minimal HS256 bearer tokens and salted PBKDF2 hashes using the standard library.

This is deliberately a small, fixed-algorithm JWT implementation, not a general
JWT library. Production SSO can replace these functions without changing routes.
"""

import base64
import hashlib
import hmac
import json
import secrets
import time

from fastapi import HTTPException


def b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def unb64(value: str) -> bytes:
    return base64.b64decode(
        value + "=" * (-len(value) % 4), altchars=b"-_", validate=True
    )


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, 600_000)
    return f"pbkdf2_sha256$600000${b64(salt)}${b64(digest)}"


def verify_password(password: str, encoded: str) -> bool:
    try:
        algorithm, rounds, salt, expected = encoded.split("$")
        if algorithm != "pbkdf2_sha256" or int(rounds) != 600_000:
            return False
        digest = hashlib.pbkdf2_hmac(
            "sha256", password.encode(), unb64(salt), int(rounds)
        )
        return hmac.compare_digest(digest, unb64(expected))
    except (ValueError, TypeError):
        return False


class Tokens:
    def __init__(self, secret: str, ttl: int = 3600):
        self.secret = (secret or secrets.token_urlsafe(48)).encode()
        self.ttl = ttl
        self.dummy_hash = hash_password(secrets.token_hex(20))

    def issue(self, user_id: int) -> str:
        now = int(time.time())
        header = b64(b'{"alg":"HS256","typ":"JWT"}')
        payload = b64(
            json.dumps(
                {
                    "sub": str(user_id),
                    "iat": now,
                    "exp": now + self.ttl,
                    "iss": "smart-key-cabinet",
                    "aud": "cabinet-clients",
                },
                separators=(",", ":"),
            ).encode()
        )
        message = f"{header}.{payload}"
        return (
                message
                + "."
                + b64(hmac.new(self.secret, message.encode(), hashlib.sha256).digest())
        )

    def decode(self, token: str) -> dict:
        try:
            if len(token) > 4096:
                raise ValueError()
            header, payload, signature = token.split(".")
            expected = hmac.new(
                self.secret, f"{header}.{payload}".encode(), hashlib.sha256
            ).digest()
            if not hmac.compare_digest(expected, unb64(signature)):
                raise ValueError()
            if json.loads(unb64(header)) != {"alg": "HS256", "typ": "JWT"}:
                raise ValueError()
            claims = json.loads(unb64(payload))
            if (
                    claims["iss"] != "smart-key-cabinet"
                    or claims["aud"] != "cabinet-clients"
                    or claims["exp"] <= time.time()
                    or int(claims["sub"]) <= 0
            ):
                raise ValueError()
            return claims
        except (ValueError, TypeError, KeyError, UnicodeError):
            raise HTTPException(
                401,
                "Недействительный или просроченный сеанс",
                headers={"WWW-Authenticate": "Bearer"},
            )
