# Project Aegis — Backend API

FastAPI + SQLite middleware implementing deterministic command policy classification, human-in-the-loop approvals, physical safety verification, finite-state-machine checks, JWT/RBAC authentication, and append-only audit logging.

---

## Prerequisites

- Python 3.10+ (tested up to Python 3.14)
- `pip` / `venv`

---

## Installation

```powershell
cd backend
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

For running tests and linting tools:

```powershell
pip install -r requirements-dev.txt
```

---

## Configuration

Copy `.env.example` to `.env` or set the environment variables in your shell:

```ini
# Safety Envelope (required for simulation safety checks to pass)
AEGIS_SAFETY_MINIMUM_OPERATING_TEMPERATURE_C=0
AEGIS_SAFETY_MAXIMUM_OPERATING_TEMPERATURE_C=85
AEGIS_SAFETY_MAXIMUM_STATE_AGE_SECONDS=120

# Authentication (required for all protected /api/v1/* endpoints)
AEGIS_AUTH_ENABLED=true
AEGIS_AUTH_JWT_SIGNING_SECRET=change-this-to-a-32-plus-character-random-secret
AEGIS_AUTH_JWT_ISSUER=project-aegis
AEGIS_AUTH_JWT_AUDIENCE=project-aegis-clients
AEGIS_AUTH_ACCESS_TOKEN_EXPIRY_MINUTES=60

# Optional Review Expiry & CORS
# AEGIS_COMMAND_REVIEW_EXPIRY_SECONDS=900
# AEGIS_CORS_ALLOW_ORIGINS=http://localhost:3000,http://127.0.0.1:3000

# Optional SQLite database path override (defaults to backend/project_aegis.sqlite3)
# AEGIS_DATABASE_PATH=./project_aegis.sqlite3
```

### Important Behavior Notes
1. **Authentication cannot be bypassed on business routes**: When `AEGIS_AUTH_ENABLED=false`, `/api/v1/*` business routes return `503 Service Unavailable` (`Authentication is unavailable.`).
2. **JWT Signing Secret**: Must be at least 32 non-whitespace characters when `AEGIS_AUTH_ENABLED=true`.
3. **Safety Envelope**: If any of the 3 `AEGIS_SAFETY_*` values are unset, `POST /api/v1/commands/{command_id}/simulate` and `/execute` fail closed with `409 Conflict` (`SAFETY_GATE_SAFETY_CONFIGURATION_MISSING`).
4. **Registered Target & Parameter Validation**: `POST /api/v1/commands` requires `target` to be a registered device (`422 UNREGISTERED_TARGET_DEVICE`) and rejects unexpected `parameters` keys on supported actions.
5. **REVIEW Expiry & Twin Sync**: `REVIEW` commands expire after `AEGIS_COMMAND_REVIEW_EXPIRY_SECONDS` (`900s` default); `SimulatedNodeMcuGateway` syncs from SQLite `device_states` on startup and before simulated executions/faults.

---

## Operator & Device Provisioning (CLI)

Before logging in via `POST /api/v1/auth/token`, create at least one operator account and assign devices to `simulator` operators:

### Create an Operator
```powershell
python -m app.cli.create_operator
```
Prompts for:
- `Username`: normalized to lowercase trimmed string
- `Password` / `Confirm password`: hashed with Argon2id (`pwdlib[argon2]`)
- `Roles (comma-separated)`: any combination of `requester,approver,simulator,auditor,operator_admin`

### Assign a Device to a Simulator Operator
```powershell
python -m app.cli.assign_operator_device
```
Prompts for:
- `Simulator username` (must already hold the `simulator` role)
- `Exact device ID to assign` (e.g., `motor-01`; wildcards like `*` are rejected)

### One-Command Demo Bootstrap (`seed_demo`)
To create standard demo operators (`operator`, `admin`, `requester`, `approver`, `simulator`, `auditor`), bind `motor-01` & `pump-02`, and seed initial safe telemetry:
```powershell
python -m app.cli.seed_demo
```

### Standalone Virtual NodeMCU HTTP Server
To test `AEGIS_GATEWAY_MODE=nodemcu_http` over real HTTP + HMAC without physical ESP8266 hardware:
```powershell
python -m app.cli.nodemcu_simulator --port 8090
```

---

## Running the Server

```powershell
uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
```

- Health check: `GET http://localhost:8000/health`
- Swagger UI: `http://localhost:8000/docs`
- ReDoc: `http://localhost:8000/redoc`

---

## Running Tests

The test suite uses Python's built-in `unittest` framework:

```powershell
python -m unittest discover -s tests -v
```

### Test Coverage Map
- `tests/api/test_auth.py` — Token issuance (`/auth/token`) and `/auth/me`
- `tests/api/test_authorization.py` — RBAC scopes, deactivated users, and device assignment checks
- `tests/api/test_commands.py` — Command ingress validation and UUID generation
- `tests/api/test_approvals.py` — Human-in-the-loop approval/rejection workflow and conflicts
- `tests/api/test_device_states.py` — Telemetry ingestion, timestamp monotonicity, and provenance
- `tests/api/test_simulations.py` — Simulation eligibility, safety gates, actuator FSM (`motor-01` & `pump-02`), and single-run enforcement
- `tests/api/test_execution_and_management.py` — Simulated & HTTP twin execution, gateway sync, operator management, pagination, and structured JSON logging
- `tests/api/test_workflow_latency.py` — End-to-end simulated lifecycle, append-only execution audit trail (`EXECUTION_SUCCEEDED`), and latency budget verification
- `tests/test_db_migrations.py` & `tests/test_legacy_audit_migration.py` — Idempotent SQLite migrations and audit triggers
- `tests/test_safety_service.py`, `tests/test_state_transitions.py`, `tests/test_execution_guard_service.py`, `tests/test_fail_safe.py` — Safety envelope, actuator FSM, and fail-closed unit tests
