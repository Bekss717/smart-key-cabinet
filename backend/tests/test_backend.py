import asyncio
import queue
import threading
import time
from concurrent.futures import ThreadPoolExecutor

import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from config import Settings
from database import CabinetLease, Database
from main import create_app, seed
from models import KeySlot, User
from security import Tokens, hash_password, verify_password
from serial_manager import SerialManager, parse_sensor_line
from websocket_manager import WebSocketManager



def provision_test_users(database):
    # Test-only data: application startup never provisions demo identities.
    with database.Session.begin() as session:
        session.add_all([
            User(username="alex", full_name="Alex", role="employee", password_hash=hash_password("demo1234")),
            User(username="security", full_name="Security", role="admin", password_hash=hash_password("security1234")),
        ])


@pytest.fixture
def cabinet(tmp_path):
    settings = Settings(
        database_path=tmp_path / "test.db",
        serial_mode="mock",
        jwt_secret="test-secret-" * 4,
        processing_seconds=0.04,
        reservation_seconds=0.5,
    )
    app = create_app(settings)
    with TestClient(app) as client:
        provision_test_users(app.state.db)
        employee = {"Authorization": "Bearer " + app.state.tokens.issue(1)}
        admin = {"Authorization": "Bearer " + app.state.tokens.issue(2)}
        yield client, employee, admin


def slot(client, auth, number=1):
    response = client.get("/api/keys", headers=auth)
    assert response.status_code == 200
    return next(
        item for item in response.json()["slots"] if item["slot_number"] == number
    )


def wait_status(client, auth, status, number=1):
    deadline = time.monotonic() + 3
    while time.monotonic() < deadline:
        current = slot(client, auth, number)
        if current["status"] == status:
            return current
        time.sleep(0.005)
    pytest.fail(f"Expected {status}, got {current}")


def request_key(client, auth, number=1):
    return client.post(
        "/api/keys/request", headers=auth, json={"slot_number": number, "user_id": 1}
    )


def sensor(client, auth, present, number=1):
    return client.post(
        "/api/mock/sensor",
        headers=auth,
        json={"slot_number": number, "present": present},
    )


def test_login_validation_and_identity_binding(cabinet):
    c, employee, admin = cabinet
    assert c.get("/api/keys").status_code == 401
    assert (
        c.post(
            "/api/auth/login", json={"username": "alex", "password": "wrong"}
        ).status_code
        == 401
    )
    response = c.post(
        "/api/auth/login", json={"username": "alex", "password": "demo1234"}
    )
    assert response.status_code == 200
    assert "password_hash" not in response.text
    assert response.json()["user"]["role"] == "employee"
    assert (
        c.post(
            "/api/keys/request", headers=employee, json={"slot_number": 1, "user_id": 2}
        ).status_code
        == 403
    )
    assert (
        c.post(
            "/api/keys/request",
            headers=employee,
            json={"slot_number": "1", "user_id": 1},
        ).status_code
        == 422
    )


def test_complete_workflow_and_led_commands(cabinet):
    c, employee, admin = cabinet
    response = request_key(c, employee)
    assert response.status_code == 202
    assert response.json()["slots"][0]["status"] == "BLUE"
    green = wait_status(c, employee, "GREEN")
    assert green["expires_at"] and green["reserved_by_user_id"] == 1
    assert sensor(c, admin, False).status_code == 200
    assert slot(c, employee)["held_by_user_id"] == 1
    assert slot(c, employee)["status"] == "GREY"
    assert sensor(c, admin, True).status_code == 200
    assert slot(c, employee)["status"] == "RED"
    assert slot(c, employee)["held_by_user_id"] is None
    assert [
        row["action"]
        for row in c.get("/api/logs?mine=true", headers=employee).json()["items"]
    ] == ["CHECK_IN", "CHECK_OUT"]
    commands = c.get("/api/mock/serial", headers=admin).json()["commands"]
    assert commands[-4:] == ["LED:1:BLUE", "LED:1:GREEN", "LED:1:GREY", "LED:1:RED"]


def test_timeout_does_not_create_checkout(cabinet):
    c, employee, admin = cabinet
    request_key(c, employee)
    wait_status(c, employee, "GREEN")
    wait_status(c, employee, "RED")
    assert c.get("/api/logs", headers=employee).json()["items"] == []
    assert (
        c.get("/api/mock/serial", headers=admin).json()["commands"][-1] == "LED:1:RED"
    )


