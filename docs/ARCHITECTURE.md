# Project Aegis — System Architecture

Project Aegis is a deterministic cyber-physical command gatekeeper designed to prevent unvalidated AI-generated or remote commands from directly actuating physical hardware.

---

## 1. End-to-End Command Pipeline

```mermaid
flowchart TD
    A["AI Agent / User"] -->|"POST /api/v1/commands (Bearer JWT)"| B["FastAPI Ingress, Registered Target & Strict Schema Validation"]
    B --> C["RBAC Check: commands:submit"]
    C --> D["Policy Engine (app/policies/command_rules.py)"]

    D -->|"inspect"| E["ALLOW (READ_ONLY_ACTION_APPROVED)"]
    D -->|"configure, disable, enable, reset, set, start, stop"| F["REVIEW (expires_at = created_at + review_expiry_seconds)"]
    D -->|"anything else"| G["DENY (UNKNOWN_OR_UNSUPPORTED_ACTION)"]

    F --> H["Operator Review Queue (POST /api/v1/approvals/{command_id})"]
    H -->|"EXPIRED"| EX["409 COMMAND_REVIEW_EXPIRED + Audit DENY"]
    H -->|"REJECT"| I["Status = REJECTED (Blocked)"]
    H -->|"APPROVE"| J["Status = APPROVED"]

    E --> K["Execution Guard (evaluate_execution_eligibility)"]
    J --> K

    K --> L["Device Telemetry & Safety Checks (evaluate_safety)"]
    L -->|"UNSAFE / MISSING / STALE"| M["BLOCKED + Audit COMMAND_DECISION(DENY)"]
    L -->|"SAFE"| N{"Target in {motor-01, pump-02} & action != inspect?"}

    N -->|"Yes"| O["Actuator FSM Check (evaluate_motor_transition)"]
    N -->|"No"| P["EXECUTION_ELIGIBLE"]
    O -->|"Invalid Transition"| M
    O -->|"Valid Transition (start/stop/control)"| P

    P --> Q["POST /simulate -> Simulation Record (physical_command_sent = false)"]
    P --> R["POST /execute -> Device Gateway (Simulated Twin | NodeMCU HTTP)"]
    R -->|"Success"| S["Persist Device State + Audit EXECUTION_SUCCEEDED"]
    R -->|"Gateway Error"| T["502 Bad Gateway + Audit EXECUTION_FAILED"]
```

---

## 2. Deterministic Policy Rules (`app/policies/command_rules.py`)

| Normalized Action (`action.strip().casefold()`) | Decision | Reason Code | Notes |
| :--- | :--- | :--- | :--- |
| `inspect` | `ALLOW` | `READ_ONLY_ACTION_APPROVED` | Classified as read-only; still undergoes safety checks before simulation |
| `configure`, `disable`, `enable`, `reset`, `set`, `start`, `stop` | `REVIEW` | `STATE_CHANGE_REQUIRES_REVIEW` | Held until an operator with `commands:approve` submits `APPROVE` or `REJECT` |
| Any other string | `DENY` | `UNKNOWN_OR_UNSUPPORTED_ACTION` | Fail-closed whitelist rejection at ingress |

---

## 3. Physical Safety Envelope & Motor FSM

### Safety Checks (`app/services/safety_service.py`)
`evaluate_safety` fails closed unless all of the following hold:
1. A persisted device state exists (`DEVICE_STATE_MISSING`).
2. `AEGIS_SAFETY_MINIMUM_OPERATING_TEMPERATURE_C`, `AEGIS_SAFETY_MAXIMUM_OPERATING_TEMPERATURE_C`, and `AEGIS_SAFETY_MAXIMUM_STATE_AGE_SECONDS` are all configured and finite (`SAFETY_CONFIGURATION_MISSING` / `SAFETY_CONFIGURATION_INVALID`).
3. `device_state.connected == True` (`DEVICE_DISCONNECTED`).
4. `device_state.emergency_stop == False` (`EMERGENCY_STOP_ACTIVE`).
5. `min_temp <= device_state.temperature <= max_temp` (`OPERATING_TEMPERATURE_OUT_OF_RANGE`).
6. State timestamp is timezone-aware, not in the future (`DEVICE_STATE_TIMESTAMP_IN_FUTURE`), and age `<= maximum_state_age_seconds` (`DEVICE_STATE_STALE`).
7. Provenance check in `execution_guard_service.py`: currently only `OPERATOR_REPORTED` is permitted (`SAFETY_GATE_UNVERIFIED_TELEMETRY_PROVENANCE`).

### Actuator Finite State Machine (`app/policies/state_machine.py` & `app/services/motor_fsm_service.py`)
Applied when `target` is in `{"motor-01", "pump-02"}` and `action != "inspect"`:

