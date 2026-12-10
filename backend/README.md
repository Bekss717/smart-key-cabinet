# Smart Key Cabinet — FastAPI + USB serial backend

A lightweight, single-cabinet server for React Native employees and security dashboards. Includes SQLite persistence, authenticated REST/WebSocket APIs, pyserial reader thread, reservation timers, priority alarms, mock hardware, and tests. The four database models match the requested schema.

## Start in mock mode

Python **3.10+** is required. From this directory:

```sh
python -m venv .venv
```

Activate on Windows PowerShell with `.\.venv\Scripts\Activate.ps1`, or on macOS/Linux with `source .venv/bin/activate`.

```sh
pip install fastapi uvicorn sqlalchemy pyserial
pip install websockets
uvicorn main:app --host 127.0.0.1 --port 8000 --workers 1
```

`websockets` supplies Uvicorn's WebSocket transport, which bare `uvicorn` does not guarantee. The recommended equivalent installs everything, including that transport:

```sh
pip install -r requirements.txt
```

Default `SERIAL_MODE=auto` tries the configured port (or a single detected port), then clearly logs a **mock fallback** if opening fails. For a deterministic demo without touching USB, set `SERIAL_MODE=mock` before starting:

```powershell
$env:SERIAL_MODE = "mock"
uvicorn main:app --host 127.0.0.1 --port 8000 --workers 1
```

