# Project Aegis — Complete Team Testing & Verification Guide

This guide explains how to test **every module, security control, safety rule, UI workflow, database invariant, and IoT gateway mode** in Project Aegis. It is organized both as a quick end-to-end smoke check and as a **per-member verification checklist** matching the 5-member team split.

---

## 1. Quick Automated Verification (All Modules)

Before testing manually in the browser, verify that all automated backend tests, lint checks, and frontend builds pass.

### Backend Automated Suite (147 Tests)
```powershell
cd backend
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```
Expected result: `Ran 147 tests ... OK`.

### Backend Static Lint Check
```powershell
cd backend
.\.venv\Scripts\python.exe -m ruff check --select F,E9 app tests/conftest.py tests/test_fail_safe.py tests/api/test_execution_and_management.py
```
Expected result: `All checks passed!`.

### Frontend Production Build Check
```powershell
cd frontend
npm run build
```
Expected result: `vite build` completes with `dist/index.html` and bundled JS/CSS assets without errors.

---

## 2. Launching the Live Stack for Manual Testing

### Mode A: Standard Local Mode (In-Process Virtual NodeMCU Twin)
```powershell
cd f:\Project_Aegis-main
.\start_aegis.ps1
```
This script:
1. Seeds demo operators and assigns `motor-01` & `pump-02` (`python -m app.cli.seed_demo`).
2. Starts FastAPI on `http://localhost:8000` (`http://localhost:8000/docs` for Swagger UI).
3. Starts the Vite React HMI Console on `http://localhost:3000`.

### Mode B: Standalone HTTP Twin Mode (Tests Real HTTP + HMAC Transport)
```powershell
cd f:\Project_Aegis-main
.\start_aegis.ps1 -GatewayMode nodemcu_http -StartHttpSimulator
```
This also launches `python -m app.cli.nodemcu_simulator --port 8090` so backend → NodeMCU calls travel over real HTTP.

### Seeded Test Accounts
| Username | Password | Roles | Use For |
| :--- | :--- | :--- | :--- |
| `operator` | `AegisOperator!2026` | `requester`, `approver`, `simulator`, `auditor` | Full end-to-end demo |
| `admin` | `AegisAdmin!2026` | `operator_admin` + all 4 business roles | Operator management tab |
| `requester` | `AegisRequest!2026` | `requester` | Testing `commands:submit` isolation |
| `approver` | `AegisApprove!2026` | `approver` | Testing `commands:approve` isolation |
| `simulator` | `AegisSim!2026` | `simulator` | Testing telemetry, simulation & execution |
| `auditor` | `AegisAudit!2026` | `auditor` | Testing audit log read isolation |

---

## 3. Member-by-Member Verification Checklists

### Member 1 — Backend Architecture, FastAPI Endpoints & Integration
**What to verify**: Health checks, OpenAPI schema, HTTP status codes, CORS, and gateway integration.

1. **Health & Readiness**:
   - Open `http://localhost:8000/health` and `http://localhost:8000/api/v1/health`.
   - Confirm `"status": "healthy"`, `"database": "connected"`, `"auth_enabled": true`, `"safety_configured": true`, and `"gateway_mode": "simulated"` (or `"nodemcu_http"`).
2. **Swagger / OpenAPI Docs**:
   - Open `http://localhost:8000/docs`.
   - Click **Authorize**, log in with `operator` / `AegisOperator!2026`, and confirm all `/api/v1/*` routes appear with OAuth2 scopes.
3. **End-to-End API Lifecycle**:
   - `POST /api/v1/commands` → `202 Accepted` with `command_id`, `decision`, `reason_code`, `reason`.
   - `GET /api/v1/commands` and `GET /api/v1/commands/{command_id}` → persisted in SQLite.
   - `POST /api/v1/commands/{command_id}/execute` → `200 OK` (and repeating it returns `409 EXECUTION_ALREADY_EXISTS`).
4. **Automated Tests**:
   ```powershell
   cd backend
   .\.venv\Scripts\python.exe -m unittest tests/api/test_commands.py tests/api/test_execution_and_management.py -v
   ```

---

### Member 2 — Frontend UI Dashboard & Supervisory HMI
**What to verify**: Login flow, UI synchronization with SQLite, HITL queue, Digital Twin controls, and API Inspector.

1. **JWT Login & Header Status**:
   - Open `http://localhost:3000`. Confirm header shows `API: ONLINE (v1.0.0)` and `GW: simulated`.
   - Click **Sign In (JWT)** → use quick-fill `operator` → verify header displays `operator (requester, approver, simulator, auditor)`.