| Current State (`motor_running`) | Action | Result | Reason Code |
| :--- | :--- | :--- | :--- |
| `STOPPED` (`False`) | `START` | Allowed (`-> RUNNING`) | `FSM_TRANSITION_ALLOWED` |
| `RUNNING` (`True`) | `STOP` | Allowed (`-> STOPPED`) | `FSM_TRANSITION_ALLOWED` |
| `RUNNING` (`True`) | `START` | Blocked | `FSM_INVALID_TRANSITION` |
| `STOPPED` (`False`) | `STOP` | Blocked | `FSM_INVALID_TRANSITION` |
| Any (`STOPPED` or `RUNNING`) | `CONFIGURE`, `DISABLE`, `ENABLE`, `RESET`, `SET` | Allowed (`DISABLE`/`RESET` -> `STOPPED`) | `FSM_TRANSITION_ALLOWED` |
| Any | Any other action | Blocked | `FSM_UNSUPPORTED_ACTION` |

### Ingress Validation, Expiry & Twin Sync
- **Registered Target Validation**: `POST /api/v1/commands` verifies `target` exists in `operator_device_assignments` or `device_states` (`422 UNREGISTERED_TARGET_DEVICE` otherwise).
- **Per-Action Parameter Allowlist**: `CommandRequest` rejects unexpected keys inside `parameters` for supported actions and enforces numeric/type bounds.
- **Device Assignment Consistency**: `ensure_device_assigned` is enforced on `/devices/{id}/state`, `/devices/{id}/simulate-fault`, `/commands/{id}/simulate`, and `/commands/{id}/execute`.
- **Review Expiry**: `REVIEW` commands receive `expires_at = created_at + AEGIS_COMMAND_REVIEW_EXPIRY_SECONDS` (default `900s`). Expired approvals fail with `409 COMMAND_REVIEW_EXPIRED` and log `COMMAND_DECISION (DENY)`.
- **Simulated Twin Sync**: `sync_simulated_gateway_from_db()` hydrates `SimulatedNodeMcuGateway` from SQLite `device_states` on startup (`lifespan`) and before simulated fault/command execution.

---

## 4. Database Schema & Immutability (`app/db/session.py` & `app/db/migrations.py`)

SQLite is configured with `PRAGMA foreign_keys = ON` and sequential migrations (`schema_migrations` versions `1`, `2`, `3`):

- **`commands`**: `command_id` (PK), `status` (`ALLOW` | `DENY` | `REVIEW` | `APPROVED` | `REJECTED`), `action`, `target`.
- **`command_metadata`**: `command_id` (PK, FK -> `commands`), `agent_id`, `requested_by`, `parameters_json`, `reason_code`, `reason`, `created_at`, `expires_at`.
- **`approvals`**: `command_id` (PK, FK -> `commands`), `decision` (`APPROVE` | `REJECT`), `operator_id`, `decided_at`, `reason`.
- **`simulation_results`**: `command_id` (PK, FK -> `commands`), `status` (`SIMULATED`), `result_json`, `simulated_at`.
- **`execution_results`**: `command_id` (PK, FK -> `commands`), `gateway_mode` (`simulated` | `nodemcu_http`), `status` (`EXECUTED` | `FAILED`), `result_json`, `executed_at`.
- **`device_states`**: `device_id` (PK), `connected`, `temperature` (`-40` to `150`), `motor_running`, `emergency_stop`, `timestamp`, `provenance` (`OPERATOR_REPORTED` | `DEVICE_AUTHENTICATED` | `LEGACY_UNVERIFIED`), `reporter_operator_id`.
- **`audit_events`**: Append-only command lifecycle log (`COMMAND_RECEIVED`, `COMMAND_DECISION`, `APPROVAL_GRANTED`, `APPROVAL_REJECTED`, `SIMULATION_COMPLETED`, `EXECUTION_SUCCEEDED`, `EXECUTION_FAILED`) protected by SQLite `BEFORE UPDATE` (`audit_events_prevent_update`) and `BEFORE DELETE` (`audit_events_prevent_delete`) abort triggers.
- **`telemetry_audit_events`**: Append-only telemetry provenance log protected by `telemetry_audit_prevent_update` and `telemetry_audit_prevent_delete` triggers.
- **`operator_accounts`**, **`operator_roles`**, **`operator_device_assignments`**: Argon2id-hashed operator credentials, role assignments, and exact device ID bindings (wildcards `*` prohibited by DB `CHECK` constraint).

---

## 5. Authentication, RBAC & Observability

- **Hashing**: Argon2id via `pwdlib[argon2]`.
- **Tokens**: HS256 JWTs requiring `sub`, `iss`, `aud`, `iat`, `exp` claims.
- **Roles & Scopes**:
  - `requester`: `commands:submit`
  - `approver`: `commands:approve`
  - `simulator`: `simulation:run`, `device_state:read`, `telemetry:write`
  - `auditor`: `audit:read`
  - `operator_admin`: `operators:manage`
- **Structured Logging & Pagination**: `JsonLogFormatter` (`app/core/logging.py`) emits single-line JSON logs; HTTP middleware attaches `X-Request-ID` and logs method, path, status, and duration (`duration_ms`). Collection endpoints (`/commands`, `/audit`, `/devices`, `/operators`) support `limit` and `offset` pagination.
