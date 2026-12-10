"""Single-owner cabinet state machine shared by REST, timers and USB events."""

import asyncio
import logging
import time
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from fastapi import HTTPException
from sqlalchemy import select

from models import AccessLog, Alert, KeySlot, User

log = logging.getLogger(__name__)


def iso(value):
    # SQLite returns naive datetimes even when DateTime(timezone=True) is used.
    return value.replace(tzinfo=timezone.utc).isoformat() if value else None


@dataclass
class Reservation:
    user_id: int
    task: asyncio.Task | None = None
    deadline: float | None = None
    expires_at: str | None = None


class CabinetService:
    def __init__(self, database, serial_manager, hub, settings):
        self.db, self.serial, self.hub, self.settings = (
            database,
            serial_manager,
            hub,
            settings,
        )
        self.lock = asyncio.Lock()
        self.reservations: dict[int, Reservation] = {}
        self.presence: dict[int, bool | None] = {}
        self.boot_id = str(uuid.uuid4())
        self.revision = 0
        self.stopping = False

    def initialize(self):
        with self.db.Session.begin() as db:
            slots = db.scalars(select(KeySlot)).all()
            for slot in slots:
                # Never restore a previous process's grants after a restart.
                if slot.status in {"BLUE", "GREEN"}:
                    slot.status, slot.held_by_user_id = "RED", None
                self.presence[slot.slot_number] = (
                    (slot.status == "RED") if self.serial.mode == "mock" else None
                )

    def _slot(self, slot):
        reservation = self.reservations.get(slot.slot_number)
        return {
            "slot_number": slot.slot_number,
            "room_name": slot.room_name,
            "status": slot.status,
            "held_by_user_id": slot.held_by_user_id,
            "sensor_present": self.presence.get(slot.slot_number),
            "reserved_by_user_id": reservation.user_id if reservation else None,
            "expires_at": reservation.expires_at if reservation else None,
        }

    def _snapshot(self):
        with self.db.Session() as db:
            slots = [
                self._slot(slot)
                for slot in db.scalars(select(KeySlot).order_by(KeySlot.slot_number))
            ]
            alerts = [
                self._alert(alert)
                for alert in db.scalars(
                    select(Alert).where(Alert.resolved.is_(False)).order_by(Alert.id)
                )
            ]
        return {
            "type": "snapshot",
            "boot_id": self.boot_id,
            "revision": self.revision,
            "server_time": datetime.now(timezone.utc).isoformat(),
            "hardware": self.serial.info(),
            "slots": slots,
            "alerts": alerts,
        }

    @staticmethod
    def _alert(alert):
        return {
            "id": alert.id,
            "timestamp": iso(alert.timestamp),
            "slot_number": alert.slot_number,
            "resolved": alert.resolved,
        }

    def _emit(self, event_type, **detail):
        # Each event contains a full snapshot, including unresolved alarms, so
        # a mobile/admin client can replace local state safely after reconnect.
        self.revision += 1
        payload = self._snapshot()
        payload.update(
            type=event_type, event_id=f"{self.boot_id}:{self.revision}", **detail
        )
        self.hub.broadcast(payload)
        return payload

    async def snapshot(self):
        async with self.lock:
            return self._snapshot()

    async def subscribe(self, socket):
        async with self.lock:
            return self.hub.subscribe(socket, self._snapshot())

    def _cancel(self, number):
        reservation = self.reservations.pop(number, None)
        if (
            reservation
            and reservation.task
            and reservation.task is not asyncio.current_task()
        ):
            reservation.task.cancel()

    async def _offline_locked(self):
        self.serial.connected = False
        for number in list(self.reservations):
            self._cancel(number)
        with self.db.Session.begin() as db:
            for slot in db.scalars(select(KeySlot)):
                self.presence[slot.slot_number] = None
                if slot.status in {"BLUE", "GREEN"}:
                    slot.status, slot.held_by_user_id = "RED", None
        self._emit("hardware.offline", priority="high")

    async def _led(self, number, color):
        try:
            # pyserial.write may block; never run it on the ASGI event loop.
            await asyncio.to_thread(self.serial.send_led, number, color)
        except (ConnectionError, OSError):
            await self._offline_locked()
            raise HTTPException(503, "Hardware unavailable; reservations cancelled")

    async def connection_changed(self, connected):
        async with self.lock:
            if self.stopping:
                return
            if not connected:
                await self._offline_locked()
                return
            # Reconnection requires fresh presence for every slot before access.
            for number in self.presence:
                self.presence[number] = None
            with self.db.Session() as db:
                colors = [
                    (slot.slot_number, slot.status)
                    for slot in db.scalars(select(KeySlot))
                ]
            for number, color in colors:
                await self._led(number, color)
            self._emit("hardware.connected")

    async def sync_leds(self):
        async with self.lock:
            with self.db.Session() as db:
                colors = [
                    (slot.slot_number, slot.status)
                    for slot in db.scalars(select(KeySlot))
                ]
            for number, color in colors:
                await self._led(number, color)

    async def request_key(self, number, user_id):
        async with self.lock:
            if self.stopping or not self.serial.connected:
                raise HTTPException(503, "Cabinet offline")
            with self.db.Session.begin() as db:
                slot = db.get(KeySlot, number)
                if not slot:
                    raise HTTPException(404, "Unknown slot")
                if slot.status != "RED" or number in self.reservations:
                    raise HTTPException(409, "Key is not available")
                if self.presence.get(number) is not True:
                    raise HTTPException(
                        409, "Awaiting sensor confirmation that key is present"
                    )
                if not db.get(User, user_id):
                    raise HTTPException(401, "User no longer exists")
                slot.status = "BLUE"
            reservation = Reservation(user_id)
            self.reservations[number] = reservation
            await self._led(number, "BLUE")
            reservation.task = asyncio.create_task(
                self._workflow(number, reservation), name=f"reservation-{number}"
            )
            return self._emit("slot.processing", slot_number=number)

    async def _workflow(self, number, reservation):
        try:
            await asyncio.sleep(self.settings.processing_seconds)
            async with self.lock:
                if self.reservations.get(number) is not reservation or self.stopping:
                    return
                if not self.serial.connected or self.presence.get(number) is not True:
                    await self._offline_locked()
                    return
                await self._led(number, "GREEN")
                # Monotonic deadline guards sensor events even if the timer task
                # is delayed. UTC expires_at is only for displaying the countdown.
                reservation.deadline = (
                    time.monotonic() + self.settings.reservation_seconds
                )
                reservation.expires_at = (
                    datetime.now(timezone.utc)
                    + timedelta(seconds=self.settings.reservation_seconds)
                ).isoformat()
                with self.db.Session.begin() as db:
                    db.get(KeySlot, number).status = "GREEN"
                self._emit("slot.granted", slot_number=number)
            await asyncio.sleep(
                self.settings.reservation_seconds
            )  # 15 seconds by default
            async with self.lock:
                if self.reservations.get(number) is reservation:
                    self._cancel(number)
                    with self.db.Session.begin() as db:
                        db.get(KeySlot, number).status = "RED"
                    await self._led(number, "RED")
                    self._emit("slot.expired", slot_number=number)
        except asyncio.CancelledError:
            pass
        except HTTPException:
            # _led has already failed closed and broadcast the offline state.
            pass
        except Exception:
            log.exception("Reservation workflow failed")
            async with self.lock:
                await self._offline_locked()

    async def sensor(self, number, present):
        async with self.lock:
            if self.stopping or not self.serial.connected:
                return False
            with self.db.Session.begin() as db:
                slot = db.get(KeySlot, number)
                if not slot:
                    log.warning("Ignoring unknown sensor slot %s", number)
                    return False
                previous = self.presence.get(number)
                if previous is present:
                    return False  # repeated periodic reports are idempotent
                self.presence[number] = present
                event_type, priority = "sensor.updated", "normal"
                reservation = self.reservations.get(number)
                if not present:
                    authorized = (
                        slot.status == "GREEN"
                        and reservation is not None
                        and reservation.deadline is not None
                        and time.monotonic() < reservation.deadline
                    )
                    if authorized:
                        slot.status, slot.held_by_user_id = "GREY", reservation.user_id
                        db.add(
                            AccessLog(
                                slot_number=number,
                                user_id=reservation.user_id,
                                action="CHECK_OUT",
                            )
                        )
                        self._cancel(number)
                        event_type = "key.checked_out"
                    elif slot.status in {"RED", "BLUE", "GREEN"}:
                        self._cancel(number)
                        slot.status, slot.held_by_user_id = "AMBER", None
                        db.add(
                            AccessLog(
                                slot_number=number, user_id=None, action="UNAUTHORIZED"
                            )
                        )
                        db.add(Alert(slot_number=number))
                        event_type, priority = "security.alert", "critical"
                    # An already absent/amber key never generates a second alert.
                elif slot.status == "GREY":
                    db.add(
                        AccessLog(
                            slot_number=number,
                            user_id=slot.held_by_user_id,
                            action="CHECK_IN",
                        )
                    )
                    slot.status, slot.held_by_user_id = "RED", None
                    event_type = "key.checked_in"
                elif slot.status == "AMBER":
                    event_type = "security.key_restored"  # admin must still resolve
                color = slot.status
            # Sensor facts are persisted BEFORE LED I/O. A broken LED must never
            # lose the checkout or security alarm; publish them even on write failure.
            self._emit(event_type, slot_number=number, priority=priority)
            try:
                await self._led(number, color)
            except HTTPException:
                pass
            return True

    async def resolve_alert(self, number, actor_id):
        async with self.lock:
            if not self.serial.connected:
                raise HTTPException(503, "Cabinet offline")
            with self.db.Session.begin() as db:
                slot = db.get(KeySlot, number)
                if not slot:
                    raise HTTPException(404, "Unknown slot")
                if slot.status != "AMBER":
                    raise HTTPException(409, "Slot is not in alert state")
                if self.presence.get(number) is not True:
                    raise HTTPException(
                        409, "Restore the physical key before resolving this alert"
                    )
                for alert in db.scalars(
                    select(Alert).where(
                        Alert.slot_number == number, Alert.resolved.is_(False)
                    )
                ):
                    alert.resolved = True
                slot.status, slot.held_by_user_id = "RED", None
            await self._led(number, "RED")
            return self._emit(
                "security.resolved", slot_number=number, resolved_by_user_id=actor_id
            )

    async def shutdown(self):
        async with self.lock:
            self.stopping = True
            tasks = [r.task for r in self.reservations.values() if r.task]
            numbers = list(self.reservations)
            for number in numbers:
                self._cancel(number)
            with self.db.Session.begin() as db:
                for slot in db.scalars(
                    select(KeySlot).where(KeySlot.status.in_(["BLUE", "GREEN"]))
                ):
                    slot.status, slot.held_by_user_id = "RED", None
            for number in numbers:
                try:
                    await asyncio.to_thread(self.serial.send_led, number, "RED")
                except (ConnectionError, OSError):
                    pass
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)
