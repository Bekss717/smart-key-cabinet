# FastAPI / physical cabinet integration

This application is a functional, in-memory prototype with a modular frontend structure. It is not a deployed access-control system. Authentication, registration, presence and device operations are explicitly simulated. No password is stored; reloading resets the cabinet and history. Same-identity logins within a session preserve that user's history. Theme is session-local.

## Proposed REST contract

| Endpoint | Purpose |
| --- | --- |
| POST /auth/login | Validate credentials; return stable user ID and short-lived access token |
| POST /auth/register | Create an employee subject to organization approval |
| POST /auth/refresh | Rotate a refresh token stored with Expo SecureStore |
| POST /auth/logout | Revoke session and cancel outstanding reservations |
| GET /cabinets/{id} | Authoritative slot snapshot, revision and server time |
| POST /slots/{id}/reservations | Authorize user, atomically reserve a present key; accept Idempotency-Key |
| DELETE /reservations/{id} | Cancel reservation if still pending |
| GET /events?cursor=... | Paginated global activity, scoped to permitted organization |
| GET /me/checkouts?cursor=... | Server-filtered personal checkout history |

The reservation response should include `reservationId`, `slotId`, `status`, `expiresAt`, `serverTime` and monotonic `revision`. Return 409 for occupied slots, 403 for denied access and a retryable error for an offline cabinet. Never let the client extend the physical reservation. With uncertain network outcomes, reconcile using the idempotency key and a snapshot before retrying.

## WebSocket contract

Subscribe to authenticated `/ws/cabinets/{id}`. Each message contains `eventId`, `revision`, `serverTime`, `type`, `slotId`, full new slot state and the activity event, if any. Types: `reservation.processing`, `reservation.granted`, `reservation.expired`, `key.checked_out`, `key.returned`, `key.unauthorized`, `cabinet.online`, `cabinet.offline`.

Validate message schemas before dispatch. Deduplicate event IDs, reject old revisions and fetch a snapshot on gaps. Reconnect with bounded exponential backoff/jitter and resume from a cursor. On app resume, fetch current state and reconcile server clock offset before enabling requests. Server and firmware enforce the deadline independently of the app.

Replace `send` and the mock tick in `src/context/CabinetContext.js` with a service adapter that applies server-confirmed transitions. The current reducer is deterministic for tests and a local simulator; it must not be used as authorization on a real device. Do not automatically fall back to simulated grants on API failure.

## Sensor authority

The cabinet sensor, not the mobile pull/return button, confirms removal or insertion. Firmware owns LED output: present=#EF4444, validating=#3B82F6, granted=#10B981, absent=#64748B, unauthorized=#F59E0B. Amber persists until an authorized resolution and verified physical state; an unknown extractor must not be attributed to the signed-in employee. Hide simulator actions in production.

Production completion includes real identity/role enforcement, TLS, secure token storage, auditable durable events, retention policy, conflict handling across users, offline/reconnect UX, server-side rate limiting, device authentication, accessibility/device QA and deployment configuration. Keep credentials and cabinet secrets out of EXPO_PUBLIC variables and the JavaScript bundle.
