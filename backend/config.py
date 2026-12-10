"""Environment configuration; no credentials or port names are hard-coded."""

import os
from dataclasses import dataclass, field
from pathlib import Path


@dataclass
class Settings:
    database_path: Path = field(
        default_factory=lambda: Path(os.getenv("DATABASE_PATH", "key_cabinet.db"))
    )
    serial_mode: str = field(
        default_factory=lambda: os.getenv("SERIAL_MODE", "auto").lower()
    )
    serial_port: str | None = field(
        default_factory=lambda: os.getenv("SERIAL_PORT") or None
    )
    baud_rate: int = field(
        default_factory=lambda: int(os.getenv("SERIAL_BAUD", "115200"))
    )
    jwt_secret: str = field(default_factory=lambda: os.getenv("JWT_SECRET", ""))
    token_ttl: int = 3600
    processing_seconds: float = 1.5
    reservation_seconds: float = 15.0
    slot_count: int = field(default_factory=lambda: int(os.getenv("SLOT_COUNT", "8")))
    cors_origins: list[str] = field(
        default_factory=lambda: [
            s.strip()
            for s in os.getenv(
                "CORS_ORIGINS", "http://localhost:8081,http://localhost:5173"
            ).split(",")
            if s.strip()
        ]
    )

    def validate(self):
        if self.serial_mode not in {"auto", "mock", "real"}:
            raise ValueError("SERIAL_MODE must be auto, mock or real")
        if not 1 <= self.slot_count <= 256 or self.baud_rate <= 0:
            raise ValueError("Invalid slot count or baud rate")
        if self.processing_seconds <= 0 or self.reservation_seconds <= 0:
            raise ValueError("Timer durations must be positive")
        if "*" in self.cors_origins:
            raise ValueError("Use explicit CORS_ORIGINS, not a wildcard")
