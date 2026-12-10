"""USB reader thread with bounded frames, synchronized writes and reconnects."""

import asyncio
import concurrent.futures
import logging
import re
import threading
from collections import deque

import serial
from serial.tools import list_ports

log = logging.getLogger(__name__)
FRAME = re.compile(r"SLOT_([1-9][0-9]{0,3}):([01])")
COLORS = {"RED", "BLUE", "GREEN", "GREY", "AMBER"}


def parse_sensor_line(line: str):
    match = FRAME.fullmatch(line.strip())
    return (int(match[1]), match[2] == "1") if match else None


class SerialManager:
    def __init__(self, settings):
        self.settings = settings
        self.port_name = settings.serial_port
        self.mode = "real"
        self.connected = False
        self.last_error = None
        self.commands = deque(maxlen=100)
        self._port = None
        self._write_lock = threading.Lock()
        self._stop = threading.Event()
        self._thread = None

    def open(self):
        if self.settings.serial_mode == "mock":
            self.mode, self.connected = "mock", True
            return
        if not self.port_name:
            candidates = list(list_ports.comports())
            if len(candidates) == 1:
                self.port_name = candidates[0].device
        try:
            if not self.port_name:
                raise serial.SerialException("No unambiguous USB port; set SERIAL_PORT")
            self._connect()
        except (serial.SerialException, OSError) as exc:
            if self.settings.serial_mode == "real":
                raise RuntimeError("Cannot open configured serial hardware") from exc
            self.mode, self.connected = "mock", True
            self.last_error = str(exc)
            log.warning(
                "MOCK SERIAL FALLBACK: %s. No physical key cabinet is controlled.", exc
            )

    def _connect(self):
        # A finite read and write timeout makes shutdown and failures bounded.
        port = serial.Serial(
            self.port_name, self.settings.baud_rate, timeout=0.2, write_timeout=1
        )
        with self._write_lock:
            self._port = port
            self.connected = True
            self.last_error = None

    def send_led(self, slot_number: int, color: str):
        if color not in COLORS or slot_number < 1:
            raise ValueError("Invalid LED command")
        command = f"LED:{slot_number}:{color}\n"
        with self._write_lock:
            if not self.connected:
                raise ConnectionError("Cabinet offline")
            if self.mode == "real":
                try:
                    data = command.encode("ascii")
                    if self._port.write(data) != len(data):
                        raise serial.SerialTimeoutException("Incomplete serial write")
                except (serial.SerialException, OSError) as exc:
                    self.connected = False
                    self.last_error = str(exc)
                    raise ConnectionError("Serial write failed") from exc
            self.commands.append(command.strip())

    def start(self, loop, on_sensor, on_connection):
        if self.mode == "mock":
            return
        self._loop, self._on_sensor, self._on_connection = (
            loop,
            on_sensor,
            on_connection,
        )
        self._thread = threading.Thread(
            target=self._read_loop, name="cabinet-usb", daemon=True
        )
        self._thread.start()

    def _deliver(self, coroutine):
        # Only this bridge enters asyncio. No ORM objects/sessions cross threads.
        future = asyncio.run_coroutine_threadsafe(coroutine, self._loop)
        while not self._stop.is_set():
            try:
                future.result(timeout=0.2)
                return
            except concurrent.futures.TimeoutError:
                continue
            except Exception:
                log.exception("Sensor/connection callback failed")
                # Fail closed and reconnect; do not continue granting after a DB failure.
                self.connected = False
                return
        future.cancel()

    def _disconnect(self):
        with self._write_lock:
            self.connected = False
            if self._port:
                try:
                    self._port.close()
                except OSError:
                    pass
                self._port = None

    def _read_loop(self):
        buffer = bytearray()
        discard = False
        while not self._stop.is_set():
            if not self.connected:
                self._disconnect()
                self._deliver(self._on_connection(False))
                if self._stop.wait(2):
                    break
                try:
                    self._connect()
                    buffer.clear()
                    discard = False
                    self._deliver(self._on_connection(True))
                except (serial.SerialException, OSError) as exc:
                    self.last_error = str(exc)
                continue
            try:
                chunk = self._port.read(64)
                for byte in chunk:
                    if byte == 10:
                        if not discard:
                            try:
                                parsed = parse_sensor_line(buffer.decode("ascii"))
                            except UnicodeDecodeError:
                                parsed = None
                            if parsed:
                                self._deliver(self._on_sensor(*parsed))
                        buffer.clear()
                        discard = False
                    elif not discard:
                        buffer.append(byte)
                        if len(buffer) > 64:
                            buffer.clear()
                            discard = True
            except (serial.SerialException, OSError, AttributeError) as exc:
                self.last_error = str(exc)
                self.connected = False
        self._disconnect()

    def stop(self):
        self._stop.set()
        if self._thread:
            self._thread.join(timeout=3)
        self._disconnect()

    def info(self):
        return {
            "mode": self.mode,
            "connected": self.connected,
            "port": self.port_name if self.mode == "real" else None,
        }
