import React, { useState } from 'react';
import { Plus, RefreshCw, Shield, UserCheck, UserX, X } from 'lucide-react';

const AVAILABLE_ROLES = ['requester', 'approver', 'simulator', 'auditor', 'operator_admin'];

export default function OperatorAdminPanel({
  operators,
  onRefresh,
  onCreateOperator,
  onAssignDevice,
  onRevokeDevice,
  onToggleStatus,
  error,
}) {
  const [username, setUsername] = useState('');
  const [password, setPassword] = useState('');
  const [selectedRoles, setSelectedRoles] = useState(['requester']);
  const [deviceInputs, setDeviceInputs] = useState({});

  const toggleRole = (role) => {
    setSelectedRoles((prev) =>
      prev.includes(role) ? prev.filter((r) => r !== role) : [...prev, role]
    );
  };

  const handleCreate = (e) => {
    e.preventDefault();
    if (!username.trim() || password.length < 6 || selectedRoles.length === 0) return;
    onCreateOperator({
      username: username.trim(),
      password,
      roles: selectedRoles,
    });
    setUsername('');
    setPassword('');
  };

  return (
    <div className="space-y-6">
      <div className="cw-card">
        <div className="table-card-header">
          <div className="flex items-center gap-2">
            <Shield className="w-4 h-4" />
            <h2 style={{ fontSize: '0.95rem', fontWeight: 800 }}>PROVISION NEW OPERATOR</h2>
          </div>
          <button onClick={onRefresh} className="btn btn-ghost btn-sm">
            <RefreshCw className="w-3.5 h-3.5" /> Refresh
          </button>
        </div>

        <div style={{ padding: '20px' }}>
          <form onSubmit={handleCreate} className="grid grid-cols-1 md:grid-cols-12 gap-4 items-end">
            <div className="md:col-span-3 form-group" style={{ marginBottom: 0 }}>
              <label>Username</label>
              <input
                type="text"
                value={username}
                onChange={(e) => setUsername(e.target.value)}
                placeholder="operator-02"
                className="form-control"
                required
              />
            </div>
            <div className="md:col-span-3 form-group" style={{ marginBottom: 0 }}>
              <label>Password (min 6 chars)</label>
              <input
                type="password"
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                placeholder="••••••••"
                minLength={6}
                className="form-control"
                required
              />
            </div>
            <div className="md:col-span-4 form-group" style={{ marginBottom: 0 }}>
              <label>Roles</label>
              <div className="flex flex-wrap gap-1.5">
                {AVAILABLE_ROLES.map((role) => (
                  <button
                    key={role}
                    type="button"
                    onClick={() => toggleRole(role)}
                    className={`preset-chip ${selectedRoles.includes(role) ? 'active' : ''}`}
                  >
                    {role}
                  </button>
                ))}
              </div>
            </div>
            <div className="md:col-span-2">
              <button type="submit" className="btn btn-primary w-full">
                <Plus className="w-4 h-4" /> Create
              </button>
            </div>
          </form>

          {error && (
            <div className="alert alert-danger mt-4" style={{ marginBottom: 0 }}>
              {error}
            </div>
          )}
        </div>
      </div>

      <div className="table-card">
        <div className="table-card-header">
          <h3 style={{ fontSize: '0.95rem', fontWeight: 800 }}>
            REGISTERED OPERATORS &amp; DEVICE BINDINGS
          </h3>
          <span className="mono muted" style={{ fontSize: '0.75rem', fontWeight: 800 }}>
            {operators.length} ACCOUNTS
          </span>
        </div>
        <div className="overflow-x-auto">
          <table className="data-table">
            <thead>
              <tr>
                <th>Username</th>
                <th>Status</th>
                <th>Roles</th>
                <th>Assigned Devices</th>
                <th>Bind Device</th>
                <th>Action</th>
              </tr>
            </thead>
            <tbody>
              {operators.map((op) => (
                <tr key={op.operator_id}>
                  <td style={{ fontWeight: 800, color: 'var(--text-primary)' }}>{op.username}</td>
                  <td>
                    <span className={`badge ${op.is_active ? 'badge-emerald' : 'badge-rose'}`}>
                      {op.is_active ? 'ACTIVE' : 'DISABLED'}
                    </span>
                  </td>
                  <td className="mono" style={{ fontSize: '0.78rem' }}>
                    {op.roles.join(', ')}
                  </td>
                  <td className="mono" style={{ fontSize: '0.78rem', fontWeight: 700 }}>
                    {op.assigned_devices.length > 0 ? (
                      <div className="flex flex-wrap gap-1.5">
                        {op.assigned_devices.map((deviceId) => (
                          <span
                            key={deviceId}
                            className="inline-flex items-center gap-1 badge badge-cyan"
                          >
                            <span>{deviceId}</span>
                            <button
                              type="button"
                              onClick={() => onRevokeDevice(op.operator_id, deviceId)}
                              title={`Unbind ${deviceId}`}
                              aria-label={`Unbind ${deviceId} from ${op.username}`}
                              className="hover:opacity-75"
                              style={{
                                background: 'transparent',
                                border: 'none',
                                padding: 0,
                                cursor: 'pointer',
                                color: 'inherit',
                                display: 'inline-flex',
                                alignItems: 'center',
                              }}
                            >
                              <X className="w-3 h-3" />
                            </button>
                          </span>
                        ))}
                      </div>
                    ) : (
                      '—'
                    )}
                  </td>
                  <td>
                    {op.roles.includes('simulator') ? (
                      <div className="flex gap-1.5">
                        <input
                          type="text"
                          placeholder="motor-01"
                          value={deviceInputs[op.operator_id] || ''}
                          onChange={(e) =>
                            setDeviceInputs((prev) => ({
                              ...prev,
                              [op.operator_id]: e.target.value,
                            }))
                          }
                          className="form-control mono"
                          style={{ width: 120, minHeight: 32, padding: '4px 8px', fontSize: '0.78rem' }}
                        />
                        <button
                          onClick={() => {
                            const d = (deviceInputs[op.operator_id] || '').trim();
                            if (d) {
                              onAssignDevice(op.operator_id, d);
                              setDeviceInputs((prev) => ({ ...prev, [op.operator_id]: '' }));
                            }
                          }}
                          className="btn btn-cyan btn-sm"
                        >
                          Bind
                        </button>
                      </div>
                    ) : (
                      <span className="muted" style={{ fontSize: '0.75rem' }}>
                        Requires simulator role
                      </span>
                    )}
                  </td>
                  <td>
                    <button
                      onClick={() => onToggleStatus(op.operator_id, !op.is_active)}
                      className={`btn btn-sm ${op.is_active ? 'btn-rose' : 'btn-emerald'}`}
                    >
                      {op.is_active ? (
                        <UserX className="w-3.5 h-3.5" />
                      ) : (
                        <UserCheck className="w-3.5 h-3.5" />
                      )}
                      {op.is_active ? 'Disable' : 'Enable'}
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
}
