# Validation

## Authentication update

32 backend tests now pass, including strict credential failures and no automatic user creation even with the old seed environment variable. Test accounts are provisioned explicitly in test fixtures only. The remaining notes below record the prior backend validation; the physical-hardware limitations remain unchanged.

- 30 tests passed on Python 3.12.14 / Windows: REST authentication and role checks, signed token expiry, complete pickup/return flow, duplicate/conflicting requests, exact-deadline extraction, independent slots, duplicate sensor frames, alerts and resolution, disconnected/failed serial writes, restart recovery, single-process lease, both WebSocket aliases, slow clients, serial framing and background-thread delivery.
- A real Uvicorn subprocess was exercised over HTTP and WebSocket with mock hardware, including default 1.5-second processing and a measured full 15-second expiry, checkout, return, critical alarm, rejected unsafe resolution, physical restoration and successful resolution.
- Ruff source checks passed with the included Python 3.10 configuration.
- pip successfully resolved the declared dependencies for Python 3.10 on Windows. Tests ran on Python 3.12, not a Python 3.10 interpreter.
- Tested packages: FastAPI 0.143.0, Uvicorn 0.54.0, SQLAlchemy 2.0.54, pyserial 3.5, Starlette 0.52.1, websockets 15.0.1, Pydantic 2.14.1, HTTPX 0.28.1, pytest 9.1.1. The test client emitted one upstream AnyIO alias deprecation warning; no tests failed.
- No physical ESP32/Arduino, real COM port, LED strip or lock was available for validation. Hardware must implement the startup/periodic sensor reporting and firmware deadline behavior described in README.md.

`constraints-tested.txt` records the tested dependency environment. For matching versions, install with `pip install -r requirements-dev.txt -c constraints-tested.txt`; omit `-dev` for runtime only. Additional platform-specific dependencies may be selected on non-Windows systems.