def test_concurrent_requests_have_one_winner(cabinet):
    c, employee, _ = cabinet
    with ThreadPoolExecutor(2) as pool:
        results = list(
            pool.map(lambda _: request_key(c, employee).status_code, range(2))
        )
    assert sorted(results) == [202, 409]


def test_unauthorized_alarm_and_safe_admin_resolution(cabinet):
    c, employee, admin = cabinet
    assert sensor(c, employee, False).status_code == 403
    assert sensor(c, admin, False).json()["changed"]
    assert slot(c, employee)["status"] == "AMBER"
    assert (
        c.post(
            "/api/alerts/resolve", headers=employee, json={"slot_number": 1}
        ).status_code
        == 403
    )
    assert (
        c.post(
            "/api/alerts/resolve", headers=admin, json={"slot_number": 1}
        ).status_code
        == 409
    )
    assert not sensor(c, admin, False).json()["changed"]
    assert len(c.get("/api/alerts", headers=admin).json()["items"]) == 1
    sensor(c, admin, True)
    assert slot(c, employee)["status"] == "AMBER"
    assert (
        c.post(
            "/api/alerts/resolve", headers=admin, json={"slot_number": 1}
        ).status_code
        == 200
    )
    assert slot(c, employee)["status"] == "RED"
    assert c.get("/api/alerts", headers=admin).json()["items"] == []
    assert c.get("/api/alerts?resolved=true", headers=admin).json()["items"][0][
        "resolved"
    ]
    row = c.get("/api/logs", headers=employee).json()["items"][0]
    assert row["action"] == "UNAUTHORIZED" and row["user_id"] is None


def test_removal_while_blue_cancels_grant(cabinet):
    c, employee, admin = cabinet
    c.app.state.settings.processing_seconds = 0.3
    request_key(c, employee)
    sensor(c, admin, False)
    time.sleep(0.35)
    assert slot(c, employee)["status"] == "AMBER"
    assert (
        "LED:1:GREEN" not in c.get("/api/mock/serial", headers=admin).json()["commands"]
    )


def test_expired_deadline_rejects_pull_without_timer_tick(cabinet):
    c, employee, admin = cabinet
    request_key(c, employee)
    wait_status(c, employee, "GREEN")

    async def expire_deadline_then_sensor():
        service = c.app.state.service
        async with service.lock:
            service.reservations[1].deadline = time.monotonic() - 1
        await service.sensor(1, False)

    c.portal.call(expire_deadline_then_sensor)
    assert slot(c, employee)["status"] == "AMBER"
    assert c.get("/api/logs?mine=true", headers=employee).json()["items"] == []


def test_duplicate_sensor_frames_and_history_filter(cabinet):
    c, employee, admin = cabinet
    request_key(c, employee)
    wait_status(c, employee, "GREEN")
    sensor(c, admin, False)
    sensor(c, admin, False)
    assert len(c.get("/api/logs", headers=admin).json()["items"]) == 1
    assert c.get("/api/logs?mine=true", headers=admin).json()["items"] == []
    sensor(c, admin, True)
    sensor(c, admin, True)
    page = c.get("/api/logs?limit=1", headers=employee).json()
    next_page = c.get(
        f"/api/logs?before_id={page['next_before_id']}", headers=employee
    ).json()
    assert next_page["items"][0]["action"] == "CHECK_OUT"


@pytest.mark.parametrize("endpoint", ["/ws/live", "/ws/cabinet"])
def test_websocket_initial_snapshot_and_priority_alert(cabinet, endpoint):
    c, employee, admin = cabinet
    token = admin["Authorization"].split()[1]
    with c.websocket_connect(endpoint) as ws:
        ws.send_json({"type": "auth", "token": token})
        first = ws.receive_json()
        assert first["type"] == "snapshot"
        sensor(c, admin, False)
        event = ws.receive_json()
        assert event["type"] == "security.alert" and event["priority"] == "critical"
        assert event["revision"] > first["revision"]
        assert event["alerts"][0]["resolved"] is False
    with c.websocket_connect(endpoint) as ws:
        ws.send_json({"type": "auth", "token": token})
        assert len(ws.receive_json()["alerts"]) == 1


def test_websocket_rejects_bad_token_and_origin(cabinet):
    c, _, _ = cabinet
    with pytest.raises(WebSocketDisconnect):
        with c.websocket_connect("/ws/live") as ws:
            ws.send_json({"type": "auth", "token": "fake"})
            ws.receive_json()
    with pytest.raises(WebSocketDisconnect):
        with c.websocket_connect(
            "/ws/live", headers={"origin": "https://untrusted.example"}
        ):
            pass


