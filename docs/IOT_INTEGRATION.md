# Project Aegis — IoT & Physical NodeMCU Guide (plus Simulation Modes)

Project Aegis supports **two ways to run the actuator layer** without changing any application code:
1. **Simulation Mode (Zero Hardware Needed)** — built-in in-process Digital Twin OR standalone HTTP Virtual NodeMCU server.
2. **Physical Hardware Mode** — NodeMCU ESP8266 wired to a relay module, temperature sensor, and hardware Emergency-Stop button.

---

## Option A: Simulation Ways (No Physical Hardware Needed)

### Method 1: In-Process Simulated Twin (Default)
Set `AEGIS_GATEWAY_MODE=simulated` (default).
- `SimulatedNodeMcuGateway` ([`backend/app/integrations/device_gateway.py`](../backend/app/integrations/device_gateway.py)) runs inside the FastAPI process.
- Executing `start` energizes the virtual motor (`motor_running=True`, `+4.5°C` thermal rise); `stop` turns it off; `reset` clears faults.
- Use the **Virtual Twin Fault & Sensor Presets** in the UI (or `POST /api/v1/devices/{device_id}/simulate-fault`) to inject `overheat`, `trip_estop`, `disconnect`, `cool_down`, or `nominal` and watch the Safety Guard & Motor FSM block/allow commands in real time.

### Method 2: Standalone HTTP NodeMCU Virtual Twin (Tests Real Network + HMAC)
To test the exact HTTP + HMAC-SHA256 transport used for physical hardware on your own PC:

1. Start the Virtual NodeMCU HTTP Server on port `8090`:
   ```powershell
   cd backend
   .\.venv\Scripts\python.exe -m app.cli.nodemcu_simulator --port 8090
   ```
   *(Optionally pass `--secret your-shared-secret` to test HMAC verification.)*
2. Start the main backend pointing to it:
   ```powershell
   $env:AEGIS_GATEWAY_MODE="nodemcu_http"
   $env:AEGIS_GATEWAY_NODEMCU_BASE_URL="http://127.0.0.1:8090"
   .\.venv\Scripts\python.exe -m uvicorn app.main:app --port 8000
   ```

---

## Option B: Physical NodeMCU ESP8266 Module Guide

### 1. Required Hardware Components
- **Microcontroller**: NodeMCU v1.0 (ESP8266 / ESP-12E)
- **Actuator Switch**: 1-Channel 5V/3.3V Optocoupler Relay Module (driving a DC motor, fan, or indicator LED load)
- **Temperature Sensor**: TMP36 / LM35 analog sensor (connected to `A0`) or DS18B20 (with minor sketch adjustment)
- **Safety Interlock**: Normally-Closed (NC) Emergency-Stop push button
- **Power & Wiring**: USB power for NodeMCU, separate motor supply + flyback diode across DC motor terminals, breadboard & jumper wires

### 2. Safety-First Hardware Wiring

| NodeMCU Pin | Connection | Safety Purpose |
| :--- | :--- | :--- |
| `D1` (`GPIO5`) | Relay `IN` | Energizes relay (`HIGH` = Motor ON, `LOW` = Motor OFF) |
| `D2` (`GPIO4`) | E-Stop NC switch to `GND` | Software interrupt/interlock (`HIGH` = E-Stop tripped) |
| `A0` | Temperature sensor `Vout` | Reads bearing/motor temperature (`0–3.3V` ADC) |
| `3V3` / `GND` | Sensor & relay logic power | Common reference ground |
| **Series Coil Cut** | Wire E-Stop NC contact **in series** with relay output load | Guarantees motor cuts power even if NodeMCU hangs |

### 3. Flashing the Firmware
1. Open [`firmware/nodemcu_aegis/nodemcu_aegis.ino`](../firmware/nodemcu_aegis/nodemcu_aegis.ino) in **Arduino IDE** (with ESP8266 Board Manager installed and **ArduinoJson** library added).
2. Update `WIFI_SSID` and `WIFI_PASSWORD` to match your local network (same LAN as the FastAPI server).
3. Flash to NodeMCU (`115200` baud) and open Serial Monitor to note the printed IP address (e.g., `http://192.168.1.50`).

### 4. Connecting Backend to Physical NodeMCU
Set environment variables and start the backend:
```powershell
$env:AEGIS_GATEWAY_MODE="nodemcu_http"
$env:AEGIS_GATEWAY_NODEMCU_BASE_URL="http://192.168.1.50"
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 0.0.0.0 --port 8000
```
Now every `POST /api/v1/commands/{command_id}/execute` call (after policy + approval + safety + FSM verification) physically actuates `D1` on the NodeMCU and persists the real sensor telemetry back to SQLite!
