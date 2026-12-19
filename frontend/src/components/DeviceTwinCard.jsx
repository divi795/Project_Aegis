import React from 'react';
import { Activity, AlertTriangle, Cpu, Power, Thermometer, WifiOff } from 'lucide-react';

const FAULT_PRESETS = [
  { id: 'nominal', label: 'Nominal Safe', bg: 'var(--accent-emerald)' },
  { id: 'overheat', label: 'Overheat (98.5°C)', bg: 'var(--accent-rose)', color: '#ffffff' },
  { id: 'cool_down', label: 'Cool Down (38°C)', bg: 'var(--accent-cyan)' },
  { id: 'trip_estop', label: 'Trip E-Stop', bg: 'var(--accent-rose)', color: '#ffffff' },
  { id: 'clear_estop', label: 'Clear E-Stop', bg: 'var(--accent-emerald)' },
  { id: 'disconnect', label: 'Disconnect', bg: 'var(--accent-amber)' },
  { id: 'reconnect', label: 'Reconnect', bg: 'var(--accent-emerald)' },
];

export default function DeviceTwinCard({
  devices,
  selectedDeviceId,
  onSelectDevice,
  telemetry,
  telemetryAgeSeconds,
  gatewayMode,
  onPostTelemetry,
  onSimulateFault,
  canWriteTelemetry,
}) {
  const tempPercent = Math.min(
    100,
    Math.max(0, ((telemetry.temperature + 40) / 190) * 100)
  );

  return (
    <section className="cw-card">
      <div className="table-card-header">
        <div className="flex items-center gap-2.5">
          <Cpu className="w-4 h-4" />
          <h3 style={{ fontSize: '0.95rem', fontWeight: 800 }}>
            DEVICE TWIN &amp; TELEMETRY
          </h3>
          <select
            value={selectedDeviceId}
            onChange={(e) => onSelectDevice(e.target.value)}
            className="form-control mono"
            style={{
              width: 'auto',
              minHeight: 32,
              padding: '3px 28px 3px 10px',
              fontSize: '0.78rem',
            }}
          >
            {(devices.length > 0 ? devices : [{ device_id: 'motor-01' }]).map((d) => (
              <option key={d.device_id} value={d.device_id}>
                {d.device_id}
              </option>
            ))}
          </select>
        </div>

        <div className="flex items-center gap-2 flex-wrap">
          <span className="badge badge-cyan">
            {gatewayMode === 'nodemcu_http' ? 'NODEMCU HTTP' : 'SIMULATED TWIN'}
          </span>
          <span className="mono muted" style={{ fontSize: '0.75rem', fontWeight: 800 }}>
            AGE: {telemetryAgeSeconds}s
          </span>
          <span className={`badge ${telemetry.connected ? 'badge-emerald' : 'badge-rose'}`}>
            {telemetry.connected ? 'ONLINE' : 'DISCONNECTED'}
          </span>
        </div>
      </div>

      <div style={{ padding: '20px' }} className="space-y-4">
        <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
          {/* Motor Rotor Box */}
          <div
            className="operator-meta-box items-center justify-center text-center"
            style={{ padding: '16px' }}
          >
            <span className="mono muted" style={{ fontSize: '0.72rem', fontWeight: 800 }}>
              ACTUATOR STATE
            </span>
            <div
              className="w-16 h-16 rounded-full flex items-center justify-center my-1"
              style={{
                background: 'var(--bg-surface)',
                border: '2px solid var(--border-main)',
                boxShadow: '2px 2px 0 var(--shadow-neo)',
              }}
            >
              <svg
                className="w-9 h-9"
                style={{
                  color: telemetry.motor_running ? 'var(--accent-emerald)' : 'var(--text-muted)',
                  animation: telemetry.motor_running ? 'slow-rotor 0.9s linear infinite' : 'none',
                }}
                viewBox="0 0 24 24"
                fill="none"
                stroke="currentColor"
                strokeWidth="2.2"
              >
                <circle cx="12" cy="12" r="3" fill="currentColor" />
                <path d="M12 2v7M12 15v7M2 12h7M15 12h7M4.93 4.93l4.95 4.95M14.12 14.12l4.95 4.95M4.93 19.07l4.95-4.95M14.12 9.88l4.95-4.95" />
              </svg>
            </div>
            <span className={`badge ${telemetry.motor_running ? 'badge-emerald' : 'badge-gray'}`}>
              {telemetry.motor_running ? 'ENERGIZED (RUNNING)' : 'DE-ENERGIZED (STOPPED)'}
            </span>
          </div>

          {/* Temperature, E-Stop & Provenance */}
          <div className="operator-meta-box justify-between">
            <div>
              <div className="operator-meta-row" style={{ marginBottom: 6 }}>
                <span className="mono muted flex items-center gap-1" style={{ fontWeight: 800 }}>
                  <Thermometer className="w-3.5 h-3.5" /> BEARING TEMP
                </span>
                <span
                  className="mono"
                  style={{
                    fontWeight: 900,
                    fontSize: '0.9rem',
                    color: telemetry.temperature > 85 ? 'var(--accent-rose)' : '#15803d',
                  }}
                >
                  {telemetry.temperature}&deg;C
                </span>
              </div>
              <div className="strength-bar-track">
                <div
                  className="strength-bar-fill"
                  style={{
                    width: `${tempPercent}%`,
                    background:
                      telemetry.temperature > 85 ? 'var(--accent-rose)' : 'var(--accent-emerald)',
                  }}
                />
              </div>
              <div
                className="flex justify-between mono muted"
                style={{ fontSize: '0.68rem', fontWeight: 700, marginTop: 4 }}
              >
                <span>MIN: 0&deg;C</span>
                <span>SAFE MAX: 85&deg;C</span>
              </div>
            </div>

            <div
              className="operator-meta-row"
              style={{ borderTop: '1px solid var(--border-subtle)', paddingTop: 8 }}
            >
              <span className="mono muted flex items-center gap-1" style={{ fontWeight: 800 }}>
                <AlertTriangle className="w-3.5 h-3.5" /> E-STOP
              </span>
              <span className={`badge ${telemetry.emergency_stop ? 'badge-rose' : 'badge-emerald'}`}>
                {telemetry.emergency_stop ? 'TRIPPED' : 'ARMED'}
              </span>
            </div>

            <div
              className="operator-meta-row"
              style={{ borderTop: '1px solid var(--border-subtle)', paddingTop: 8 }}
            >
              <span className="mono muted" style={{ fontWeight: 800 }}>
                PROVENANCE
              </span>
              <span className="mono" style={{ fontWeight: 800, fontSize: '0.72rem' }}>
                {telemetry.provenance}
              </span>
            </div>
          </div>
        </div>

        {/* Fault Simulation Presets */}
        <div style={{ borderTop: '2px solid var(--border-main)', paddingTop: 14 }}>
          <div className="flex items-center justify-between mb-2">
            <span className="mono flex items-center gap-1.5" style={{ fontSize: '0.72rem', fontWeight: 800 }}>
              <Activity className="w-3.5 h-3.5" /> FAULT SIMULATION PRESETS
            </span>
            {!canWriteTelemetry && (
              <span className="badge badge-amber">REQUIRES SIMULATOR ROLE</span>
            )}
          </div>
          <div className="flex flex-wrap gap-2">
            {FAULT_PRESETS.map((preset) => (
              <button
                key={preset.id}
                disabled={!canWriteTelemetry}
                onClick={() => onSimulateFault(preset.id)}
                className="preset-chip"
                style={{
                  background: preset.bg,
                  color: preset.color || '#0f172a',
                  padding: '4px 10px',
                }}
              >
                {preset.label}
              </button>
            ))}
          </div>
        </div>

        {/* Manual State Toggles */}
        <div
          className="flex flex-wrap items-center justify-between gap-2"
          style={{ borderTop: '1px solid var(--border-subtle)', paddingTop: 12 }}
        >
          <div className="flex flex-wrap gap-2">
            <button
              disabled={!canWriteTelemetry}
              onClick={() => onPostTelemetry({ motor_running: !telemetry.motor_running })}
              className="btn btn-ghost btn-sm"
            >
              <Power className="w-3.5 h-3.5" />
              {telemetry.motor_running ? 'Set Motor Off' : 'Set Motor On'}
            </button>
            <button
              disabled={!canWriteTelemetry}
              onClick={() => onPostTelemetry({ emergency_stop: !telemetry.emergency_stop })}
              className="btn btn-ghost btn-sm"
            >
              <AlertTriangle className="w-3.5 h-3.5" />
              {telemetry.emergency_stop ? 'Reset E-Stop' : 'Trip E-Stop'}
            </button>
            <button
              disabled={!canWriteTelemetry}
              onClick={() => onPostTelemetry({ connected: !telemetry.connected })}
              className="btn btn-ghost btn-sm"
            >
              <WifiOff className="w-3.5 h-3.5" />
              {telemetry.connected ? 'Disconnect' : 'Reconnect'}
            </button>
          </div>
          <span className="mono muted" style={{ fontSize: '0.72rem', fontWeight: 700 }}>
            /api/v1/devices/{selectedDeviceId}/state
          </span>
        </div>
      </div>
    </section>
  );
}
