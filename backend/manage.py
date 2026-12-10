"""Offline operator CLI. Stop the server before changing users."""

import argparse
from getpass import getpass

from sqlalchemy import select

from config import Settings
from database import CabinetLease, Database
from models import User
from security import hash_password


def main():
    parser = argparse.ArgumentParser(
        description="Create/update a cabinet user (server must be stopped)"
    )
    parser.add_argument("username")
    parser.add_argument("--full-name", required=True)
    parser.add_argument("--role", choices=["employee", "admin"], default="employee")
    args = parser.parse_args()
    username = args.username.strip().lower()
    if not 1 <= len(username) <= 80 or not 1 <= len(args.full_name) <= 150:
        parser.error("Invalid username or full name length")
    password = getpass("New password (minimum 12 characters): ")
    if not 12 <= len(password) <= 256 or password != getpass("Confirm password: "):
        parser.error("Password too short/long or confirmation mismatch")
    settings = Settings()
    lease = CabinetLease(settings.database_path)
    lease.acquire()
    db = None
    try:
        db = Database(settings.database_path)
        db.create_tables()
        with db.Session.begin() as session:
            user = session.scalar(select(User).where(User.username == username))
            if user is None:
                user = User(username=username)
                session.add(user)
            user.full_name, user.role, user.password_hash = (
                args.full_name,
                args.role,
                hash_password(password),
            )
        print(f"Saved {username} ({args.role})")
    finally:
        if db:
            db.engine.dispose()
        lease.release()


if __name__ == "__main__":
    main()
