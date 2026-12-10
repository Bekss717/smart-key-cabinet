"""Run: uvicorn main:app --host 127.0.0.1 --port 8000 --workers 1"""

import asyncio
import logging
import os
from contextlib import asynccontextmanager

from config import Settings
from database import CabinetLease, Database
from fastapi import FastAPI
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from models import KeySlot, User
from routes import LoginLimiter, router
from security import Tokens
from serial_manager import SerialManager
from service import CabinetService
from sqlalchemy import select
from websocket_manager import WebSocketManager

log = logging.getLogger(__name__)


def seed(database, settings, mock):
    with database.Session.begin() as db:
        if db.scalar(select(KeySlot.slot_number).limit(1)) is None:
            rooms = [
                "Главный вход",
                "Переговорная А",
                "Серверная",
                "Дизайн-студия",
                "Склад оборудования",
                "Операционный отдел",
                "Исследовательская лаборатория",
                "Выход на крышу",
            ]
            db.add_all(
                [
                    KeySlot(
                        slot_number=i,
                        room_name=rooms[i - 1] if i <= len(rooms) else f"Помещение {i}",
                        status="RED",
                    )
                    for i in range(1, settings.slot_count + 1)
                ]
            )
        if (
                mock
                and settings.serial_mode == "mock"
                and os.getenv("ENABLE_DEMO_LOGIN") == "1"
        ):
            from security import hash_password

            if db.scalar(select(User.id).where(User.username == "alex")) is None:
                db.add(
                    User(
                        username="alex",
                        email=None,
                        full_name="Алексей (демо)",
                        password_hash=hash_password("demo1234"),
                        role="employee",
                    )
                )
        # Existing demo credentials must never silently become real cabinet access.
        if not mock:
            from security import verify_password

            for name, password in [("alex", "demo1234"), ("security", "security1234")]:
                user = db.scalar(select(User).where(User.username == name))
                if user and verify_password(password, user.password_hash):
                    raise RuntimeError(
                        "Demo credentials found: use a new real-hardware database or rotate them with manage.py"
                    )


def create_app(settings: Settings | None = None, serial_factory=SerialManager):
    settings = settings or Settings()
    settings.validate()

    @asynccontextmanager
    async def lifespan(app):
        lease = CabinetLease(settings.database_path)
        lease.acquire()
        db = None
        hardware = None
        service = None
        hub = None
        try:
            db = Database(settings.database_path)
            db.create_tables()
            hardware = serial_factory(settings)
            await asyncio.to_thread(hardware.open)
            if hardware.mode == "real" and len(settings.jwt_secret) < 32:
                raise RuntimeError(
                    "Real hardware requires JWT_SECRET with at least 32 characters"
                )
            await asyncio.to_thread(seed, db, settings, hardware.mode == "mock")
            hub = WebSocketManager()
            service = CabinetService(db, hardware, hub, settings)
            service.initialize()
            app.state.settings, app.state.db, app.state.serial = settings, db, hardware
            app.state.service, app.state.hub = service, hub
            app.state.tokens = await asyncio.to_thread(
                Tokens, settings.jwt_secret, settings.token_ttl
            )
            app.state.login_limiter = LoginLimiter()
            await service.sync_leds()
            hardware.start(
                asyncio.get_running_loop(), service.sensor, service.connection_changed
            )
            yield
        finally:
            try:
                try:
                    if service:
                        await service.shutdown()
                finally:
                    try:
                        if hardware:
                            await asyncio.to_thread(hardware.stop)
                    finally:
                        if hub:
                            await hub.close()
            finally:
                if db:
                    db.engine.dispose()
                lease.release()

    app = FastAPI(
        title="Smart Key Cabinet",
        version="1.0.0",
        lifespan=lifespan,
        description="Single-cabinet REST, WebSocket and USB serial hub. Default auto mode falls back to an explicitly labelled simulator.",
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=False,
        allow_methods=["GET", "POST"],
        allow_headers=["Authorization", "Content-Type"],
    )

    @app.exception_handler(RequestValidationError)
    async def validation_error(request, exc):
        # Do not echo submitted passwords or Pydantic's English diagnostics.
        if request.url.path in {"/api/auth/register", "/register"}:
            detail = "Проверьте заполнение полей. ФИО: 1–150 символов; имя пользователя: 3–80; почта: до 254; пароль при регистрации: 8–256."
        elif request.url.path in {"/api/auth/login", "/login"}:
            detail = "Укажите имя пользователя или почту и пароль."
        else:
            detail = "Некорректные параметры запроса. Проверьте введённые значения."
        return JSONResponse(status_code=422, content={"detail": detail})

    app.include_router(router)
    return app


app = create_app()
