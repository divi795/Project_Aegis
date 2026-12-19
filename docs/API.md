# Project Aegis — REST API Reference

Base URL (local development): `http://localhost:8000`  
API Prefix: `/api/v1`

All `/api/v1/*` business routes require `Authorization: Bearer <jwt>` and `AEGIS_AUTH_ENABLED=true`.

---

## Health

### `GET /health` and `GET /api/v1/health`
Unauthenticated liveness and subsystem readiness check (SQLite database, auth status, safety configuration, and active device gateway status).

---

## Authentication

### `POST /api/v1/auth/token`
OAuth2 password flow (`application/x-www-form-urlencoded` with `username` and `password`). Returns `{ "access_token": "<jwt>", "token_type": "bearer" }`.

### `GET /api/v1/auth/me`
Returns `{ operator_id, username, is_active, roles }` for the authenticated bearer token.

---

## Commands & Execution

### `POST /api/v1/commands` (`commands:submit`)
Validates command envelope (`agent_id`, `action`, `target`, `parameters`, `requested_by`), evaluates deterministic policy rules, persists command & audit trail, and returns:
```json
{
  "command_id": "uuid",
  "status": "RECEIVED",
  "message": "Command received; no device action has been executed.",
  "decision": "REVIEW",
  "reason_code": "STATE_CHANGE_REQUIRES_REVIEW",
  "reason": "The supported state-changing action requires human review."
}
```

### `GET /api/v1/commands` (any of `commands:submit`, `commands:approve`, `simulation:run`, `audit:read`)
Lists persisted commands joined with metadata, approval, simulation, and execution status. Supports `?status=REVIEW&limit=100`.

### `GET /api/v1/commands/{command_id}`
Retrieves full summary details for a single command.

### `POST /api/v1/commands/{command_id}/simulate` (`simulation:run`)
Dry-run eligibility check (`evaluate_execution_eligibility` + safety envelope + motor FSM). Never actuates hardware (`physical_command_sent: "false"`).

### `POST /api/v1/commands/{command_id}/execute` (`simulation:run` + exact device assignment)
Runs `evaluate_execution_eligibility`, dispatches actuation to the configured `DeviceGateway` (`simulated` or `nodemcu_http`), persists updated device state, records `execution_results`, and logs `EXECUTION_COMPLETED` to `audit_events`.

---

## Approvals (Human-in-the-Loop)

### `POST /api/v1/approvals/{command_id}` (`commands:approve`)
Submits `APPROVE` or `REJECT` with `operator_id` and non-empty `reason` for a command in `REVIEW` status.

### `GET /api/v1/approvals/{command_id}` (`commands:approve`)
Returns the recorded `ApprovalResponse`.

---

## Devices & Virtual Fault Injection

### `GET /api/v1/devices` (`device_state:read`)
Lists devices assigned to the authenticated operator along with their latest persisted state.

### `POST /api/v1/devices/{device_id}/state` (`telemetry:write` + exact device assignment)
Ingests validated device telemetry with monotonic timestamp enforcement and `OPERATOR_REPORTED` provenance.

### `GET /api/v1/devices/{device_id}/state` (`device_state:read` + exact device assignment)
Returns the latest persisted device state.

### `POST /api/v1/devices/{device_id}/simulate-fault` (`telemetry:write` + exact device assignment)
Applies a virtual twin preset (`nominal`, `overheat`, `cool_down`, `trip_estop`, `clear_estop`, `disconnect`, `reconnect`, `start_motor`, `stop_motor`) and persists the updated telemetry snapshot.

---

## Audit Trail

### `GET /api/v1/audit` (`audit:read`)
Lists recent append-only audit events (`?command_id=...&decision=...&limit=100`).

### `GET /api/v1/audit/{command_id}` (`audit:read`)
Returns chronologically ordered audit events for a specific command.

---

## Operator Management (`operators:manage`)

- `GET /api/v1/operators` — List all operators, roles, and assigned devices.
- `POST /api/v1/operators` — Create an operator (`username`, `password`, `roles`).
- `PATCH /api/v1/operators/{operator_id}/status` — Activate or deactivate an operator (`{ "is_active": true|false }`).
- `POST /api/v1/operators/{operator_id}/devices` — Bind an exact `device_id` to a `simulator` operator.
- `DELETE /api/v1/operators/{operator_id}/devices/{device_id}` — Revoke a device binding.
