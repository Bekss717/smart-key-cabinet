"""REST APIs and authenticated WebSocket aliases for both client applications."""

import asyncio
import os
import time
from collections import defaultdict, deque
from typing import Annotated

from fastapi import (
    APIRouter,
    Depends,
    HTTPException,
    Query,
    Request,
    WebSocket,
    WebSocketDisconnect,
)
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from models import AccessLog, Alert, User
from pydantic import BaseModel, ConfigDict, Field, StrictBool, field_validator
from security import hash_password, verify_password
from service import iso
from sqlalchemy import or_, select
from sqlalchemy.exc import IntegrityError

router = APIRouter()
bearer = HTTPBearer(auto_error=False)


class Body(BaseModel):
    model_config = ConfigDict(extra="forbid")


class LoginBody(Body):
    username: str = Field(min_length=1, max_length=254)
    password: str = Field(min_length=1, max_length=256)


class RegisterBody(Body):
    full_name: str = Field(min_length=1, max_length=150)
    username: str = Field(min_length=3, max_length=80)
    email: str = Field(min_length=3, max_length=254)
    password: str = Field(min_length=8, max_length=256)

    @field_validator("full_name", "username", "email", mode="before")
    @classmethod
    def normalize(cls, value, info):
        if isinstance(value, str):
            value = value.strip()
            if info.field_name in {"username", "email"}:
                value = value.lower()
        return value

    @field_validator("email")
    @classmethod
    def valid_email(cls, value):
        import re

        if not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", value):
            raise ValueError("Укажите корректный адрес электронной почты")
        return value

    @field_validator("username")
    @classmethod
    def valid_username(cls, value):
        valid = all(c.isalnum() or c in "_.-" for c in value)
        if not valid:
            raise ValueError(
                "Укажите корректное имя пользователя или адрес электронной почты"
            )
        return value


@router.post("/register", status_code=201, include_in_schema=False)
@router.post("/api/auth/register", status_code=201)
async def register(body: RegisterBody, request: Request):
    request.app.state.login_limiter.check(
        request.client.host if request.client else "local"
    )
    password_hash = await asyncio.to_thread(hash_password, body.password)
    with request.app.state.db.Session() as db:
        # Never accept a client-supplied role. The unique constraint also handles races.
        # Legacy usernames may themselves be emails: avoid ambiguous login identifiers.
        if db.scalar(
                select(User.id).where(
                    or_(
                        User.username == body.email,
                        User.email == body.email,
                        User.username == body.username,
                    )
                )
        ):
            raise HTTPException(409, "Это имя пользователя или адрес почты уже занят")
        user = User(
            username=body.username,
            email=body.email,
            full_name=body.full_name,
            password_hash=password_hash,
            role="employee",
        )
        db.add(user)
        try:
            db.commit()
        except IntegrityError:
            db.rollback()
            raise HTTPException(
                409, "Это имя пользователя или адрес почты уже занят"
            ) from None
        return {
            "access_token": request.app.state.tokens.issue(user.id),
            "token_type": "bearer",
            "expires_in": request.app.state.tokens.ttl,
            "user": public_user(user),
        }


class KeyRequest(Body):
    slot_number: int = Field(gt=0, le=256, strict=True)
    user_id: int = Field(gt=0, strict=True)


class SlotBody(Body):
    slot_number: int = Field(gt=0, le=256, strict=True)


class SensorBody(SlotBody):
    present: StrictBool


def public_user(user):
    return {
        "id": user.id,
        "username": user.username,
        "full_name": user.full_name,
        "email": user.email,
        "role": user.role,
    }


def token_user(app, token):
    claims = app.state.tokens.decode(token)
    with app.state.db.Session() as db:
        user = db.get(User, int(claims["sub"]))
        if user is None:
            raise HTTPException(401, "Учётная запись больше не существует")
        return public_user(user), claims


def current_user(
        request: Request,
        credential: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
):
    if credential is None:
        raise HTTPException(
            401, "Необходимо войти в аккаунт", headers={"WWW-Authenticate": "Bearer"}
        )
    return token_user(request.app, credential.credentials)[0]


