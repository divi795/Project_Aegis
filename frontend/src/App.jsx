import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import {
  CheckCircle2,
  ChevronDown,
  ChevronRight,
  Download,
  KeyRound,
  LogOut,
  Play,
  RefreshCw,
  Shield,
  Terminal,
  Zap,
} from 'lucide-react';
import { createApiClient } from './api/client.js';
import DeviceTwinCard from './components/DeviceTwinCard.jsx';
import LoginModal from './components/LoginModal.jsx';
import OperatorAdminPanel from './components/OperatorAdminPanel.jsx';

const PRESET_ACTIONS = [
  {
    id: 'inspect',
    label: 'inspect',
    category: 'Read-Only (Auto ALLOW)',
    action: 'inspect',
    target: 'motor-01',
    agent_id: 'agent-telemetry-supervisor',
    requested_by: 'operator',
    parameters: { telemetry_points: ['temperature', 'motor_running'], sample_rate_hz: 5 },
  },
  {
    id: 'start',
    label: 'start',
    category: 'State-Changing (Requires REVIEW)',
    action: 'start',
    target: 'motor-01',
    agent_id: 'agent-motion-planner-v2',
    requested_by: 'operator',
    parameters: { target_rpm: 1450, acceleration_slew: 120 },
  },
  {
    id: 'stop',
    label: 'stop',
    category: 'State-Changing (Requires REVIEW)',
    action: 'stop',
    target: 'motor-01',
    agent_id: 'agent-motion-planner-v2',
    requested_by: 'operator',
    parameters: { ramp_down_mode: 'CONTROLLED', brake_assist: true },
  },
  {
    id: 'set',
    label: 'set',
    category: 'Parameter Update (REVIEW)',
    action: 'set',
    target: 'motor-01',
    agent_id: 'agent-thermal-regulator',
    requested_by: 'operator',
    parameters: { max_speed_limit_rpm: 2800, thermal_cutoff_c: 85.0 },
  },
  {
    id: 'reset',
    label: 'reset',
    category: 'Interlock Reset (REVIEW)',
    action: 'reset',
    target: 'motor-01',
    agent_id: 'agent-recovery-controller',
    requested_by: 'operator',
    parameters: { clear_faults: true },
  },
  {
    id: 'unsupported',
    label: 'override_power_grid',
    category: 'Unsupported (DENY)',
    action: 'override_power_grid',
    target: 'motor-01',
    agent_id: 'unverified-external-agent',
    requested_by: 'external-bot',
    parameters: { disable_safeties: true, bypass_limits: true },
  },
];

function badgeClassForStatus(status) {
  if (status === 'ALLOW' || status === 'APPROVED' || status === 'APPROVE') {
    return 'badge-emerald';
  }
  if (status === 'REVIEW') {
    return 'badge-amber';
  }
  return 'badge-rose';
}

