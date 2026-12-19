# Project Aegis — Status, Completed Improvements & Roadmap

This document tracks what has been completed across the software-side platform and outlines the remaining frontend polish and deferred physical hardware integration tasks.

---

## 1. Completed Platform & Security Deliverables

### Core Architecture & Frontend Migration
- **JWT Authentication in UI**: `frontend/src/components/LoginModal.jsx` and `frontend/src/api/client.js` authenticate directly against `POST /api/v1/auth/token` and `GET /api/v1/auth/me` using real HS256 JWTs.
- **Vite + React Build (`frontend/src/`)**: Migrated from single-file CDN scripts to modular Vite + React 18 + Tailwind CSS (`src/App.jsx`, `src/components/`, `src/api/client.js`).
- **Collection Endpoints & Pagination**: Implemented `GET /api/v1/commands`, `GET /api/v1/audit`, `GET /api/v1/devices`, and `GET /api/v1/operators` with `limit` and `offset` query pagination.
- **Authoritative Policy Verdict**: `POST /api/v1/commands` returns `decision`, `reason_code`, and `reason` directly from the backend policy engine.
- **Operator Management API**: Full `operator_admin` endpoints (`/api/v1/operators*`) and UI panel (`OperatorAdminPanel.jsx`).

### Security, FSM & Backend Hardening
- **Consistent Actuator FSM (`motor-01` & `pump-02`)**: `state_machine.py` and `execution_guard_service.py` enforce `START`/`STOP` state transitions while allowing approved control actions (`configure`, `disable`, `enable`, `reset`, `set`) across both `motor-01` and `pump-02`.
- **SQLite ↔ Simulated Twin Sync**: `sync_simulated_gateway_from_db()` hydrates `SimulatedNodeMcuGateway` from persisted `device_states` on FastAPI startup (`lifespan`) and before simulated command execution / fault injection.
- **Registered Target & Strict Parameter Validation**: `POST /api/v1/commands` validates `target` against registered devices (`422 UNREGISTERED_TARGET_DEVICE`), and `CommandRequest` rejects unexpected `parameters` keys on supported actions.
- **Device-Assignment Consistency**: `ensure_device_assigned` is enforced on `/devices/{id}/state`, `/devices/{id}/simulate-fault`, `/commands/{id}/simulate`, and `/commands/{id}/execute`.
- **REVIEW Command Expiry**: `REVIEW` commands store `expires_at` (`AEGIS_COMMAND_REVIEW_EXPIRY_SECONDS`, default `900s`); expired approvals are rejected with `409 COMMAND_REVIEW_EXPIRED` and blocked by the execution guard (`APPROVAL_EXPIRED`).
- **Structured JSON Logging & Request Tracing**: `JsonLogFormatter` (`app/core/logging.py`) and HTTP middleware (`app/main.py`) emit single-line JSON logs with `X-Request-ID` and `duration_ms`.
- **Dedicated Execution Audit Events & Tests**: `audit_events` records `EXECUTION_SUCCEEDED` and `EXECUTION_FAILED` protected by append-only SQLite triggers, verified alongside automated end-to-end simulated execution and latency tests (`tests/api/test_workflow_latency.py`, `tests/test_fail_safe.py`).

---

## 2. Remaining Software-Side Work (UI Polish & Optional Enhancements)

1. **Frontend UX Fixes (`frontend/src/`)**:
   - Read operating temperature limits dynamically from the backend rather than hardcoding `0°C` / `85°C` in `DeviceTwinCard.jsx`, and expose `start_motor` / `stop_motor` fault presets.
   - Store approval justification notes per command card in `App.jsx` instead of one shared input string.
   - Wire `api.revokeDevice` into `OperatorAdminPanel.jsx` with a **Revoke** action on assigned devices.
   - Add CSV/JSON export in the **Audit Vault** tab and replace `alert(...)` calls with inline error banners.
2. **Optional Enterprise Hardening**:
   - Optional separation-of-duties toggle preventing a user holding both `requester` and `approver` from approving their own command.
   - Rate limiting / lockout on `POST /api/v1/auth/token`.
   - Real-time Server-Sent Events (SSE) or WebSockets to supplement 3s polling.
   - Frontend component / E2E tests and Dockerfiles / CI workflow.

---

## 3. Deferred Physical Hardware Integration (NodeMCU ESP8266)

Physical hardware integration is intentionally separated from Simulated Twin software work and scheduled for hardware bench testing:
1. **Background Hardware Telemetry Sync**: Poll `HttpNodeMcuGateway.read_state()` periodically when `AEGIS_GATEWAY_MODE=nodemcu_http` and permit `DEVICE_AUTHENTICATED` provenance in `execution_guard_service.py` once verified.
2. **ESP8266 Firmware Hardening (`firmware/nodemcu_aegis/nodemcu_aegis.ino`)**:
   - Enforce the `HEARTBEAT_TIMEOUT_MS` watchdog inside `loop()`.
   - Add HMAC-SHA256 verification matching `X-Aegis-Timestamp` / `X-Aegis-Signature`.
   - Support dynamic device IDs / `/fault` alignment or explicit unsupported-action `409` responses.
