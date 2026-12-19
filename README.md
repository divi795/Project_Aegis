<div align="center">

# 🛡️ Project Aegis

### Deterministic Cyber-Physical Action Gatekeeper & Human-in-the-Loop Supervisory Console

*Zero-trust command middleware that prevents unvalidated, hallucinated, or unsafe AI-agent commands from directly actuating physical IoT hardware.*

[![Python 3.10+](https://img.shields.io/badge/Python-3.10%2B-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![FastAPI](https://img.shields.io/badge/FastAPI-0.100%2B-009688?logo=fastapi&logoColor=white)](https://fastapi.tiangolo.com/)
[![React 18](https://img.shields.io/badge/React-18-61DAFB?logo=react&logoColor=black)](https://react.dev/)
[![Vite](https://img.shields.io/badge/Vite-8-646CFF?logo=vite&logoColor=white)](https://vitejs.dev/)
[![SQLite](https://img.shields.io/badge/SQLite-Append--Only_Audit-003B57?logo=sqlite&logoColor=white)](https://www.sqlite.org/)
[![Tests](https://img.shields.io/badge/Backend_Tests-160_Passing-16A34A)](#-verification--testing)

</div>

---

## Why Project Aegis?

When autonomous AI agents interact with industrial actuators, relays, or motors, a single hallucinated payload or stale sensor reading can cause physical damage. **Project Aegis** enforces a **deterministic, fail-closed security and physical-safety boundary** between AI command generators and hardware endpoints:

* **No Direct Actuation:** Every incoming command is validated, classified (`ALLOW` / `DENY` / `REVIEW`), and held until authorized.
* **Human-in-the-Loop (HITL) Governance:** State-changing commands require explicit operator approval before a configurable review window expires.
* **Physical Safety & FSM Guards:** Commands pass real-time connection, emergency-stop, thermal envelope, telemetry freshness, and finite-state-machine checks before dry-run simulation or actuation.
* **Tamper-Evident Audit Vault:** Every command, decision, approval, simulation, and execution event is recorded atomically in SQLite protected by `BEFORE UPDATE` / `BEFORE DELETE` abort triggers.
* **Hardware-Optional Digital Twin:** Run completely in software with an in-process Virtual Twin (`simulated`), over local HTTP + HMAC (`nodemcu_http` simulator), or against a physical **ESP8266 NodeMCU** relay controller.

---

## End-to-End Architecture

```mermaid
flowchart TD
    A["AI Agent / Operator"] -->|"POST /api/v1/commands (Bearer JWT)"| B["FastAPI Ingress & Strict Pydantic v2 Schema"]
    B -->|"commands:submit + Registered Target + Parameter Allowlist"| C["Deterministic Policy Engine"]

    C -->|"inspect"| D["ALLOW (READ_ONLY_ACTION_APPROVED)"]
    C -->|"start, stop, set, configure, enable, disable, reset"| E["REVIEW (Expires after TTL)"]
    C -->|"anything else"| F["DENY (Blocked & Audited)"]

    E -->|"POST /api/v1/approvals/{id}"| G{"Operator Decision"}
    G -->|"EXPIRED"| EX["409 COMMAND_REVIEW_EXPIRED"]
    G -->|"REJECT"| H["REJECTED (Blocked & Audited)"]
    G -->|"APPROVE"| I["APPROVED"]

    D --> J["Execution Guard"]
    I --> J

    J --> K["Safety Envelope + Actuator FSM (motor-01 & pump-02)"]
    K -->|"Unsafe / Stale / Invalid FSM"| L["409 BLOCKED + Audit DENY"]
    K -->|"EXECUTION_ELIGIBLE"| M["POST /simulate (Dry-Run) or POST /execute"]

    M --> N["Device Gateway (Simulated Twin | NodeMCU HTTP + HMAC)"]
    N --> O["Append-Only SQLite Audit Vault + SCADA Console"]
```

---

## Key Capabilities

### 🔐 Zero-Trust Security & RBAC (`backend/app/services/auth_service.py`)
* **Fail-Closed Auth:** HS256 JWT authentication + Argon2id password hashing (`pwdlib[argon2]`). Disabling auth (`AEGIS_AUTH_ENABLED=false`) returns `503 Service Unavailable` on all protected routes—never bypassing security.
* **Strict RBAC & Device Isolation:** Five distinct roles (`requester`, `approver`, `simulator`, `auditor`, `operator_admin`) plus exact per-device operator bindings (wildcards `*` rejected at DB level).
* **Strict Input Validation:** Unknown JSON body fields are forbidden (`extra="forbid"`), targets must match registered devices (`UNREGISTERED_TARGET_DEVICE`), and supported actions enforce per-action parameter allowlists and numeric bounds.
* **Review Window Expiry:** Pending `REVIEW` commands carry an `expires_at` deadline (`AEGIS_COMMAND_REVIEW_EXPIRY_SECONDS`, default `900s`) enforced atomically at approval and execution time.

### ⚙️ Deterministic Policy, Safety & Actuator FSM
* **Policy Rules (`app/policies/command_rules.py`):** Whitelists `inspect` (`ALLOW`), queues state-changing actions (`REVIEW`), and fail-closes everything else (`DENY`).
* **Physical Safety Gate (`app/services/safety_service.py`):** Blocks execution unless telemetry is present, device is `connected`, `emergency_stop` is inactive, temperature is within `[min, max]`, and telemetry age is within `maximum_state_age_seconds`.
* **Actuator FSM (`app/policies/state_machine.py`):** Enforces valid `STOPPED ↔ RUNNING` transitions for `start`/`stop` and validates approved control actions (`configure`, `disable`, `enable`, `reset`, `set`) consistently across `motor-01` and `pump-02`.

### 🖥️ Supervisory SCADA Console (`frontend/src/`)
* **Command Dispatcher & Decision Banner:** Preset chips, raw JSON parameter editor, and server-authoritative `ALLOW` / `DENY` / `REVIEW` verdicts with sub-50ms latency readouts.
* **HITL Operator Queue:** Independent per-command justification notes, one-click **Approve & Permit** / **Reject**, **Dry-Run Simulate**, and **Execute on Gateway** controls.
* **Live Device Twin & Fault Injection:** Multi-device selector (`motor-01`, `pump-02`), animated motor rotor, bearing temperature gauge, E-Stop status, and one-click fault presets (`Overheat`, `Trip E-Stop`, `Disconnect`, `Nominal`, etc.).
* **API Inspector, Audit Vault & Operator Admin:** Live HTTP contract/latency inspector, searchable Audit Vault with **Export CSV / JSON**, and an admin panel to provision operators, toggle account status, and **bind / unbind** devices.

### 📜 Tamper-Evident Audit & Observability
* **Immutable SQLite Audit Vault:** `audit_events` and `telemetry_audit_events` are guarded by SQLite `BEFORE UPDATE` and `BEFORE DELETE` triggers (`RAISE(ABORT, ...)`), capturing `COMMAND_RECEIVED`, `COMMAND_DECISION`, `APPROVAL_GRANTED`, `APPROVAL_REJECTED`, `SIMULATION_COMPLETED`, `EXECUTION_SUCCEEDED`, and `EXECUTION_FAILED`.
* **Structured JSON Logging:** `JsonLogFormatter` + HTTP middleware emit single-line JSON logs with `X-Request-ID`, method, path, status code, and `duration_ms`.

---

## Tech Stack

| Layer | Technologies |
| :--- | :--- |
| **Backend API** | Python 3.10+, FastAPI, Uvicorn, Pydantic v2, `pydantic-settings`, `httpx` |
| **Auth & Security** | `PyJWT[crypto]` (HS256), `pwdlib[argon2]` (Argon2id), OAuth2 Password Bearer + Scopes |
| **Persistence & Audit** | SQLite (`sqlite3`) with `PRAGMA foreign_keys = ON`, versioned migrations, immutability triggers |
| **Frontend HMI** | React 18, Vite 8, Tailwind CSS, `lucide-react` |
| **IoT / Digital Twin** | In-process `SimulatedNodeMcuGateway`, FastAPI HTTP + HMAC Twin (`nodemcu_simulator.py`), ESP8266 `.ino` sketch |

---

## Quick Start (Local Development)

### Option 1: One-Command PowerShell Launcher (Windows)
```powershell
.\start_aegis.ps1
```
This seeds demo operators and devices (`motor-01`, `pump-02`), starts the FastAPI backend on `http://localhost:8000`, and starts the Vite React console on `http://localhost:3000`.

To test over real local HTTP + HMAC-SHA256 with the standalone Virtual NodeMCU server on port `8090`:
```powershell
.\start_aegis.ps1 -GatewayMode nodemcu_http -StartHttpSimulator
```

### Option 2: Manual Setup (Backend + Frontend)

**1. Backend (`backend/`):**
```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt

$env:AEGIS_SAFETY_MINIMUM_OPERATING_TEMPERATURE_C="0"
$env:AEGIS_SAFETY_MAXIMUM_OPERATING_TEMPERATURE_C="85"
$env:AEGIS_SAFETY_MAXIMUM_STATE_AGE_SECONDS="120"
$env:AEGIS_AUTH_ENABLED="true"
$env:AEGIS_AUTH_JWT_SIGNING_SECRET="local-dev-aegis-jwt-secret-key-at-least-32-chars"
$env:AEGIS_AUTH_JWT_ISSUER="project-aegis"
$env:AEGIS_AUTH_JWT_AUDIENCE="project-aegis-console"
$env:AEGIS_AUTH_ACCESS_TOKEN_EXPIRY_MINUTES="60"
$env:AEGIS_GATEWAY_MODE="simulated"

python -m app.cli.seed_demo
python -m uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
```

**2. Frontend (`frontend/`):**
```powershell
cd frontend
npm install
npm run dev
```
> **Windows Tip:** If PowerShell blocks `npm.ps1` due to execution policy, run `npm.cmd install` and `npm.cmd run dev`.

---

## Seeded Demo Accounts

Run `python -m app.cli.seed_demo` (or click quick-fill inside the UI **Portal Access** modal):

| Username | Password | Roles | Capabilities |
| :--- | :--- | :--- | :--- |
| `operator` | `AegisOperator!2026` | `requester`, `approver`, `simulator`, `auditor` | Full end-to-end command, approval, simulation, execution & audit demo |
| `admin` | `AegisAdmin!2026` | `operator_admin` + all 4 business roles | Full demo + **Operators** management tab |
| `requester` | `AegisRequest!2026` | `requester` | Submit commands only (`commands:submit`) |
| `approver` | `AegisApprove!2026` | `approver` | Approve/reject `REVIEW` commands (`commands:approve`) |
| `simulator` | `AegisSim!2026` | `simulator` | Telemetry, fault presets, simulate & execute (`motor-01`, `pump-02`) |
| `auditor` | `AegisAudit!2026` | `auditor` | Read-only access to the immutable Audit Vault (`audit:read`) |

---

## API Endpoints Overview

Interactive Swagger UI is available at `http://localhost:8000/docs` (full reference in [`docs/API.md`](docs/API.md)).

| Group | Endpoints | Required Scope / Notes |
| :--- | :--- | :--- |
| **Health** | `GET /health`, `GET /api/v1/health` | Unauthenticated liveness, DB, auth, safety & gateway status |
| **Auth** | `POST /api/v1/auth/token`, `GET /api/v1/auth/me` | OAuth2 Password Flow → HS256 JWT |
| **Commands** | `POST /api/v1/commands`, `GET /api/v1/commands`, `GET /api/v1/commands/{id}` | `commands:submit` / read roles (`limit` & `offset` pagination) |
| **Approvals** | `POST /api/v1/approvals/{id}`, `GET /api/v1/approvals/{id}` | `commands:approve` (enforces `REVIEW` status & `expires_at`) |
| **Simulation & Execution** | `POST /api/v1/commands/{id}/simulate`, `POST /api/v1/commands/{id}/execute` | `simulation:run` + exact operator device assignment |
| **Devices & Faults** | `GET /api/v1/devices`, `GET/POST /api/v1/devices/{id}/state`, `POST /api/v1/devices/{id}/simulate-fault` | `device_state:read` / `telemetry:write` + device assignment |
| **Audit Trail** | `GET /api/v1/audit`, `GET /api/v1/audit/{command_id}` | `audit:read` (`limit` & `offset` pagination) |
| **Operators** | `GET/POST /api/v1/operators`, `PATCH /operators/{id}/status`, `POST/DELETE /operators/{id}/devices...` | `operators:manage` |

---

## Verification & Testing

### Backend Automated Suite (`160` Tests)
```powershell
cd backend
python -m unittest discover -s tests -v
```
Covers JWT auth, RBAC isolation, device bindings, command schema & parameter allowlists, policy decisions, review expiry, safety envelope, actuator FSM (`motor-01` & `pump-02`), fail-closed guards, SQLite migrations & tamper-proof audit triggers, gateway sync, end-to-end simulated & HTTP twin workflows, and latency budgets.

### Frontend Production Build
```powershell
cd frontend
npm run build
```

---

## Repository Structure

```text
Project_Aegis-main/
├── start_aegis.ps1                       # One-command dev launcher (backend + frontend + optional HTTP twin)
├── backend/
│   ├── app/
│   │   ├── api/v1/endpoints/             # Auth, commands, approvals, audit, devices, operators, simulations, health
│   │   ├── cli/                          # seed_demo, create_operator, assign_operator_device, nodemcu_simulator
│   │   ├── core/                         # Safety, JWT auth, gateway, command expiry, CORS & JSON logging
│   │   ├── db/                           # SQLite schema, triggers & versioned migrations (v1–v3)
│   │   ├── integrations/                 # SimulatedNodeMcuGateway (SQLite-synced) & HttpNodeMcuGateway
│   │   ├── models/                       # Domain dataclasses
│   │   ├── policies/                     # Deterministic command rules & motor/pump FSM
│   │   ├── repositories/                 # SQLite persistence & append-only audit repositories
│   │   ├── schemas/                      # Strict Pydantic v2 request/response schemas
│   │   └── services/                     # Auth, command, approval, safety, simulation & execution services
│   ├── tests/                            # 160 unit & ASGI API tests (unittest)
│   ├── .env.example                      # Environment variable template
│   ├── pyproject.toml
│   ├── requirements.txt
│   └── README.md
├── frontend/
│   ├── src/
│   │   ├── api/client.js                 # JWT-authenticated API client + live request logger
│   │   ├── components/                   # LoginModal, DeviceTwinCard, OperatorAdminPanel
│   │   ├── App.jsx                       # SCADA console, HITL queue, Audit Vault (+ CSV/JSON export), API Inspector
│   │   └── main.jsx
│   ├── package.json
│   └── README.md
├── firmware/
│   └── nodemcu_aegis/nodemcu_aegis.ino   # ESP8266 Arduino sketch for physical relay, temp & E-stop
└── docs/
    ├── ARCHITECTURE.md                   # System design, FSM, DB schema, and RBAC matrix
    ├── API.md                            # REST API reference
    ├── IOT_INTEGRATION.md                # NodeMCU wiring, flashing & simulation modes
    ├── TESTING_GUIDE.md                  # Per-module verification checklists
    └── IMPROVEMENTS_AND_ROADMAP.md       # Completed deliverables & deferred hardware roadmap
```

---

## Team Module Ownership

| Member | Focus Area | Key Modules |
| :--- | :--- | :--- |
| **Member 1** | API Middleware, FastAPI Backend & Integration | `app/main.py`, `app/api/v1/`, `app/core/`, `app/services/execution_service.py` |
| **Member 2** | SCADA Dashboard UI & IoT Gateway | `frontend/src/`, `app/integrations/`, `app/cli/nodemcu_simulator.py`, `firmware/` |
| **Member 3** | Auth, RBAC, Validation & Security Policies | `app/api/deps.py`, `app/services/auth_service.py`, `app/schemas/`, `app/repositories/operator*` |
| **Member 4** | Policy Engine, Safety Layer & Actuator FSM | `app/policies/`, `app/services/safety_service.py`, `app/services/execution_guard_service.py` |
| **Member 5** | SQLite Audit Vault, Testing & Documentation | `app/db/`, `app/services/audit_service.py`, `backend/tests/`, `docs/` |

---

## Documentation Index

* [**System Architecture**](docs/ARCHITECTURE.md) — Pipeline diagram, deterministic rules, FSM matrix, schema & RBAC
* [**REST API Reference**](docs/API.md) — Endpoint contracts, payloads, and scopes
* [**IoT & NodeMCU Guide**](docs/IOT_INTEGRATION.md) — Simulation modes, wiring table, and ESP8266 flashing steps
* [**Team Testing Guide**](docs/TESTING_GUIDE.md) — Step-by-step verification checklists for every module
* [**Status & Roadmap**](docs/IMPROVEMENTS_AND_ROADMAP.md) — Completed software features and deferred physical hardware tasks
