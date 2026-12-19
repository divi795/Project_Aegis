# Project Aegis

**Deterministic Cyber-Physical Action Gatekeeper & Human-in-the-Loop Supervisory Console**

Project Aegis is a security middleware and supervisory control system that sits between AI agents / users and physical IoT actuators (a NodeMCU ESP8266 relay/motor or the built-in simulated virtual twin). Every incoming command passes through strict schema validation, JWT + RBAC authentication, deterministic policy classification (`ALLOW` / `DENY` / `REVIEW`), human operator approval for state-changing actions, physical safety envelope verification, motor FSM checks, and an append-only SQLite audit trail before execution.

---

## Architecture Overview

```text
AI Agent / User
      │
      ▼
POST /api/v1/commands  (JWT Bearer Auth + Pydantic Strict Schema)
      │
      ▼
Policy Evaluation (app/policies/command_rules.py)
  ├── ALLOW  ──► Read-only actions (e.g., inspect)
  ├── DENY   ──► Unsupported / unknown actions (blocked at ingress)
  └── REVIEW ──► State-changing actions (start, stop, set, configure, enable, disable, reset)
                     │
                     ▼
        Operator Console (POST /api/v1/approvals/{command_id})
          ├── REJECT ──► Blocked & Audited
          └── APPROVE ──► Status = APPROVED
                              │
                              ▼
        Execution Guard (Safety Envelope + Motor FSM)
          ├── POST /api/v1/commands/{command_id}/simulate  (Dry-run verification)
          └── POST /api/v1/commands/{command_id}/execute   (Actuates Gateway)
                              │
                              ▼
        Device Gateway (app/integrations/device_gateway.py)
          ├── simulated     ──► In-process Virtual NodeMCU Twin (zero hardware needed)
          └── nodemcu_http  ──► Physical ESP8266 NodeMCU OR standalone HTTP Twin (port 8090)
                              │
                              ▼
        Append-Only SQLite Audit Vault (audit_events & telemetry_audit_events)
```

---

## One-Command Quick Start (Windows PowerShell)

```powershell
.\start_aegis.ps1
```

This automatically creates `backend/.venv` if needed, seeds demo operators & `motor-01` / `pump-02` devices (`python -m app.cli.seed_demo`), starts the FastAPI backend on `http://localhost:8000`, and starts the Vite React SCADA console on `http://localhost:3000`.

To test with the standalone HTTP Virtual NodeMCU server on port `8090`:

```powershell
.\start_aegis.ps1 -GatewayMode nodemcu_http -StartHttpSimulator
```

### Seeded Demo Accounts
| Username | Password | Roles |
| :--- | :--- | :--- |
| `operator` | `AegisOperator!2026` | `requester`, `approver`, `simulator`, `auditor` |
| `admin` | `AegisAdmin!2026` | `operator_admin` + all 4 business roles |
| `requester` | `AegisRequest!2026` | `requester` |
| `approver` | `AegisApprove!2026` | `approver` |
| `simulator` | `AegisSim!2026` | `simulator` |
| `auditor` | `AegisAudit!2026` | `auditor` |

---

## Repository Structure

```text
Project_Aegis-main/
├── start_aegis.ps1                     # One-command dev launcher (backend + frontend + optional HTTP twin)
├── backend/
│   ├── app/
│   │   ├── api/v1/endpoints/           # Auth, commands, approvals, audit, devices, operators, simulations, health
│   │   ├── cli/                        # create_operator, assign_operator_device, seed_demo, nodemcu_simulator
│   │   ├── core/                       # Safety, JWT auth, gateway, CORS settings & logging
│   │   ├── db/                         # SQLite schema, triggers & versioned migrations (v1-v3)
│   │   ├── integrations/               # DeviceGateway (SimulatedNodeMcuGateway + HttpNodeMcuGateway)
│   │   ├── models/                     # Dataclass domain records
│   │   ├── policies/                   # Deterministic command rules & motor state machine
│   │   ├── repositories/               # SQLite persistence & append-only audit repositories
│   │   ├── schemas/                    # Strict Pydantic v2 schemas
│   │   └── services/                   # Auth, command, approval, safety, simulation, execution services
│   ├── tests/                          # 147 unit & ASGI API tests (unittest)
│   ├── .env.example                    # Environment configuration template
│   ├── pyproject.toml
│   ├── requirements.txt
│   └── requirements-dev.txt
├── frontend/
│   ├── src/
│   │   ├── api/client.js               # JWT-authenticated API client + live request logger
│   │   ├── components/                 # LoginModal, DeviceTwinCard, OperatorAdminPanel
│   │   ├── App.jsx                     # SCADA supervisory console, HITL queue, Audit Vault, API Inspector
│   │   └── main.jsx
│   ├── index.html
│   ├── package.json
│   └── vite.config.js
├── firmware/
│   └── nodemcu_aegis/nodemcu_aegis.ino # ESP8266 Arduino firmware for physical relay, temp & E-stop
└── docs/
    ├── ARCHITECTURE.md                 # System design, FSM, DB schema, and RBAC matrix
    ├── API.md                          # REST API reference and error codes
    ├── IOT_INTEGRATION.md              # Physical NodeMCU wiring/flashing guide + simulation modes
    ├── TESTING_GUIDE.md                # Team testing & verification guide (per-member checklists)
    └── IMPROVEMENTS_AND_ROADMAP.md     # Engineering review & future enhancements
```