def admin_user(user: Annotated[dict, Depends(current_user)]):
    if user["role"] != "admin":
        raise HTTPException(403, "Требуются права администратора")
    return user


class LoginLimiter:
    def __init__(self):
        self.attempts = defaultdict(deque)

    def check(self, address):
        now = time.monotonic()
        # Cap attacker-controlled address storage; do not trust forwarded headers.
        if len(self.attempts) > 4096:
            self.attempts = defaultdict(
                deque,
                {ip: q for ip, q in self.attempts.items() if q and q[-1] > now - 60},
            )
        if address not in self.attempts and len(self.attempts) >= 4096:
            raise HTTPException(
                429,
                "Сервис входа занят. Повторите через минуту",
                headers={"Retry-After": "60"},
            )
        attempts = self.attempts[address]
        while attempts and attempts[0] <= now - 60:
            attempts.popleft()
        if len(attempts) >= 10:
            raise HTTPException(
                429,
                "Слишком много попыток. Повторите через минуту",
                headers={"Retry-After": "60"},
            )
        attempts.append(now)


@router.post("/login", include_in_schema=False)
@router.post("/api/auth/login")
async def login(body: LoginBody, request: Request):
    request.app.state.login_limiter.check(
        request.client.host if request.client else "local"
    )
    with request.app.state.db.Session() as db:
        user = db.scalar(
            select(User).where(
                or_(
                    User.username == body.username.strip().lower(),
                    User.email == body.username.strip().lower(),
                    )
            )
        )
        password_hash = (
            user.password_hash if user else request.app.state.tokens.dummy_hash
        )
        valid = await asyncio.to_thread(verify_password, body.password, password_hash)
        if not valid or not user:
            # Same response for unknown users and wrong passwords. No serial
            # mode, demo credential or client-supplied user can bypass this check.
            raise HTTPException(
                401,
                "Неверный логин или пароль",
                headers={"WWW-Authenticate": "Bearer"},
            )
        return {
            "access_token": request.app.state.tokens.issue(user.id),
            "token_type": "bearer",
            "expires_in": request.app.state.tokens.ttl,
            "user": public_user(user),
        }


@router.get("/health")
async def health(request: Request):
    return {
        "status": "ok" if request.app.state.serial.connected else "degraded",
        **request.app.state.serial.info(),
    }


@router.get("/api/keys")
async def keys(request: Request, user: Annotated[dict, Depends(current_user)]):
    return await request.app.state.service.snapshot()


@router.post("/api/keys/request", status_code=202)
async def request_key(
        body: KeyRequest, request: Request, user: Annotated[dict, Depends(current_user)]
):
    # Keep the requested payload shape, but never trust a supplied identity.
    if body.user_id != user["id"]:
        raise HTTPException(403, "Можно запрашивать ключ только от своего имени")
    return await request.app.state.service.request_key(body.slot_number, user["id"])


@router.get("/api/logs")
def logs(
        request: Request,
        user: Annotated[dict, Depends(current_user)],
        mine: bool = False,
        limit: Annotated[int, Query(ge=1, le=200)] = 50,
        before_id: Annotated[int | None, Query(gt=0)] = None,
):
    query = select(AccessLog, User.username).outerjoin(
        User, User.id == AccessLog.user_id
    )
    if mine:
        query = query.where(AccessLog.user_id == user["id"])
    if before_id:
        query = query.where(AccessLog.id < before_id)
    with request.app.state.db.Session() as db:
        rows = db.execute(query.order_by(AccessLog.id.desc()).limit(limit)).all()
        return {
            "items": [
                {
                    "id": row.id,
                    "timestamp": iso(row.timestamp),
                    "slot_number": row.slot_number,
                    "user_id": row.user_id,
                    "username": username,
                    "action": row.action,
                }
                for row, username in rows
            ],
            "next_before_id": rows[-1][0].id if len(rows) == limit else None,
        }


