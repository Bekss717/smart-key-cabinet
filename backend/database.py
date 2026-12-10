"""Short-lived sessions and a process lease: one server owns one cabinet."""

import os
from pathlib import Path

from models import Base
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker


class Database:
    def __init__(self, path: Path):
        self.path = path.resolve()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.engine = create_engine(
            "sqlite:///" + self.path.as_posix(),
            connect_args={"check_same_thread": False, "timeout": 5},
            )

        @event.listens_for(self.engine, "connect")
        def configure(connection, _):
            cursor = connection.cursor()
            cursor.execute("PRAGMA foreign_keys=ON")
            cursor.execute("PRAGMA journal_mode=WAL")
            cursor.execute("PRAGMA busy_timeout=5000")
            cursor.close()

        # Every operation creates its own Session. The serial thread never uses one.
        self.Session = sessionmaker(self.engine, expire_on_commit=False)

    def create_tables(self):
        # Additive, idempotent upgrade: old accounts remain valid without email.
        with self.engine.begin() as connection:
            columns = connection.exec_driver_sql("PRAGMA table_info(users)").fetchall()
            if columns and "email" not in {row[1] for row in columns}:
                connection.exec_driver_sql(
                    "ALTER TABLE users ADD COLUMN email VARCHAR(254)"
                )
            if columns:
                connection.exec_driver_sql(
                    "CREATE UNIQUE INDEX IF NOT EXISTS ix_users_email ON users(email)"
                )
        Base.metadata.create_all(self.engine)


class CabinetLease:
    """OS lock released even on crashes; never delete its path while running."""

    def __init__(self, path: Path):
        self.path = Path(str(path.resolve()) + ".lock")
        self.handle = None

    def acquire(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        handle = open(self.path, "a+b")
        handle.seek(0, os.SEEK_END)
        if handle.tell() == 0:
            handle.write(b"0")
            handle.flush()
        handle.seek(0)
        try:
            if os.name == "nt":
                import msvcrt

                msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl

                fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            handle.close()
            raise RuntimeError(
                "Cabinet already owned: run exactly one Uvicorn worker per database"
            ) from exc
        self.handle = handle

    def release(self):
        if self.handle:
            if os.name == "nt":
                import msvcrt

                self.handle.seek(0)
                msvcrt.locking(self.handle.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                import fcntl

                fcntl.flock(self.handle.fileno(), fcntl.LOCK_UN)
            self.handle.close()
            self.handle = None
