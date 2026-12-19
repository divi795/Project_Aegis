# Project Aegis — Frontend UI Dashboard

Supervisory SCADA / HMI console built with **Vite + React 18 + Tailwind CSS + Lucide Icons**.

---

## Quick Start

```powershell
cd frontend
npm install
npm run dev
```

Open `http://localhost:3000` in your browser.  
`vite.config.js` automatically proxies `/api/*` and `/health` to the FastAPI backend at `http://localhost:8000`.

### Production Build

```powershell
npm run build
npm run preview
```

---

## Features

- **Real JWT Operator Authentication** (`src/components/LoginModal.jsx`): Authenticates against `POST /api/v1/auth/token` and `GET /api/v1/auth/me`, with quick-fill buttons for the demo accounts created by `python -m app.cli.seed_demo`.
- **Authoritative Gatekeeper Console** (`src/App.jsx`): Dispatches commands (`POST /api/v1/commands`), reads server-computed `ALLOW` / `DENY` / `REVIEW` verdicts, manages Human-in-the-Loop approvals, runs dry-run safety simulations (`POST /simulate`), and executes commands against the configured gateway (`POST /execute`).
- **SCADA Digital Twin & Fault Simulator** (`src/components/DeviceTwinCard.jsx`): Polls assigned devices (`GET /api/v1/devices`), renders live motor rotor/temperature/E-stop state, and includes one-click fault injection presets (`Overheat`, `Trip E-Stop`, `Disconnect`, `Nominal`, etc.) via `POST /api/v1/devices/{device_id}/simulate-fault`.
- **API Inspector & SQLite Audit Vault**: Inspects every live HTTP request/response/latency and queries persisted audit logs (`GET /api/v1/audit`).
- **Operator Admin Panel** (`src/components/OperatorAdminPanel.jsx`): Visible to `operator_admin` users to create operators, toggle active status, and bind devices.