@router.get("/api/alerts")
def alerts(
        request: Request,
        user: Annotated[dict, Depends(admin_user)],
        resolved: bool = False,
        limit: Annotated[int, Query(ge=1, le=200)] = 50,
        before_id: Annotated[int | None, Query(gt=0)] = None,
):
    query = select(Alert).where(Alert.resolved == resolved)
    if before_id:
        query = query.where(Alert.id < before_id)
    with request.app.state.db.Session() as db:
        rows = db.scalars(query.order_by(Alert.id.desc()).limit(limit)).all()
        return {
            "items": [request.app.state.service._alert(alert) for alert in rows],
            "next_before_id": rows[-1].id if len(rows) == limit else None,
        }


@router.post("/api/alerts/resolve")
async def resolve(
        body: SlotBody, request: Request, user: Annotated[dict, Depends(admin_user)]
):
    return await request.app.state.service.resolve_alert(body.slot_number, user["id"])


def require_mock(request):
    if request.app.state.serial.mode != "mock":
        raise HTTPException(404, "Симуляция недоступна при подключённом оборудовании")


@router.post("/api/mock/sensor")
async def mock_sensor(
        body: SensorBody, request: Request, user: Annotated[dict, Depends(admin_user)]
):
    require_mock(request)
    if body.slot_number not in request.app.state.service.presence:
        raise HTTPException(404, "Ячейка не найдена")
    changed = await request.app.state.service.sensor(body.slot_number, body.present)
    return {"changed": changed, "snapshot": await request.app.state.service.snapshot()}


@router.get("/api/mock/serial")
def mock_serial(request: Request, user: Annotated[dict, Depends(admin_user)]):
    require_mock(request)
    return {"commands": list(request.app.state.serial.commands)}


@router.websocket("/ws/live")
@router.websocket("/ws/cabinet")
async def live(socket: WebSocket):
    # Browser WebSocket cannot set an Authorization header. Authenticate with
    # the first frame so bearer tokens do not leak into URL/proxy access logs.
    origin = socket.headers.get("origin")
    if origin and origin not in socket.app.state.settings.cors_origins:
        await socket.close(code=1008, reason="Источник запрещён")
        return
    await socket.accept()
    client, tasks = None, []
    try:
        credential = await asyncio.wait_for(socket.receive_json(), timeout=5)
        if (
                not isinstance(credential, dict)
                or credential.get("type") != "auth"
                or not isinstance(credential.get("token"), str)
        ):
            raise HTTPException(401, "Сначала отправьте данные входа")
        user, claims = token_user(socket.app, credential["token"])
        client = await socket.app.state.service.subscribe(socket)

        async def reader():
            while True:
                # Clients cannot write cabinet state over this broadcast socket.
                await socket.receive_text()

        async def expiry():
            await asyncio.sleep(max(0, claims["exp"] - time.time()))
            await socket.close(code=1008, reason="Сеанс истёк. Войдите снова")

        tasks = [
            asyncio.create_task(socket.app.state.hub.writer(client)),
            asyncio.create_task(reader()),
            asyncio.create_task(expiry()),
        ]
        done, pending = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
        for task in done:
            task.result()
    except (asyncio.TimeoutError, HTTPException, ValueError, TypeError):
        await socket.close(code=1008, reason="Ошибка входа или тайм-аут")
    except (WebSocketDisconnect, RuntimeError):
        pass
    finally:
        if client:
            socket.app.state.hub.remove(client)
        for task in tasks:
            task.cancel()
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)


@router.post("/api/auth/demo")
async def demo_login(request: Request):
    # Explicit simulator mode only; a failed USB connection must not enable demo access.
    if (
            os.getenv("ENABLE_DEMO_LOGIN") != "1"
            or request.app.state.settings.serial_mode != "mock"
            or request.app.state.serial.mode != "mock"
    ):
        raise HTTPException(403, "Демовход отключён. Войдите в свой аккаунт")
    with request.app.state.db.Session() as db:
        user = db.scalar(select(User).where(User.username == "alex"))
        if user and user.role != "employee":
            raise HTTPException(403, "Демоаккаунт должен иметь роль сотрудника")
    # Same database password verification and rate limit as manual sign-in.
    return await login(LoginBody(username="alex", password="demo1234"), request)