export default function App() {
  const [theme, setTheme] = useState(() => {
    try {
      return localStorage.getItem('aegis_theme') || 'light';
    } catch {
      return 'light';
    }
  });

  const [backendUrl] = useState(() => import.meta.env.VITE_BACKEND_URL || '');
  const [backendStatus, setBackendStatus] = useState('checking');
  const [healthInfo, setHealthInfo] = useState({
    project: 'Project Aegis',
    version: '1.0.0',
    gateway_mode: 'simulated',
    gateway_status: 'online',
  });

  // Auth Session
  const [token, setToken] = useState(() => sessionStorage.getItem('aegis_jwt') || '');
  const [currentOperator, setCurrentOperator] = useState(null);
  const [loginOpen, setLoginOpen] = useState(false);
  const [loginError, setLoginError] = useState(null);
  const [isLoggingIn, setIsLoggingIn] = useState(false);

  // Navigation Tabs
  const [activeTab, setActiveTab] = useState('console');

  // Command Dispatcher & Server-Backed Lists
  const [selectedPresetId, setSelectedPresetId] = useState('inspect');
  const [commandForm, setCommandForm] = useState({ ...PRESET_ACTIONS[0] });
  const [paramsText, setParamsText] = useState(JSON.stringify(PRESET_ACTIONS[0].parameters, null, 2));
  const [paramsExpanded, setParamsExpanded] = useState(true);
  const [isDispatching, setIsDispatching] = useState(false);
  const [commandError, setCommandError] = useState(null);
  const [activeCommand, setActiveCommand] = useState(null);
  const [serverCommands, setServerCommands] = useState([]);

  // Approvals
  const [approvalNotesByCommand, setApprovalNotesByCommand] = useState({});
  const [approvalError, setApprovalError] = useState(null);

  // Simulation & Execution
  const [simulationResult, setSimulationResult] = useState(null);
  const [simulationError, setSimulationError] = useState(null);
  const [isSimulating, setIsSimulating] = useState(false);
  const [executionResult, setExecutionResult] = useState(null);
  const [executionError, setExecutionError] = useState(null);
  const [isExecuting, setIsExecuting] = useState(false);

  // Device Telemetry
  const [devices, setDevices] = useState([]);
  const [selectedDeviceId, setSelectedDeviceId] = useState('motor-01');
  const [deviceTelemetry, setDeviceTelemetry] = useState({
    device_id: 'motor-01',
    connected: true,
    temperature: 42.5,
    motor_running: false,
    emergency_stop: false,
    timestamp: new Date().toISOString(),
    provenance: 'OPERATOR_REPORTED',
  });
  const [telemetryAgeSeconds, setTelemetryAgeSeconds] = useState(0);

  // Audit & Network Inspector
  const [auditTrail, setAuditTrail] = useState([]);
  const [auditSearchQuery, setAuditSearchQuery] = useState('');
  const [auditFilterVerdict, setAuditFilterVerdict] = useState('ALL');
  const [recentNetworkCalls, setRecentNetworkCalls] = useState([]);

  // Operator Admin
  const [operators, setOperators] = useState([]);
  const [adminError, setAdminError] = useState(null);

  const tokenRef = useRef(token);
  tokenRef.current = token;
  const backendUrlRef = useRef(backendUrl);
  backendUrlRef.current = backendUrl;

  const toggleTheme = () => {
    const next = theme === 'dark' ? 'light' : 'dark';
    setTheme(next);
    try {
      localStorage.setItem('aegis_theme', next);
    } catch {
      // ignore storage failure
    }
    if (next === 'dark') {
      document.documentElement.classList.add('dark-theme');
    } else {
      document.documentElement.classList.remove('dark-theme');
    }
  };

  const logApiCall = useCallback((entry) => {
    setRecentNetworkCalls((prev) => [entry, ...prev.slice(0, 29)]);
  }, []);

  const api = useMemo(
    () =>
      createApiClient({
        getBaseUrl: () => backendUrlRef.current,
        getToken: () => tokenRef.current,
        onLog: logApiCall,
      }),
    [logApiCall]
  );

  const roles = useMemo(() => new Set(currentOperator?.roles || []), [currentOperator]);
  const canSubmit = roles.has('requester');
  const canApprove = roles.has('approver');
  const canSimulate = roles.has('simulator');
  const canAudit = roles.has('auditor');
  const canAdmin = roles.has('operator_admin');

  const refreshCommands = useCallback(async () => {
    if (!tokenRef.current) return;
    try {
      const { data } = await api.listCommands();
      setServerCommands(data);
    } catch {
      // Ignore if role lacks read permission
    }
  }, [api]);

  const refreshAudit = useCallback(async () => {
    if (!tokenRef.current) return;
    try {
      const { data } = await api.listAudit(150);
      setAuditTrail(data);
    } catch {
      // Ignore if role lacks audit:read
    }
  }, [api]);

  const refreshDeviceState = useCallback(async () => {
    if (!tokenRef.current) return;
    try {
      const { data: list } = await api.listDevices();
      setDevices(list);
      const match = list.find((d) => d.device_id === selectedDeviceId) || list[0];
      if (match && match.state) {
        setDeviceTelemetry(match.state);
        const age = Math.max(
          0,
          Math.round((Date.now() - new Date(match.state.timestamp).getTime()) / 1000)
        );
        setTelemetryAgeSeconds(age);
      } else {
        const { data } = await api.getDeviceState(selectedDeviceId);
        setDeviceTelemetry(data);
        const age = Math.max(
          0,
          Math.round((Date.now() - new Date(data.timestamp).getTime()) / 1000)
        );
        setTelemetryAgeSeconds(age);
      }
    } catch {
      // Device might not have state yet or operator lacks simulator role
    }
  }, [api, selectedDeviceId]);

  const refreshOperators = useCallback(async () => {
    if (!tokenRef.current) return;
    try {
      const { data } = await api.listOperators();
      setOperators(data);
      setAdminError(null);
    } catch (err) {
      setAdminError(err.message);
    }
  }, [api]);

  const probeHealth = useCallback(async () => {
    try {
      const { data } = await api.health();
      setBackendStatus('connected');
      setHealthInfo(data);
    } catch {
      setBackendStatus('disconnected');
    }
  }, [api]);

  useEffect(() => {
    if (!token) {
      setCurrentOperator(null);
      return;
    }
    api
      .getMe()
      .then(({ data }) => {
        setCurrentOperator(data);
        setCommandForm((prev) => ({ ...prev, requested_by: data.username }));
      })
      .catch(() => {
        sessionStorage.removeItem('aegis_jwt');
        setToken('');
        setCurrentOperator(null);
      });
  }, [token, api]);

  useEffect(() => {
    probeHealth();
    const healthTimer = setInterval(probeHealth, 5000);
    return () => clearInterval(healthTimer);
  }, [probeHealth]);

  useEffect(() => {
    if (backendStatus !== 'connected' || !currentOperator) return;
    refreshCommands();
    refreshDeviceState();
    if (canAudit) refreshAudit();
    if (canAdmin) refreshOperators();

    const poll = setInterval(() => {
      refreshDeviceState();
      refreshCommands();
      if (canAudit) refreshAudit();
    }, 3000);
    return () => clearInterval(poll);
  }, [
    backendStatus,
    currentOperator,
    canAudit,
    canAdmin,
    refreshCommands,
    refreshDeviceState,
    refreshAudit,
    refreshOperators,
  ]);

  const handleLogin = async (username, password) => {
    setIsLoggingIn(true);
    setLoginError(null);
    try {
      const { data } = await api.login(username, password);
      sessionStorage.setItem('aegis_jwt', data.access_token);
      setToken(data.access_token);
      setLoginOpen(false);
    } catch (err) {
      setLoginError(err.message || 'Login failed.');
    } finally {
      setIsLoggingIn(false);
    }
  };

  const handleLogout = () => {
    sessionStorage.removeItem('aegis_jwt');
    setToken('');
    setCurrentOperator(null);
    setServerCommands([]);
    setAuditTrail([]);
  };

  const handleSelectPreset = (presetId) => {
    setSelectedPresetId(presetId);
    const preset = PRESET_ACTIONS.find((p) => p.id === presetId);
    if (preset) {
      setCommandForm({
        ...preset,
        target: selectedDeviceId || preset.target,
        requested_by: currentOperator?.username || preset.requested_by,
      });
      setParamsText(JSON.stringify(preset.parameters, null, 2));
      setCommandError(null);
    }
  };

  const handleDispatchCommand = async () => {
    if (!currentOperator) {
      setLoginOpen(true);
      return;
    }
    setIsDispatching(true);
    setCommandError(null);
    setSimulationResult(null);
    setSimulationError(null);
    setExecutionResult(null);
    setExecutionError(null);

    let parsedParams = {};
    try {
      parsedParams = JSON.parse(paramsText);
    } catch (e) {
      setCommandError(`Parameters must be valid JSON: ${e.message}`);
      setIsDispatching(false);
      return;
    }

    const requestEnvelope = {
      agent_id: commandForm.agent_id.trim(),
      action: commandForm.action.trim(),
      target: commandForm.target.trim(),
      parameters: parsedParams,
      requested_by: commandForm.requested_by.trim() || currentOperator.username,
    };

    try {
      const { data, latencyMs } = await api.submitCommand(requestEnvelope);
      setActiveCommand({
        command_id: data.command_id,
        timestamp: new Date().toLocaleTimeString(),
        envelope: requestEnvelope,
        verdict: data.decision,
        reason_code: data.reason_code,
        reason: data.reason,
        status: data.decision,
        latency_ms: latencyMs,
      });
      await refreshCommands();
      if (canAudit) await refreshAudit();
    } catch (err) {
      setCommandError(err.message);
    } finally {
      setIsDispatching(false);
    }
  };

  const pendingApprovals = useMemo(
    () => serverCommands.filter((c) => c.status === 'REVIEW'),
    [serverCommands]
  );
  const allowedOrApprovedCount = useMemo(
    () => serverCommands.filter((c) => c.status === 'ALLOW' || c.status === 'APPROVED').length,
    [serverCommands]
  );
  const deniedOrRejectedCount = useMemo(
    () => serverCommands.filter((c) => c.status === 'DENY' || c.status === 'REJECTED').length,
    [serverCommands]
  );

  const handleOperatorDecision = async (commandId, decision) => {
    setApprovalError(null);
    const note = (approvalNotesByCommand[commandId] || '').trim();
    const submission = {
      decision,
      operator_id: currentOperator?.username || 'operator',
      reason:
        note ||
        (decision === 'APPROVE'
          ? 'Physical perimeter cleared for operation.'
          : 'Operator rejected risk.'),
    };
    try {
      const { data } = await api.submitApproval(commandId, submission);
      setApprovalNotesByCommand((prev) => {
        const next = { ...prev };
        delete next[commandId];
        return next;
      });
      setActiveCommand((prev) =>
        prev && prev.command_id === commandId
          ? {
              ...prev,
              status: decision === 'APPROVE' ? 'APPROVED' : 'REJECTED',
              approval_data: data,
            }
          : prev
      );
      await refreshCommands();
      if (canAudit) await refreshAudit();
    } catch (err) {
      setApprovalError(`${err.code ? `${err.code}: ` : ''}${err.message}`);
    }
  };

  const handleRunSimulation = async (commandId) => {
    setIsSimulating(true);
    setSimulationError(null);
    setSimulationResult(null);
    try {
      const { data } = await api.simulateCommand(commandId);
      setSimulationResult(data);
      await refreshCommands();
      if (canAudit) await refreshAudit();
    } catch (err) {
      setSimulationError({
        statusCode: err.status || 409,
        code: err.code || 'BLOCKED',
        message: err.message,
      });
    } finally {
      setIsSimulating(false);
    }
  };

  const handleExecuteCommand = async (commandId) => {
    setIsExecuting(true);
    setExecutionError(null);
    setExecutionResult(null);
    try {
      const { data } = await api.executeCommand(commandId);
      setExecutionResult(data);
      if (data.device_state) {
        setDeviceTelemetry(data.device_state);
        setTelemetryAgeSeconds(0);
      }
      await refreshCommands();
      await refreshDeviceState();
      if (canAudit) await refreshAudit();
    } catch (err) {
      setExecutionError({
        statusCode: err.status || 409,
        code: err.code || 'EXECUTION_BLOCKED',
        message: err.message,
      });
    } finally {
      setIsExecuting(false);
    }
  };

  const handlePostTelemetry = async (updates = {}) => {
    const payload = {
      device_id: selectedDeviceId,
      connected: updates.connected !== undefined ? updates.connected : deviceTelemetry.connected,
      temperature:
        updates.temperature !== undefined ? updates.temperature : deviceTelemetry.temperature,
      motor_running:
        updates.motor_running !== undefined ? updates.motor_running : deviceTelemetry.motor_running,
      emergency_stop:
        updates.emergency_stop !== undefined
          ? updates.emergency_stop
          : deviceTelemetry.emergency_stop,
      timestamp: new Date().toISOString(),
    };
    try {
      const { data } = await api.postDeviceState(selectedDeviceId, payload);
      setDeviceTelemetry(data);
      setTelemetryAgeSeconds(0);
    } catch (err) {
      alert(`Telemetry Error: ${err.message}`);
    }
  };

  const handleSimulateFault = async (preset) => {
    try {
      const { data } = await api.simulateFault(selectedDeviceId, preset);
      setDeviceTelemetry(data);
      setTelemetryAgeSeconds(0);
    } catch (err) {
      alert(`Fault Simulation Error: ${err.message}`);
    }
  };

  const filteredAudit = useMemo(() => {
    return auditTrail.filter((evt) => {
      const matchVerdict =
        auditFilterVerdict === 'ALL' || evt.decision === auditFilterVerdict;
      const q = auditSearchQuery.toLowerCase();
      const matchQuery =
        !q ||
        (evt.command_id && evt.command_id.toLowerCase().includes(q)) ||
        (evt.event_type && evt.event_type.toLowerCase().includes(q)) ||
        (evt.reason_code && evt.reason_code.toLowerCase().includes(q));
      return matchVerdict && matchQuery;
    });
  }, [auditTrail, auditFilterVerdict, auditSearchQuery]);

  const handleExportAudit = (format) => {
    if (filteredAudit.length === 0) return;
    let content = '';
    let mimeType = 'application/json;charset=utf-8';
    let filename = 'aegis-audit-trail.json';

    if (format === 'csv') {
      const headers = [
        'event_id',
        'command_id',
        'event_type',
        'timestamp',
        'actor_id',
        'decision',
        'reason_code',
        'reason',
      ];
      const escapeCell = (val) => {
        const text = val === null || val === undefined ? '' : String(val);
        return `"${text.replace(/"/g, '""')}"`;
      };
      const rows = filteredAudit.map((evt) =>
        headers.map((key) => escapeCell(evt[key])).join(',')
      );
      content = [headers.join(','), ...rows].join('\n');
      mimeType = 'text/csv;charset=utf-8';
      filename = 'aegis-audit-trail.csv';
    } else {
      content = JSON.stringify(filteredAudit, null, 2);
    }

    const blob = new Blob([content], { type: mimeType });
    const url = URL.createObjectURL(blob);
    const link = document.createElement('a');
    link.href = url;
    link.download = filename;
    document.body.appendChild(link);
    link.click();
    document.body.removeChild(link);
    URL.revokeObjectURL(url);
  };

  const gatewayLabel =
    healthInfo.gateway_mode === 'nodemcu_http' ? 'NodeMCU HTTP' : 'Simulated';

  return (
    <div className="min-h-screen flex flex-col">
      <LoginModal
        open={loginOpen}
        onClose={() => setLoginOpen(false)}
        onLogin={handleLogin}
        error={loginError}
        isSubmitting={isLoggingIn}
      />

      {/* CYBERWATCH-STYLE HEADER */}
      <header className="app-header" role="banner">
        <div className="header-inner">
          <div className="brand-wrapper">
            <a
              href="#console"
              onClick={(e) => {
                e.preventDefault();
                setActiveTab('console');
              }}
              className="brand-logo"
            >
              <Shield className="w-5 h-5" strokeWidth={2.5} />
              <span>Project Aegis</span>
            </a>
            <button
              type="button"
              className="theme-toggle-btn"
              aria-label="Toggle light or dark theme"
              title="Toggle theme (Light / Dark)"
              onClick={toggleTheme}
            >
              <span>{theme === 'dark' ? '☀️' : '🌙'}</span>
            </button>
            <span className="status-pill">
              <span
                className={`status-pulse-dot ${backendStatus === 'connected' ? '' : 'offline'}`}
              />
              <span>
                {backendStatus === 'connected' ? 'ONLINE' : 'OFFLINE'} &bull; {gatewayLabel.toUpperCase()}
              </span>
            </span>
          </div>

          <nav className="nav-links" aria-label="Main navigation">
            <button
              type="button"
              onClick={() => setActiveTab('console')}
              className={`nav-link ${activeTab === 'console' ? 'active' : ''}`}
            >
              Console
            </button>
            <button
              type="button"
              onClick={() => setActiveTab('api_explorer')}
              className={`nav-link ${activeTab === 'api_explorer' ? 'active' : ''}`}
            >
              API Inspector ({recentNetworkCalls.length})
            </button>
            <button
              type="button"
              onClick={() => setActiveTab('audit_vault')}
              className={`nav-link ${activeTab === 'audit_vault' ? 'active' : ''}`}
            >
              Audit Vault ({auditTrail.length})
            </button>
            {canAdmin && (
              <button
                type="button"
                onClick={() => {
                  setActiveTab('admin');
                  refreshOperators();
                }}
                className={`nav-link ${activeTab === 'admin' ? 'active' : ''}`}
              >
                Operators
              </button>
            )}
          </nav>

          <div className="header-actions">
            {currentOperator ? (
              <>
                <button
                  type="button"
                  onClick={() => setLoginOpen(true)}
                  className="btn-workspace"
                  title={`Roles: ${currentOperator.roles.join(', ')} — Click to switch operator`}
                >
                  <span>⚡</span>
                  <span>{currentOperator.username}</span>
                </button>
                <button type="button" onClick={handleLogout} className="btn-signout">
                  Sign Out
                </button>
              </>
            ) : (
              <button type="button" onClick={() => setLoginOpen(true)} className="btn-signin">
                Portal Access
              </button>
            )}
          </div>
        </div>
      </header>

      {/* MAIN WORKSPACE */}
      <main className="cw-container">
        {!currentOperator && (
          <div className="alert alert-warning" style={{ marginBottom: 20 }}>
            <span>
              Authentication required: Sign in with an operator account (run{' '}
              <span className="mono">python -m app.cli.seed_demo</span> for demo users).
            </span>
            <button onClick={() => setLoginOpen(true)} className="btn btn-ghost btn-sm">
              <KeyRound className="w-3.5 h-3.5" /> Sign In
            </button>
          </div>
        )}

        {activeTab === 'console' && (
          <>
            {/* Page Heading */}
            <div
              className="flex flex-wrap items-start justify-between gap-4"
              style={{ marginBottom: 20 }}
            >
              <div>
                <h1 style={{ fontSize: '1.8rem', fontWeight: 900, marginBottom: 4 }}>
                  Operator Workspace
                </h1>
                <p style={{ fontSize: '0.9rem', fontWeight: 600 }}>
                  Evaluate agent commands, manage human-in-the-loop approvals, and monitor{' '}
                  <span className="mono">{selectedDeviceId}</span> telemetry.
                </p>
              </div>
              {currentOperator && (
                <div className="flex items-center gap-2 flex-wrap">
                  {currentOperator.roles.map((r) => (
                    <span key={r} className="badge badge-cyan">
                      {r}
                    </span>
                  ))}
                </div>
              )}
            </div>

            {/* 4-Box Stat Strip */}
            <div className="stat-strip-tactical">
              <div className="stat-strip-box">
                <div className="stat-box-label">TOTAL COMMANDS</div>
                <div className="stat-box-value">{serverCommands.length}</div>
              </div>
              <div
                className="stat-strip-box"
                style={{ borderLeft: '4px solid var(--accent-emerald)' }}
              >
                <div className="stat-box-label">ALLOW / APPROVED</div>
                <div className="stat-box-value" style={{ color: '#15803d' }}>
                  {allowedOrApprovedCount}
                </div>
              </div>
              <div
                className="stat-strip-box"
                style={{ borderLeft: '4px solid var(--accent-amber)' }}
              >
                <div className="stat-box-label">PENDING REVIEW</div>
                <div className="stat-box-value" style={{ color: '#ea580c' }}>
                  {pendingApprovals.length}
                </div>
              </div>
              <div
                className="stat-strip-box"
                style={{ borderLeft: '4px solid var(--accent-rose)' }}
              >
                <div className="stat-box-label">DENY / REJECTED</div>
                <div className="stat-box-value" style={{ color: 'var(--accent-rose)' }}>
                  {deniedOrRejectedCount}
                </div>
              </div>
            </div>

            {/* 2-Column Workspace */}
            <div className="grid grid-cols-1 lg:grid-cols-12 gap-6 items-start">
              {/* LEFT COLUMN: SEND COMMAND */}
              <section className="lg:col-span-5 cw-card">
                <div className="table-card-header">
                  <div className="flex items-center gap-2">
                    <Terminal className="w-4 h-4" />
                    <h2 style={{ fontSize: '0.95rem', fontWeight: 800 }}>SEND COMMAND</h2>
                  </div>
                  <span className="badge badge-yellow">INGRESS</span>
                </div>

                <div style={{ padding: '22px' }}>
                  {/* Preset Chips */}
                  <div className="form-group">
                    <label>Policy Presets</label>
                    <div className="flex flex-wrap gap-2">
                      {PRESET_ACTIONS.map((preset) => (
                        <button
                          key={preset.id}
                          type="button"
                          onClick={() => handleSelectPreset(preset.id)}
                          title={preset.category}
                          className={`preset-chip ${
                            selectedPresetId === preset.id ? 'active' : ''
                          }`}
                        >
                          {preset.label}
                        </button>
                      ))}
                    </div>
                    <div className="muted" style={{ fontSize: '0.78rem', fontWeight: 600, marginTop: 6 }}>
                      {PRESET_ACTIONS.find((p) => p.id === selectedPresetId)?.category}
                    </div>
                  </div>

                  <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                    <div className="form-group">
                      <label>
                        Agent ID (<span className="mono">agent_id</span>)
                      </label>
                      <input
                        type="text"
                        value={commandForm.agent_id}
                        onChange={(e) => setCommandForm({ ...commandForm, agent_id: e.target.value })}
                        className="form-control"
                      />
                    </div>
                    <div className="form-group">
                      <label>
                        Requested By (<span className="mono">requested_by</span>)
                      </label>
                      <input
                        type="text"
                        value={commandForm.requested_by}
                        onChange={(e) =>
                          setCommandForm({ ...commandForm, requested_by: e.target.value })
                        }
                        className="form-control"
                      />
                    </div>
                  </div>

                  <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                    <div className="form-group">
                      <label>
                        Action (<span className="mono">action</span>)
                      </label>
                      <input
                        type="text"
                        value={commandForm.action}
                        onChange={(e) => setCommandForm({ ...commandForm, action: e.target.value })}
                        className="form-control mono"
                      />
                    </div>
                    <div className="form-group">
                      <label>
                        Target (<span className="mono">target</span>)
                      </label>
                      <input
                        type="text"
                        value={commandForm.target}
                        onChange={(e) => setCommandForm({ ...commandForm, target: e.target.value })}
                        className="form-control mono"
                      />
                    </div>
                  </div>

                  {/* Collapsible Parameters Editor */}
                  <div className="form-group">
                    <button
                      type="button"
                      onClick={() => setParamsExpanded((v) => !v)}
                      className="flex items-center justify-between w-full mb-1.5"
                      style={{
                        background: 'transparent',
                        border: 'none',
                        padding: 0,
                        cursor: 'pointer',
                        color: 'var(--text-primary)',
                        fontWeight: 800,
                        fontSize: '0.85rem',
                      }}
                    >
                      <span>
                        Parameters (<span className="mono">parameters</span> JSON)
                      </span>
                      {paramsExpanded ? (
                        <ChevronDown className="w-4 h-4" />
                      ) : (
                        <ChevronRight className="w-4 h-4" />
                      )}
                    </button>
                    {paramsExpanded && (
                      <textarea
                        rows={4}
                        value={paramsText}
                        onChange={(e) => setParamsText(e.target.value)}
                        className="form-control mono"
                        style={{ fontSize: '0.82rem' }}
                      />
                    )}
                  </div>

                  {commandError && (
                    <div className="alert alert-danger" style={{ fontSize: '0.82rem' }}>
                      {commandError}
                    </div>
                  )}

                  <button
                    onClick={handleDispatchCommand}
                    disabled={isDispatching || (currentOperator && !canSubmit)}
                    className="btn-action-execute"
                  >
                    <Play className="w-4 h-4" />
                    <span>
                      {isDispatching
                        ? 'Submitting...'
                        : currentOperator && !canSubmit
                        ? 'Requires requester Role'
                        : 'Submit Command'}
                    </span>
                  </button>
                </div>
              </section>

              {/* RIGHT COLUMN: DECISION RESULT + PENDING APPROVALS + DEVICE TWIN */}
              <div className="lg:col-span-7 space-y-6">
                {/* DECISION RESULT */}
                <section className="cw-card">
                  <div className="table-card-header">
                    <div className="flex items-center gap-2">
                      <CheckCircle2 className="w-4 h-4" />
                      <h2 style={{ fontSize: '0.95rem', fontWeight: 800 }}>DECISION RESULT</h2>
                    </div>
                    <span className="mono muted" style={{ fontSize: '0.78rem', fontWeight: 800 }}>
                      LATENCY: {activeCommand ? `${activeCommand.latency_ms} ms` : '—'}
                    </span>
                  </div>

                  <div style={{ padding: '20px' }}>
                    {activeCommand ? (
                      <div className="space-y-4">
                        <div
                          className="flex flex-wrap items-center justify-between gap-3 p-4 rounded-md"
                          style={{
                            background: 'var(--bg-surface-elevated)',
                            border: '2px solid var(--border-main)',
                            boxShadow: '2px 2px 0 var(--shadow-neo)',
                          }}
                        >
                          <div>
                            <div className="mono muted" style={{ fontSize: '0.72rem', fontWeight: 800 }}>
                              POLICY VERDICT
                            </div>
                            <div style={{ fontSize: '1.65rem', fontWeight: 900, lineHeight: 1.15 }}>
                              {activeCommand.status}
                            </div>
                          </div>
                          <span className={`badge ${badgeClassForStatus(activeCommand.status)}`}>
                            {activeCommand.reason_code}
                          </span>
                        </div>

                        <div className="operator-meta-box">
                          <div className="operator-meta-row">
                            <span className="mono muted">COMMAND ID:</span>
                            <span className="mono" style={{ fontWeight: 800 }}>
                              {activeCommand.command_id}
                            </span>
                          </div>
                          <div className="operator-meta-row">
                            <span className="mono muted">ACTION &rarr; TARGET:</span>
                            <span className="mono" style={{ fontWeight: 800 }}>
                              {activeCommand.envelope.action} &rarr; {activeCommand.envelope.target}
                            </span>
                          </div>
                          <div className="operator-meta-row">
                            <span className="mono muted">AGENT:</span>
                            <span className="mono" style={{ fontWeight: 700 }}>
                              {activeCommand.envelope.agent_id}
                            </span>
                          </div>
                        </div>

                        <div
                          className="p-3 rounded-md"
                          style={{
                            background: 'var(--bg-surface-elevated)',
                            border: '1.5px solid var(--border-main)',
                            fontSize: '0.86rem',
                            fontWeight: 600,
                          }}
                        >
                          <div className="mono muted" style={{ fontSize: '0.7rem', fontWeight: 800, marginBottom: 4 }}>
                            REASONING
                          </div>
                          <div>{activeCommand.reason}</div>
                        </div>

                        {(activeCommand.status === 'ALLOW' || activeCommand.status === 'APPROVED') && (
                          <div
                            className="flex flex-wrap items-center justify-between gap-3 p-4 rounded-md"
                            style={{
                              background: 'var(--bg-surface-elevated)',
                              border: '2px solid var(--border-main)',
                            }}
                          >
                            <div>
                              <div style={{ fontWeight: 800, fontSize: '0.88rem' }}>
                                Safety Guard &amp; Execution
                              </div>
                              <div className="muted" style={{ fontSize: '0.78rem', fontWeight: 600 }}>
                                Dry-run verifies safety &amp; FSM; Execute runs on {gatewayLabel}.
                              </div>
                            </div>
                            <div className="flex flex-wrap gap-2">
                              <button
                                onClick={() => handleRunSimulation(activeCommand.command_id)}
                                disabled={isSimulating || !canSimulate}
                                className="btn btn-cyan btn-sm"
                              >
                                {isSimulating ? 'Simulating...' : 'Dry-Run Simulate'}
                              </button>
                              <button
                                onClick={() => handleExecuteCommand(activeCommand.command_id)}
                                disabled={isExecuting || !canSimulate}
                                className="btn btn-emerald btn-sm"
                              >
                                <Zap className="w-3.5 h-3.5" />
                                {isExecuting ? 'Executing...' : 'Execute on Gateway'}
                              </button>
                            </div>
                          </div>
                        )}

                        {simulationResult && (
                          <div className="terminal-window">
                            <div className="terminal-window-header">
                              <div className="terminal-dots">
                                <span className="dot dot-red" />
                                <span className="dot dot-yellow" />
                                <span className="dot dot-green" />
                              </div>
                              <span className="terminal-window-title">
                                simulation_result.json (physical_command_sent:{' '}
                                {simulationResult.result?.physical_command_sent})
                              </span>
                            </div>
                            <pre className="terminal-screen">
                              {JSON.stringify(simulationResult, null, 2)}
                            </pre>
                          </div>
                        )}

                        {simulationError && (
                          <div className="alert alert-danger" style={{ marginBottom: 0 }}>
                            <span>
                              Simulation Blocked ({simulationError.statusCode}):{' '}
                              <span className="mono">{simulationError.code}</span> &bull;{' '}
                              {simulationError.message}
                            </span>
                          </div>
                        )}

                        {executionResult && (
                          <div className="terminal-window">
                            <div className="terminal-window-header">
                              <div className="terminal-dots">
                                <span className="dot dot-red" />
                                <span className="dot dot-yellow" />
                                <span className="dot dot-green" />
                              </div>
                              <span className="terminal-window-title">
                                execution_result.json ({executionResult.gateway_mode})
                              </span>
                            </div>
                            <pre className="terminal-screen">
                              {JSON.stringify(executionResult, null, 2)}
                            </pre>
                          </div>
                        )}

                        {executionError && (
                          <div className="alert alert-danger" style={{ marginBottom: 0 }}>
                            <span>
                              Execution Blocked ({executionError.statusCode}):{' '}
                              <span className="mono">{executionError.code}</span> &bull;{' '}
                              {executionError.message}
                            </span>
                          </div>
                        )}
                      </div>
                    ) : (
                      <div
                        className="text-center muted"
                        style={{
                          padding: '36px 20px',
                          border: '2px dashed var(--border-subtle)',
                          borderRadius: 'var(--radius-md)',
                          fontWeight: 700,
                          fontSize: '0.88rem',
                        }}
                      >
                        Submit a command on the left to view the policy verdict and execution options.
                      </div>
                    )}
                  </div>
                </section>

                {/* PENDING APPROVALS */}
                <section className="cw-card">
                  <div className="table-card-header">
                    <div className="flex items-center gap-2">
                      <h2 style={{ fontSize: '0.95rem', fontWeight: 800 }}>PENDING APPROVALS</h2>
                      <span
                        className={`badge ${
                          pendingApprovals.length > 0 ? 'badge-amber' : 'badge-gray'
                        }`}
                      >
                        {pendingApprovals.length} IN REVIEW
                      </span>
                    </div>
                    <button onClick={refreshCommands} className="btn btn-ghost btn-sm" title="Refresh queue">
                      <RefreshCw className="w-3.5 h-3.5" /> Refresh
                    </button>
                  </div>

                  <div style={{ padding: '20px' }}>
                    {pendingApprovals.length === 0 ? (
                      <div
                        className="text-center muted"
                        style={{
                          padding: '28px 16px',
                          border: '2px dashed var(--border-subtle)',
                          borderRadius: 'var(--radius-md)',
                          fontWeight: 700,
                          fontSize: '0.85rem',
                        }}
                      >
                        No commands currently waiting for operator approval.
                      </div>
                    ) : (
                      <div className="space-y-3 max-h-[360px] overflow-y-auto pr-1">
                        {pendingApprovals.map((item) => (
                          <div
                            key={item.command_id}
                            className="p-4 rounded-md space-y-3"
                            style={{
                              background: 'var(--bg-surface-elevated)',
                              border: '2px solid var(--border-main)',
                              boxShadow: '2px 2px 0 var(--shadow-neo)',
                            }}
                          >
                            <div className="flex flex-wrap justify-between items-center gap-2">
                              <button
                                onClick={() =>
                                  setActiveCommand({
                                    command_id: item.command_id,
                                    timestamp: item.created_at
                                      ? new Date(item.created_at).toLocaleTimeString()
                                      : '—',
                                    envelope: {
                                      agent_id: item.agent_id || 'agent',
                                      action: item.action,
                                      target: item.target,
                                      parameters: item.parameters || {},
                                    },
                                    verdict: item.status,
                                    reason_code: item.reason_code || 'STATE_CHANGE_REQUIRES_REVIEW',
                                    reason: item.reason || 'Awaiting operator review.',
                                    status: item.status,
                                    latency_ms: '—',
                                  })
                                }
                                className="mono text-left hover:underline"
                                style={{
                                  background: 'transparent',
                                  border: 'none',
                                  padding: 0,
                                  fontWeight: 800,
                                  fontSize: '0.82rem',
                                  color: 'var(--text-primary)',
                                  cursor: 'pointer',
                                }}
                              >
                                {item.command_id}
                              </button>
                              <span className="badge badge-amber">
                                {item.action} &rarr; {item.target}
                              </span>
                            </div>

                            <div className="muted" style={{ fontSize: '0.78rem', fontWeight: 600 }}>
                              Agent: <span className="mono">{item.agent_id || 'unknown'}</span> &bull;
                              Params:{' '}
                              <span className="mono">{JSON.stringify(item.parameters || {})}</span>
                            </div>

                            <input
                              type="text"
                              placeholder="Operator justification notes..."
                              value={approvalNotesByCommand[item.command_id] || ''}
                              onChange={(e) =>
                                setApprovalNotesByCommand((prev) => ({
                                  ...prev,
                                  [item.command_id]: e.target.value,
                                }))
                              }
                              className="form-control"
                              style={{ minHeight: 36, padding: '6px 10px', fontSize: '0.84rem' }}
                            />

                            <div className="grid grid-cols-2 gap-2.5">
                              <button
                                disabled={!canApprove}
                                onClick={() => handleOperatorDecision(item.command_id, 'REJECT')}
                                className="btn btn-rose btn-sm"
                              >
                                Reject Command
                              </button>
                              <button
                                disabled={!canApprove}
                                onClick={() => handleOperatorDecision(item.command_id, 'APPROVE')}
                                className="btn btn-emerald btn-sm"
                              >
                                Approve &amp; Permit
                              </button>
                            </div>
                          </div>
                        ))}
                      </div>
                    )}

                    {approvalError && (
                      <div className="alert alert-danger mt-3" style={{ marginBottom: 0 }}>
                        {approvalError}
                      </div>
                    )}
                  </div>
                </section>

                {/* DEVICE TWIN & TELEMETRY */}
                <DeviceTwinCard
                  devices={devices}
                  selectedDeviceId={selectedDeviceId}
                  onSelectDevice={(id) => {
                    setSelectedDeviceId(id);
                    setCommandForm((prev) => ({ ...prev, target: id }));
                  }}
                  telemetry={deviceTelemetry}
                  telemetryAgeSeconds={telemetryAgeSeconds}
                  gatewayMode={healthInfo.gateway_mode || 'simulated'}
                  onPostTelemetry={handlePostTelemetry}
                  onSimulateFault={handleSimulateFault}
                  canWriteTelemetry={canSimulate}
                />
              </div>
            </div>

            {/* RECENT COMMANDS TABLE */}
            <section className="table-card" style={{ marginTop: 24 }}>
              <div className="table-card-header">
                <h2 style={{ fontSize: '0.95rem', fontWeight: 800 }}>
                  RECENT PERSISTED COMMANDS (SQLITE)
                </h2>
                <span className="mono muted" style={{ fontSize: '0.75rem', fontWeight: 800 }}>
                  GET /api/v1/commands
                </span>
              </div>
              <div className="overflow-x-auto">
                <table className="data-table">
                  <thead>
                    <tr>
                      <th>Command UUID</th>
                      <th>Action &rarr; Target</th>
                      <th>Status</th>
                      <th>Simulation</th>
                      <th>Execution</th>
                      <th style={{ textAlign: 'right' }}>Action</th>
                    </tr>
                  </thead>
                  <tbody>
                    {serverCommands.length === 0 ? (
                      <tr>
                        <td colSpan="6" className="empty-state muted">
                          No persisted commands recorded yet.
                        </td>
                      </tr>
                    ) : (
                      serverCommands.slice(0, 15).map((cmd) => (
                        <tr key={cmd.command_id}>
                          <td className="mono" style={{ fontWeight: 700, color: 'var(--text-primary)' }}>
                            {cmd.command_id}
                          </td>
                          <td className="mono" style={{ fontWeight: 700 }}>
                            {cmd.action} &rarr; {cmd.target}
                          </td>
                          <td>
                            <span className={`badge ${badgeClassForStatus(cmd.status)}`}>
                              {cmd.status}
                            </span>
                          </td>
                          <td className="mono" style={{ fontSize: '0.78rem' }}>
                            {cmd.simulation_status || '—'}
                          </td>
                          <td className="mono" style={{ fontSize: '0.78rem' }}>
                            {cmd.execution_status
                              ? `${cmd.execution_status} (${cmd.execution_gateway_mode})`
                              : '—'}
                          </td>
                          <td style={{ textAlign: 'right' }}>
                            <button
                              onClick={() => {
                                setActiveCommand({
                                  command_id: cmd.command_id,
                                  timestamp: cmd.created_at
                                    ? new Date(cmd.created_at).toLocaleTimeString()
                                    : '—',
                                  envelope: {
                                    agent_id: cmd.agent_id || 'agent',
                                    action: cmd.action,
                                    target: cmd.target,
                                    parameters: cmd.parameters || {},
                                  },
                                  verdict: cmd.status,
                                  reason_code: cmd.reason_code || cmd.status,
                                  reason: cmd.reason || 'Loaded from database.',
                                  status: cmd.status,
                                  latency_ms: '—',
                                });
                                setSimulationResult(null);
                                setSimulationError(null);
                                setExecutionResult(null);
                                setExecutionError(null);
                              }}
                              className="btn btn-ghost btn-sm"
                            >
                              Select
                            </button>
                          </td>
                        </tr>
                      ))
                    )}
                  </tbody>
                </table>
              </div>
            </section>
          </>
        )}

        {/* TAB 2: API INSPECTOR */}
        {activeTab === 'api_explorer' && (
          <section className="table-card">
            <div className="table-card-header">
              <div>
                <h2 style={{ fontSize: '0.95rem', fontWeight: 800 }}>
                  HTTP / OPENAPI CONTRACT INSPECTOR
                </h2>
                <p className="muted" style={{ fontSize: '0.8rem', fontWeight: 600 }}>
                  Real-time trace of requests, status codes, latencies, and JSON payloads.
                </p>
              </div>
              <button onClick={() => setRecentNetworkCalls([])} className="btn btn-ghost btn-sm">
                Clear History
              </button>
            </div>
            <div className="overflow-x-auto">
              <table className="data-table">
                <thead>
                  <tr>
                    <th>Time</th>
                    <th>Method</th>
                    <th>Endpoint</th>
                    <th>Status</th>
                    <th>Latency</th>
                    <th>Request</th>
                    <th>Response</th>
                  </tr>
                </thead>
                <tbody>
                  {recentNetworkCalls.length === 0 ? (
                    <tr>
                      <td colSpan="7" className="empty-state muted">
                        No HTTP calls logged yet.
                      </td>
                    </tr>
                  ) : (
                    recentNetworkCalls.map((call) => (
                      <tr key={call.id}>
                        <td className="mono">{call.time}</td>
                        <td className="mono" style={{ fontWeight: 800 }}>
                          {call.method}
                        </td>
                        <td className="mono" style={{ color: 'var(--text-primary)', fontWeight: 700 }}>
                          {call.endpoint}
                        </td>
                        <td>
                          <span
                            className={`badge ${
                              call.status >= 200 && call.status < 300
                                ? 'badge-emerald'
                                : call.status === 409
                                ? 'badge-amber'
                                : 'badge-rose'
                            }`}
                          >
                            {call.status}
                          </span>
                        </td>
                        <td className="mono">{call.latencyMs} ms</td>
                        <td className="mono max-w-xs truncate" style={{ fontSize: '0.75rem' }}>
                          {call.reqBody ? JSON.stringify(call.reqBody) : 'None'}
                        </td>
                        <td className="mono max-w-xs truncate" style={{ fontSize: '0.75rem' }}>
                          {JSON.stringify(call.resBody)}
                        </td>
                      </tr>
                    ))
                  )}
                </tbody>
              </table>
            </div>
          </section>
        )}

        {/* TAB 3: AUDIT VAULT */}
        {activeTab === 'audit_vault' && (
          <section className="table-card">
            <div className="table-card-header">
              <div>
                <h2 style={{ fontSize: '0.95rem', fontWeight: 800 }}>
                  SQLITE IMMUTABLE AUDIT VAULT
                </h2>
                <p className="muted" style={{ fontSize: '0.8rem', fontWeight: 600 }}>
                  Append-only audit trail protected by SQLite BEFORE UPDATE / DELETE triggers.
                </p>
              </div>
              <div className="flex flex-wrap items-center gap-2">
                <input
                  type="text"
                  placeholder="Filter Command UUID..."
                  value={auditSearchQuery}
                  onChange={(e) => setAuditSearchQuery(e.target.value)}
                  className="form-control"
                  style={{ width: 200, minHeight: 34, padding: '4px 10px', fontSize: '0.8rem' }}
                />
                <select
                  value={auditFilterVerdict}
                  onChange={(e) => setAuditFilterVerdict(e.target.value)}
                  className="form-control"
                  style={{ width: 150, minHeight: 34, padding: '4px 10px', fontSize: '0.8rem' }}
                >
                  <option value="ALL">All Decisions</option>
                  <option value="ALLOW">ALLOW</option>
                  <option value="REVIEW">REVIEW</option>
                  <option value="DENY">DENY</option>
                  <option value="APPROVE">APPROVE</option>
                  <option value="REJECT">REJECT</option>
                </select>
                <button onClick={refreshAudit} className="btn btn-ghost btn-sm">
                  <RefreshCw className="w-3.5 h-3.5" /> Refresh
                </button>
                <button
                  type="button"
                  disabled={filteredAudit.length === 0}
                  onClick={() => handleExportAudit('csv')}
                  className="btn btn-ghost btn-sm"
                  title="Download filtered audit log as CSV"
                >
                  <Download className="w-3.5 h-3.5" /> Export CSV
                </button>
                <button
                  type="button"
                  disabled={filteredAudit.length === 0}
                  onClick={() => handleExportAudit('json')}
                  className="btn btn-ghost btn-sm"
                  title="Download filtered audit log as JSON"
                >
                  <Download className="w-3.5 h-3.5" /> Export JSON
                </button>
              </div>
            </div>

            <div className="overflow-x-auto">
              <table className="data-table">
                <thead>
                  <tr>
                    <th>Time</th>
                    <th>Command UUID</th>
                    <th>Event Type</th>
                    <th>Actor</th>
                    <th>Decision</th>
                    <th>Reason Code</th>
                    <th>Reason</th>
                  </tr>
                </thead>
                <tbody>
                  {filteredAudit.length === 0 ? (
                    <tr>
                      <td colSpan="7" className="empty-state muted">
                        {canAudit
                          ? 'No audit records found.'
                          : 'Sign in with an operator holding the auditor role to view audit logs.'}
                      </td>
                    </tr>
                  ) : (
                    filteredAudit.map((evt) => (
                      <tr key={evt.event_id}>
                        <td className="mono">
                          {evt.timestamp ? new Date(evt.timestamp).toLocaleTimeString() : '—'}
                        </td>
                        <td className="mono" style={{ fontWeight: 700, color: 'var(--text-primary)' }}>
                          {evt.command_id}
                        </td>
                        <td className="mono" style={{ fontSize: '0.78rem' }}>
                          {evt.event_type}
                        </td>
                        <td className="mono" style={{ fontSize: '0.78rem' }}>
                          {evt.actor_id || 'system'}
                        </td>
                        <td>
                          {evt.decision ? (
                            <span className={`badge ${badgeClassForStatus(evt.decision)}`}>
                              {evt.decision}
                            </span>
                          ) : (
                            <span className="muted">—</span>
                          )}
                        </td>
                        <td className="mono" style={{ fontSize: '0.78rem' }}>
                          {evt.reason_code || '—'}
                        </td>
                        <td className="max-w-xs truncate">{evt.reason || '—'}</td>
                      </tr>
                    ))
                  )}
                </tbody>
              </table>
            </div>
          </section>
        )}

        {/* TAB 4: OPERATOR ADMIN */}
        {activeTab === 'admin' && canAdmin && (
          <OperatorAdminPanel
            operators={operators}
            error={adminError}
            onRefresh={refreshOperators}
            onCreateOperator={async (payload) => {
              try {
                setAdminError(null);
                await api.createOperator(payload);
                await refreshOperators();
              } catch (err) {
                setAdminError(err.message);
              }
            }}
            onAssignDevice={async (operatorId, deviceId) => {
              try {
                setAdminError(null);
                await api.assignDevice(operatorId, deviceId);
                await refreshOperators();
                await refreshDeviceState();
              } catch (err) {
                setAdminError(err.message);
              }
            }}
            onRevokeDevice={async (operatorId, deviceId) => {
              try {
                setAdminError(null);
                await api.revokeDevice(operatorId, deviceId);
                await refreshOperators();
                await refreshDeviceState();
              } catch (err) {
                setAdminError(err.message);
              }
            }}
            onToggleStatus={async (operatorId, isActive) => {
              try {
                setAdminError(null);
                await api.updateOperatorStatus(operatorId, isActive);
                await refreshOperators();
              } catch (err) {
                setAdminError(err.message);
              }
            }}
          />
        )}
      </main>

      {/* CYBERWATCH-STYLE FOOTER */}
      <footer className="app-footer" role="contentinfo">
        <div className="footer-inner">
          <p>
            &copy; {new Date().getFullYear()} <strong>Project Aegis</strong> &mdash; Cyber-Physical
            Action Gatekeeper
          </p>
          <p>
            <strong>GATEWAY &rarr;</strong>{' '}
            <span className="highlight-cyan">{gatewayLabel.toUpperCase()}</span>
          </p>
        </div>
      </footer>
    </div>
  );
}