def test_disconnect_cancels_reservations_and_requires_resync(cabinet):
    c, employee, admin = cabinet
    request_key(c, employee)
    c.portal.call(c.app.state.service.connection_changed, False)
    assert slot(c, employee)["status"] == "RED"
    assert slot(c, employee)["sensor_present"] is None
    assert request_key(c, employee).status_code == 503
    c.app.state.serial.connected = True
    c.portal.call(c.app.state.service.connection_changed, True)
    assert request_key(c, employee).status_code == 409
    sensor(c, admin, True)
    assert request_key(c, employee).status_code == 202


def test_serial_write_failure_fails_closed(cabinet, monkeypatch):
    c, employee, _ = cabinet

    def fail(*args):
        raise ConnectionError("USB disconnected")

    monkeypatch.setattr(c.app.state.serial, "send_led", fail)
    assert request_key(c, employee).status_code == 503
    assert slot(c, employee)["status"] == "RED"
    assert not c.app.state.service.reservations


def test_alarm_persisted_even_if_led_write_fails(cabinet, monkeypatch):
    c, employee, admin = cabinet

    def fail(*args):
        raise ConnectionError("LED wire fault")

    monkeypatch.setattr(c.app.state.serial, "send_led", fail)
    sensor(c, admin, False)
    assert slot(c, employee)["status"] == "AMBER"
    assert len(c.get("/api/alerts", headers=admin).json()["items"]) == 1


def test_restart_recovers_pending_grants_and_preserves_held_key(tmp_path):
    settings = Settings(database_path=tmp_path / "restart.db", serial_mode="mock")
    db = Database(settings.database_path)
    db.create_tables()
    seed(db, settings, True)
    provision_test_users(db)
    with db.Session.begin() as session:
        session.get(KeySlot, 1).status = "GREEN"
        session.get(KeySlot, 2).status = "GREY"
        session.get(KeySlot, 2).held_by_user_id = 1
    db.engine.dispose()
    with TestClient(create_app(settings)) as c:
        auth = {"Authorization": "Bearer " + c.app.state.tokens.issue(1)}
        assert slot(c, auth, 1)["status"] == "RED"
        assert slot(c, auth, 2)["held_by_user_id"] == 1


def test_single_process_lease(tmp_path):
    one, two = CabinetLease(tmp_path / "db"), CabinetLease(tmp_path / "db")
    one.acquire()
    try:
        with pytest.raises(RuntimeError):
            two.acquire()
    finally:
        one.release()
    two.acquire()
    two.release()


def test_password_hash_and_signed_expiring_tokens():
    hashed = hash_password("test123456789")
    assert hashed != "test123456789"
    assert verify_password("test123456789", hashed)
    assert not verify_password("wrong", hashed)
    tokens = Tokens("x" * 32)
    token = tokens.issue(7)
    assert tokens.decode(token)["sub"] == "7"
    from fastapi import HTTPException

    with pytest.raises(HTTPException):
        tokens.decode(token[:-2] + "xx")
    tokens.ttl = -1
    with pytest.raises(HTTPException):
        tokens.decode(tokens.issue(7))


@pytest.mark.parametrize(
    "line,expected",
    [
        ("SLOT_3:0\r\n", (3, False)),
        ("SLOT_3:1", (3, True)),
        ("SLOT_0:1", None),
        ("SLOT_1:2", None),
        ("xSLOT_1:0", None),
        ("SLOT_1:0 trailing", None),
    ],
)
def test_serial_protocol_parser(line, expected):
    assert parse_sensor_line(line) == expected


def test_auto_fallback_and_real_mode_failure(monkeypatch):
    import serial

    def fail(*args, **kwargs):
        raise serial.SerialException("missing")

    monkeypatch.setattr("serial_manager.serial.Serial", fail)
    hardware = SerialManager(Settings(serial_mode="auto", serial_port="MISSING"))
    hardware.open()
    assert hardware.mode == "mock" and hardware.connected
    with pytest.raises(RuntimeError):
        SerialManager(Settings(serial_mode="real", serial_port="MISSING")).open()


def test_bounded_websocket_queue_disconnects_slow_clients():
    async def scenario():
        hub = WebSocketManager()
        client = hub.subscribe(object(), {"type": "snapshot"})
        for _ in range(64):
            hub.broadcast({"type": "security.alert"})
        assert client not in hub.clients
        assert await client.queue.get() is None

    asyncio.run(scenario())