Open [interactive API docs](http://127.0.0.1:8000/docs). Startup creates slots only, never users. All serial modes require matching SQLite credentials. `SEED_DEMO_USERS` is no longer supported.

Before starting the server, provision accounts with the existing CLI:

```sh
python manage.py alex --full-name "Alex Morgan" --role employee
python manage.py security --full-name "Security Admin" --role admin
```

Enter your own passwords at the prompts. Existing SQLite accounts remain intact; rotate any old seeded passwords with the same CLI. They are real database records and are not automatically deleted by this update.

`key_cabinet.db` is created in the working directory. Normal operations use SQLite WAL sidecar files; the database itself remains a single SQLite database. The `.db.lock` file prevents two processes from controlling the same cabinet database. Do not delete it while the service is running.

## REST API

Except `/health` and login, REST endpoints require `Authorization: Bearer <access_token>`.

| Method / path | Access | Body / behavior |
| --- | --- | --- |
| POST `/api/auth/login` | Public, rate limited | `{"username":"alex","password":"<your-employee-password>"}` → signed HS256 token and user details |
| GET `/api/keys` | Employee/admin | Snapshot envelope with `slots`, unresolved `alerts`, `hardware`, `boot_id`, `revision`, `server_time` |
| POST `/api/keys/request` | Employee/admin | `{"slot_number":3,"user_id":1}` → 202, BLUE snapshot; identity must match token |
| GET `/api/logs` | Employee/admin | Global logs, newest first; `?mine=true` for personal history; `limit`/`before_id` pagination |
| GET `/api/alerts` | Admin | Unresolved alerts by default; `?resolved=true` for resolved alerts; pagination |
| POST `/api/alerts/resolve` | Admin | `{"slot_number":3}`; resolves all outstanding alerts for slot only after physical return |
| POST `/api/mock/sensor` | Admin + mock mode | `{"slot_number":3,"present":false}` injects the same handler as USB |
| GET `/api/mock/serial` | Admin + mock mode | Last 100 LED commands for debugging |
| GET `/health` | Public | Mode and connection status; `degraded` when USB is offline |

HTTP 401 = invalid authentication; 403 = wrong identity/role; 404 = unknown slot/disabled simulator; 409 = state conflict or unconfirmed physical presence; 422 = invalid input; 429 = login rate limit; 503 = disconnected hardware. Retrying a reservation while busy returns 409 and never extends its deadline.

### Try the complete flow with PowerShell

Start the server, then run:

```powershell
$base = "http://127.0.0.1:8000"
$employee = Invoke-RestMethod "$base/api/auth/login" -Method Post -ContentType "application/json" -Body '{"username":"alex","password":"<your-employee-password>"}'
$admin = Invoke-RestMethod "$base/api/auth/login" -Method Post -ContentType "application/json" -Body '{"username":"security","password":"<your-admin-password>"}'
$employeeHeaders = @{Authorization = "Bearer $($employee.access_token)"}
$adminHeaders = @{Authorization = "Bearer $($admin.access_token)"}
$reservationBody = @{slot_number=3; user_id=$employee.user.id} | ConvertTo-Json
Invoke-RestMethod "$base/api/keys/request" -Method Post -Headers $employeeHeaders -ContentType "application/json" -Body $reservationBody
Start-Sleep -Seconds 2
Invoke-RestMethod "$base/api/mock/sensor" -Method Post -Headers $adminHeaders -ContentType "application/json" -Body '{"slot_number":3,"present":false}'
Invoke-RestMethod "$base/api/logs?mine=true" -Headers $employeeHeaders
Invoke-RestMethod "$base/api/mock/sensor" -Method Post -Headers $adminHeaders -ContentType "application/json" -Body '{"slot_number":3,"present":true}'
```

For timeout, request again and wait 17 seconds without removal. For unauthorized extraction, remove a red slot through the mock endpoint: AMBER, an `UNAUTHORIZED` log with `user_id=null`, and an unresolved alert appear. Put the key back, then resolve as admin. Physical return alone does not clear AMBER.

## WebSocket contract

Both **`/ws/live` and `/ws/cabinet`** are aliases of the same authenticated stream. Send this first message within 5 seconds:

```json
{"type":"auth","token":"<access_token from login>"}
```

The server sends an initial `snapshot`, then full-snapshot event envelopes. Example:

```json
{
  "type": "security.alert",
  "priority": "critical",
  "event_id": "<boot-id>:4",
  "boot_id": "<boot-id>",
  "revision": 4,
  "server_time": "2026-10-14T04:00:00+00:00",
  "slot_number": 3,
  "hardware": {"mode":"mock","connected":true,"port":null},
  "slots": [{"slot_number":3,"room_name":"Server room","status":"AMBER","held_by_user_id":null,"sensor_present":false,"reserved_by_user_id":null,"expires_at":null}],
  "alerts": [{"id":1,"timestamp":"2026-10-14T04:00:00+00:00","slot_number":3,"resolved":false}]
}
```

The example abbreviates `slots`; actual messages contain all slots. Event types: `slot.processing`, `slot.granted`, `slot.expired`, `key.checked_out`, `key.checked_in`, `security.alert`, `security.key_restored`, `security.resolved`, `sensor.updated`, `hardware.connected`, `hardware.offline`.

Clients replace their slot/alert state with each envelope. On reconnect, consume the fresh snapshot; unresolved alerts survive missed messages and process restarts. Compare revision only within the same `boot_id`. Refetch `/api/logs` after checkout/return/alarm messages. Close code 1013 means a client was too slow; reconnect with backoff. Code 1008 means authentication, origin, or token expiry failure. Tokens last one hour; reconnect after login on expiry. Incoming frames after auth cannot mutate cabinet state.

```js
// Browser admin dashboard or React Native. Pass the actual backend host.
const socket = new WebSocket("ws://127.0.0.1:8000/ws/live");
socket.onopen = () => socket.send(JSON.stringify({ type: "auth", token }));
socket.onmessage = ({ data }) => {
  const event = JSON.parse(data);
  setSlots(event.slots);
  setAlerts(event.alerts);
  if (event.type === "security.alert") showSecurityAlarm(event);
};
```

This is a backend deliverable, not an admin dashboard UI. Browser origins must appear in `CORS_ORIGINS`. Native clients without an Origin header are accepted only after token authentication.

## Physical USB mode

Stop the demo server. Use a separate database and create named users with the offline CLI; it prompts for passwords without placing them on the command line:

```powershell
$env:DATABASE_PATH = "cabinet-production.db"
python manage.py security-chief --full-name "Security Chief" --role admin
python manage.py alex --full-name "Alex Morgan" --role employee
$env:SERIAL_MODE = "real"
$env:SERIAL_PORT = "COM3"
$env:SERIAL_BAUD = "115200"
$env:JWT_SECRET = python -c "import secrets; print(secrets.token_urlsafe(48))"
uvicorn main:app --host 127.0.0.1 --port 8000 --workers 1
```

On Linux, set equivalent environment variables using `export`; a port may be `/dev/ttyUSB0` or `/dev/ttyACM0`. Configure serial device permissions for the service account. Store a stable JWT secret securely for subsequent starts; the generated example is session-local. The server refuses real mode if the secret is shorter than 32 characters or known demo credentials remain.

Wire format is ASCII, newline-delimited, up to 64 bytes per incoming line:

```text
ESP32 → backend: SLOT_3:0\n   # absent
ESP32 → backend: SLOT_3:1\n   # present
backend → ESP32: LED:3:BLUE\n
backend → ESP32: LED:3:GREEN\n
backend → ESP32: LED:3:GREY\n  # firmware can map GREY to LEDs off
```

Firmware must send **all current sensor states after startup/reconnect and periodically thereafter**, plus each debounced change immediately. Real-mode presence starts unknown; requests stay blocked until that slot reports present. Partial lines are buffered, invalid/oversized frames discarded, duplicate presence reports ignored. Unknown slot numbers are ignored with a warning.

The USB thread only parses messages. It forwards them to the event loop, where one lock serializes database transitions, timers and requests. LED writes run off the event loop. USB loss invalidates pending reservations and presence; reconnect retries the same real port every 2 seconds. **A running real connection never silently switches to mock mode.** Initial `auto` fallback is for development; deploy with `SERIAL_MODE=real`.

## State rules

| Trigger | Previous state | Result |
| --- | --- | --- |
| Authenticated request, presence true | RED | BLUE for 1.5 s, then GREEN |
| Removal before monotonic 15 s deadline | GREEN | GREY, holder assigned, CHECK_OUT |
| No removal at deadline | GREEN | RED; no checkout log |
| Removal without valid grant, including during processing or late | RED / BLUE / GREEN | AMBER, alert, UNAUTHORIZED |
| Physical return | GREY | RED, CHECK_IN attributed to recorded holder |
| Physical return | AMBER | Stays AMBER until admin resolution |
| Admin resolves, presence true | AMBER | RED, alerts marked resolved |
| Restart / USB disconnect | BLUE / GREEN | RED, reservation cancelled |

Reservation ownership is in memory and distinct from `held_by_user_id`, which is assigned only on physical checkout. Each slot has its own task; all mutations are serialized. Monotonic time guards boundary races. Shutdown cancels timers, attempts red LED commands and joins the serial thread. On restart, taken keys, logs and alerts persist; stale pending grants do not.

## Structure and tests

```text
main.py                 App factory, lifespan, safe startup/cleanup
config.py               Environment settings
database.py             SQLite sessions, WAL, foreign keys, single-owner lock
models.py               User / KeySlot / AccessLog / Alert
security.py             Password hashes, fixed-algorithm signed tokens
serial_manager.py       USB thread, protocol framing, writes, mock/fallback
service.py              Guarded transaction state machine and deadlines
websocket_manager.py    Bounded non-blocking client queues
routes.py               REST, auth/role checks, both WebSocket aliases
manage.py               Offline user creation/password rotation CLI
tests/test_backend.py   API, timers, WebSockets, serial thread and failure tests
```

```sh
pip install -r requirements-dev.txt
python -m pytest -q
```

The SQLAlchemy sessions are short-lived, never shared across threads. Small SQLite transactions are synchronous under the service lock: appropriate for one local cabinet, not a high-throughput fleet. Exactly one Uvicorn worker must own this database and serial port; do not use multiple databases against the same device. `--reload` is optional in mock development but inappropriate for controlling real hardware.

## Integration and operational limits

- Map backend RED/BLUE/GREEN/GREY/AMBER to the mobile client's available/processing/granted/taken/alert. Replace mock grants with REST requests and WebSocket snapshots. `expires_at` plus `server_time` gives the UI countdown; backend monotonic time remains authoritative. USB hardware, not a mobile button, confirms checkout.
- On a phone, `localhost` is the phone. Bind the backend to an appropriate LAN interface and use the computer's LAN address after configuring network access. Use HTTPS/WSS and explicit allowed origins when exposing the service.
- The requested LED-only serial protocol has no device identity, acknowledgement, heartbeat or cryptographic integrity. A successful write is not proof an LED/lock acted. A silent-but-open serial link cannot be detected reliably with this protocol. Firmware must enforce a 15-second green timeout and fail-safe output on host loss; add device acknowledgements/heartbeats before unattended physical-access deployment.
- SQLite commits and serial writes cannot be one atomic transaction. Sensor facts and alerts are persisted before LED commands; a write error fails closed and broadcasts offline. Firmware must enforce safe behavior if the backend crashes between these steps. This code controls LED commands, not a physical lock actuator.
- Bearer tokens are signed (stronger than an unverified mock JWT), but this is not full SSO: no refresh/revocation endpoint, MFA or account lifecycle API. Short-lived tokens are reissued on login; changing the signing secret invalidates all of them. Protect the database and secret, and add organization identity policy for deployment.
- The requested Alert schema stores `resolved` but no resolver/time audit fields. Resolution actor is included in the live event only. Add an audit migration if durable resolution attribution is required. `CHECK_IN.user_id` identifies the recorded holder, not a proven identity of the person returning a key.
- Use migration tooling before evolving a deployed schema. Back up SQLite using its backup API or stop the server first; do not copy only the `.db` file while WAL writes are active. Global logs expose employee activity to authenticated employees as requested; tighten that policy for organizations requiring it.

Implementation references: [FastAPI lifespan](https://fastapi.tiangolo.com/advanced/events/), [FastAPI WebSockets](https://fastapi.tiangolo.com/advanced/websockets/), [SQLAlchemy SQLite](https://docs.sqlalchemy.org/en/20/dialects/sqlite.html), [pyserial API](https://pyserial.readthedocs.io/en/latest/pyserial_api.html).
