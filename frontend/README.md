# Project Aegis - Frontend UI Dashboard
**Team Role:** Member 2 – Frontend UI Dashboard, Command Input, ALLOW/DENY/REVIEW Display, Operator Approval/Rejection Interface & IoT Monitoring

---

## 🚀 Quick Start (Instant Run)

### Option 1: Zero-Setup Instant Run (No Node or npm required)
Simply serve the `frontend` folder using Python or open `index.html` directly in your browser:
```powershell
cd "D:\Projects\Project_Aegis\frontend"
python -m http.server 3000
```
Open your browser at: **`http://localhost:3000`**

### Option 2: Running with Vite Dev Server (Optional)
If you have Node.js installed:
```powershell
cd "D:\Projects\Project_Aegis\frontend"
npm install
npm run dev
```

---

## 🔗 Connected Backend Endpoints (Member 1 Integration)

The dashboard connects directly to the FastAPI backend running at `http://localhost:8000`:

| Endpoint | Method | Purpose in UI |
| :--- | :--- | :--- |
| `/health` | `GET` | Live backend connectivity indicator in the top header. |
| `/api/v1/commands` | `POST` | Ingests AI agent commands (`inspect`, `start`, `stop`, `set`, etc.). |
| `/api/v1/approvals/{command_id}` | `POST` | Operator Human-in-the-Loop decision (`APPROVE` or `REJECT`). |
| `/api/v1/approvals/{command_id}` | `GET` | Retrieves decision record for a command. |
| `/api/v1/commands/{command_id}/simulate` | `POST` | Triggers execution eligibility & safety guard simulation. |
| `/api/v1/devices/{device_id}/state` | `GET` | Live telemetry polling for `motor-01` (running state, temperature). |
| `/api/v1/devices/{device_id}/state` | `POST` | Simulates/reports telemetry state changes to the backend. |
| `/api/v1/audit/{command_id}` | `GET` | Fetches append-only SQLite audit events for the command. |

---

## 👥 Hackathon Team Collaboration Matrix

- **To Member 1 (FastAPI & Endpoints)**:
  - CORS middleware is enabled in `backend/app/main.py`.
  - Frontend auto-polls `GET /health` and `GET /api/v1/devices/motor-01/state`.
- **To Member 3 (Cybersecurity & Validation)**:
  - Strict JSON schema is enforced on `CommandRequest` (`agent_id`, `action`, `target`, `parameters`, `requested_by`).
  - Unsupported actions trigger deterministic `DENY` (`UNKNOWN_OR_UNSUPPORTED_ACTION`).
- **To Member 4 (Policy Engine & IoT)**:
  - Read-only action `inspect` triggers `ALLOW`.
  - State-changing actions (`start`, `stop`, `set`) trigger `REVIEW` and route to Operator Console.
  - Simulation guard (`POST /simulate`) tests device temperature safety envelope and motor FSM transitions.
- **To Member 5 (Database, Audit & Testing)**:
  - Audit trail viewer streams records from the SQLite append-only audit table.