2. **Command Ingress & Verdict Display**:
   - Select **`inspect`**, click **Dispatch Command to Gatekeeper** → banner shows `ALLOW` (`READ_ONLY_ACTION_APPROVED`).
   - Select **`start`**, click **Dispatch Command to Gatekeeper** → banner shows `REVIEW` (`STATE_CHANGE_REQUIRES_REVIEW`) and the command immediately appears in **Human-in-the-Loop Operator Console**.
   - Refresh the browser (`F5`) → confirm the pending command and **Persisted Command History** reload from SQLite.
3. **Approval, Dry-Run Simulation & Execution**:
   - Click **Approve & Permit** on the `start` command → select it → click **Dry-Run Simulate** (verify `physical_command_sent: "false"`) → click **Execute on Gateway** (verify `motor-01` rotor starts spinning, status becomes `ENERGIZED (RUNNING)`, and temperature increases by `+4.5°C`).
4. **API Inspector & Audit Vault Tabs**:
   - Open **API Inspector** tab → verify HTTP methods, status badges (`200`, `201`, `202`, `409`), latencies, and JSON payloads are recorded.
   - Open **Audit Vault** tab → filter by `ALLOW` / `REVIEW` / `DENY` or Command UUID.

---

### Member 3 — Cybersecurity, Authentication, RBAC & Input Validation
**What to verify**: Fail-closed auth, Argon2id hashing, role isolation, device assignment enforcement, and strict schema validation.

1. **Unauthenticated & Invalid Token Rejection**:
   - Sign out in the UI (or call `GET /api/v1/commands` without `Authorization` header) → must return `401 Unauthorized`.
   - Calling with a bogus bearer token → must return `401 Unauthorized`.
2. **Disabled Auth Fails Closed**:
   - Start uvicorn with `AEGIS_AUTH_ENABLED=false` and hit `POST /api/v1/commands` → must return `503 Service Unavailable` (never bypasses auth).
3. **Strict RBAC Role Isolation** (test in UI by switching demo accounts via **Switch**):
   - Sign in as `requester`: can submit commands, **cannot** approve/simulate/execute/read audit (`403 Forbidden`).
   - Sign in as `approver`: can approve/reject `REVIEW` commands, **cannot** submit or simulate (`403 Forbidden`).
   - Sign in as `auditor`: can read **Audit Vault**, **cannot** submit, approve, or modify telemetry.
   - Sign in as `admin`: **Operators** tab appears; verify creating a new operator, toggling `Disable`/`Enable` (disabled users immediately get `401`), and binding a device to a `simulator` user.
4. **Strict JSON & Parameter Bounds Validation**:
   - Try submitting `POST /api/v1/commands` with an extra unknown field (e.g., `"bypass": true`), blank `action`, or `parameters: { "target_rpm": -500 }` → must return `422 Unprocessable Content`.
   - Try spoofing `"provenance": "DEVICE_AUTHENTICATED"` in `POST /api/v1/devices/motor-01/state` → must return `422`.
5. **Exact Device Assignment**:
   - Try reading/writing `/api/v1/devices/unassigned-motor/state` → must return `403 Forbidden` (`The operator is not assigned to this device.`).
6. **Automated Tests**:
   ```powershell
   cd backend
   .\.venv\Scripts\python.exe -m unittest tests/test_auth_service.py tests/api/test_auth.py tests/api/test_authorization.py -v
   ```

---

### Member 4 — Policy Engine, Safety Layer, Motor FSM & IoT / Simulation
**What to verify**: `ALLOW`/`DENY`/`REVIEW` rules, safety envelope checks, Motor FSM transitions, and Virtual + Physical NodeMCU behavior.

1. **Policy Classification Rules**:
   - `inspect` → `ALLOW` (`READ_ONLY_ACTION_APPROVED`)
   - `start`, `stop`, `set`, `configure`, `enable`, `disable`, `reset` → `REVIEW` (`STATE_CHANGE_REQUIRES_REVIEW`)
   - `override_power_grid` (or any unknown action) → `DENY` (`UNKNOWN_OR_UNSUPPORTED_ACTION`); attempting to approve or simulate it returns `409 Conflict`.
2. **Motor Finite State Machine (FSM)**:
   - When `motor-01` is `DE-ENERGIZED (OFF)`, dispatching + approving **`stop`** and clicking **Dry-Run Simulate** or **Execute** must fail with `409` (`FSM_INVALID_TRANSITION`).
   - When `motor-01` is `ENERGIZED (RUNNING)`, dispatching + approving **`start`** must fail with `409` (`FSM_INVALID_TRANSITION`).
   - Only `STOPPED + START -> RUNNING` and `RUNNING + STOP -> STOPPED` are permitted.