def test_serial_thread_partial_lines_and_bounded_junk(monkeypatch):
    chunks = queue.Queue()
    writes = []

    class FakePort:
        def read(self, size):
            try:
                return chunks.get(timeout=0.02)
            except queue.Empty:
                return b""

        def write(self, data):
            writes.append(data)
            return len(data)

        def close(self):
            pass

    monkeypatch.setattr("serial_manager.serial.Serial", lambda *a, **kw: FakePort())

    async def scenario():
        events = []
        complete = asyncio.Event()

        async def sensor_callback(number, present):
            events.append((number, present, threading.current_thread().name))
            if len(events) == 2:
                complete.set()

        async def connection_callback(connected):
            pass

        hardware = SerialManager(Settings(serial_mode="real", serial_port="TEST"))
        hardware.open()
        hardware.start(asyncio.get_running_loop(), sensor_callback, connection_callback)
        try:
            for chunk in [
                b"SLO",
                b"T_1:0\n",
                b"x" * 80,
                b"SLOT_2:0\n",
                b"SLOT_1:1\r\n",
            ]:
                chunks.put(chunk)
            await asyncio.wait_for(complete.wait(), 2)
            await asyncio.to_thread(hardware.send_led, 1, "GREEN")
            assert [(n, p) for n, p, _ in events] == [(1, False), (1, True)]
            assert all(
                thread == threading.current_thread().name for _, _, thread in events
            )
            assert writes == [b"LED:1:GREEN\n"]
        finally:
            await asyncio.to_thread(hardware.stop)

    asyncio.run(scenario())


def test_independent_slots_do_not_cancel_each_other(cabinet):
    c, employee, admin = cabinet
    request_key(c, employee, 1)
    request_key(c, employee, 2)
    wait_status(c, employee, "GREEN", 1)
    wait_status(c, employee, "GREEN", 2)
    sensor(c, admin, False, 1)
    wait_status(c, employee, "RED", 2)
    assert slot(c, employee, 1)["status"] == "GREY"
    assert len(c.get("/api/logs", headers=employee).json()["items"]) == 1


def test_mock_routes_disabled_for_real_connection(cabinet):
    c, _, admin = cabinet
    c.app.state.serial.mode = "real"
    try:
        assert sensor(c, admin, False).status_code == 404
        assert c.get("/api/mock/serial", headers=admin).status_code == 404
    finally:
        c.app.state.serial.mode = "mock"


def test_demo_credentials_rejected_for_real_hardware(tmp_path):
    settings = Settings(database_path=tmp_path / "demo.db", serial_mode="mock")
    database = Database(settings.database_path)
    database.create_tables()
    try:
        seed(database, settings, True)
        provision_test_users(database)
        with pytest.raises(RuntimeError, match="Demo credentials"):
            seed(database, settings, False)
    finally:
        database.engine.dispose()


def test_websocket_closes_when_token_expires(cabinet):
    c, _, _ = cabinet
    c.app.state.tokens.ttl = 1
    token = c.app.state.tokens.issue(1)
    with pytest.raises(WebSocketDisconnect):
        with c.websocket_connect("/ws/live") as ws:
            ws.send_json({"type": "auth", "token": token})
            assert ws.receive_json()["type"] == "snapshot"
            ws.receive_json()


def test_startup_has_no_demo_accounts_even_with_old_seed_setting(tmp_path, monkeypatch):
    monkeypatch.setenv("SEED_DEMO_USERS", "true")
    settings = Settings(database_path=tmp_path / "empty.db", serial_mode="mock")
    with TestClient(create_app(settings)) as client:
        for username, password in [("alex", "demo1234"), ("security", "security1234"), ("unknown", "password123")]:
            response = client.post("/api/auth/login", json={"username": username, "password": password})
            assert response.status_code == 401
            assert "access_token" not in response.json()


def test_strict_credentials_do_not_issue_tokens_on_mismatch(cabinet):
    client, _, _ = cabinet
    for username, password in [("missing", "demo1234"), ("alex", "wrongpass"), ("alex", "demo1234 ")]:
        response = client.post("/api/auth/login", json={"username": username, "password": password})
        assert response.status_code == 401
        assert response.headers["www-authenticate"] == "Bearer"
        assert response.json() == {"detail": "Incorrect username or password"}
    response = client.post("/api/auth/login", json={"username": "alex", "password": "demo1234"})
    assert response.status_code == 200
    assert response.json()["user"]["id"] == 1