3. **Physical Safety Guard Fault Matrix (Test via UI Fault Presets on Digital Twin Card)**:
   - Click **Nominal Safe** → telemetry resets (`42.5°C`, `ONLINE`, `E-Stop ARMED`).
   - Click **Overheat (98.5°C)** → try simulating/executing `inspect` or `start` → blocked with `409` (`SAFETY_GATE_OPERATING_TEMPERATURE_OUT_OF_RANGE`). Click **Cool Down (38°C)** to recover.
   - Click **Trip E-Stop** → try simulating/executing → blocked with `409` (`SAFETY_GATE_EMERGENCY_STOP_ACTIVE`). Click **Clear E-Stop** to recover.
   - Click **Disconnect** → try simulating/executing → blocked with `409` (`SAFETY_GATE_DEVICE_DISCONNECTED`). Click **Reconnect** to recover.
   - Wait > `120` seconds without posting telemetry → blocked with `409` (`SAFETY_GATE_DEVICE_STATE_STALE`).
4. **Standalone HTTP Simulator & Physical NodeMCU**:
   - Run Mode B (`.\start_aegis.ps1 -GatewayMode nodemcu_http -StartHttpSimulator`) and execute `start`/`stop` — verify the port `8090` simulator logs `/execute` calls.
   - If using real ESP8266 hardware, follow [IOT_INTEGRATION.md](IOT_INTEGRATION.md) to flash `firmware/nodemcu_aegis/nodemcu_aegis.ino` and test physical relay `D1` + E-stop pin `D2`.
5. **Automated Tests**:
   ```powershell
   cd backend
   .\.venv\Scripts\python.exe -m unittest tests/test_decision_workflow.py tests/test_safety_service.py tests/test_state_transitions.py tests/test_execution_guard_service.py tests/test_fail_safe.py -v
   ```

---

### Member 5 — SQLite Database, Audit Logging, Migrations & Reliability
**What to verify**: Schema migrations, append-only immutability triggers, atomic rollback, and latency.

1. **Audit Trail Completeness**:
   - Run a command through `POST /commands` → `POST /approvals/{id}` → `POST /simulate` → `POST /execute`.
   - Call `GET /api/v1/audit/{command_id}` (or inspect in **Audit Vault**) and verify chronological events:
     `COMMAND_RECEIVED` → `COMMAND_DECISION` → `APPROVAL_GRANTED` → `SIMULATION_COMPLETED` → `COMMAND_DECISION` (`EXECUTION_COMPLETED`).
2. **Append-Only Tamper Protection**:
   - Open `backend/project_aegis.sqlite3` with `sqlite3` (or run `test_audit.py`) and attempt `UPDATE audit_events SET reason='hacked'` or `DELETE FROM audit_events` or `DELETE FROM telemetry_audit_events`.
   - SQLite triggers (`audit_events_prevent_update`, `audit_events_prevent_delete`, `telemetry_audit_prevent_update`, `telemetry_audit_prevent_delete`) must abort with `IntegrityError`.
3. **Latency Verification**:
   - Check the **API Inspector** tab in the UI after dispatching commands, approvals, and simulated executions. Local policy ingress and simulation checks should consistently complete in single-digit to low-double-digit milliseconds.
4. **Automated Tests**:
   ```powershell
   cd backend
   .\.venv\Scripts\python.exe -m unittest tests/test_db_migrations.py tests/test_legacy_audit_migration.py tests/api/test_audit.py tests/api/test_approvals.py tests/api/test_device_states.py tests/api/test_simulations.py -v
   ```

---

## 4. Final Pre-Demo Sign-Off Checklist

- [ ] `python -m unittest discover -s tests -v` passes all 147 tests.
- [ ] `npm run build` in `frontend/` succeeds cleanly.
- [ ] `.\start_aegis.ps1` boots backend (`:8000`) and frontend (`:3000`) with zero console errors.
- [ ] Demo flow verified live: `inspect` (`ALLOW`), `override_power_grid` (`DENY`), `start` (`REVIEW` → `APPROVE` → `Simulate` → `Execute`), and at least one Safety Gate block (`Overheat` or `Trip E-Stop`) + one `FSM_INVALID_TRANSITION` block.
- [ ] Audit Vault shows complete immutable trail for every action tested.
