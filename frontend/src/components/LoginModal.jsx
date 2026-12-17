import React, { useState } from 'react';
import { KeyRound, ShieldCheck, X } from 'lucide-react';

const DEMO_ACCOUNTS = [
  { label: 'Full Operator (4 roles)', username: 'operator', password: 'AegisOperator!2026' },
  { label: 'Admin (all 5 roles)', username: 'admin', password: 'AegisAdmin!2026' },
  { label: 'Requester Only', username: 'requester', password: 'AegisRequest!2026' },
  { label: 'Approver Only', username: 'approver', password: 'AegisApprove!2026' },
  { label: 'Simulator Only', username: 'simulator', password: 'AegisSim!2026' },
  { label: 'Auditor Only', username: 'auditor', password: 'AegisAudit!2026' },
];

export default function LoginModal({ open, onClose, onLogin, error, isSubmitting }) {
  const [username, setUsername] = useState('operator');
  const [password, setPassword] = useState('AegisOperator!2026');

  if (!open) return null;

  const handleSubmit = (e) => {
    e.preventDefault();
    onLogin(username.trim(), password);
  };

  return (
    <div className="fixed inset-0 z-[2000] flex items-center justify-center bg-slate-900/50 p-4 backdrop-blur-sm">
      <div className="login-card">
        <div className="flex items-start justify-between gap-3 mb-5">
          <div className="flex items-center gap-3">
            <div
              className="p-2 rounded-md border-2 border-[var(--border-main)]"
              style={{ background: 'var(--accent-yellow)', color: '#0f172a', boxShadow: '2px 2px 0 var(--shadow-neo)' }}
            >
              <ShieldCheck className="w-5 h-5" />
            </div>
            <div>
              <h2 style={{ fontSize: '1.35rem', fontWeight: 900, letterSpacing: '-0.5px' }}>
                Operator Portal Access
              </h2>
              <p className="muted" style={{ fontSize: '0.82rem', fontWeight: 600 }}>
                Authenticate with your Project Aegis JWT credentials
              </p>
            </div>
          </div>
          <button
            onClick={onClose}
            className="theme-toggle-btn"
            style={{ width: 32, height: 32 }}
            aria-label="Close login modal"
          >
            <X className="w-4 h-4" />
          </button>
        </div>

        <form onSubmit={handleSubmit}>
          <div className="form-group">
            <label>Username</label>
            <input
              type="text"
              value={username}
              onChange={(e) => setUsername(e.target.value)}
              className="form-control"
              required
            />
          </div>

          <div className="form-group">
            <label>Password</label>
            <input
              type="password"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              className="form-control"
              required
            />
          </div>

          {error && (
            <div className="alert alert-danger" style={{ fontSize: '0.82rem' }}>
              {error}
            </div>
          )}

          <button type="submit" disabled={isSubmitting} className="btn-action-execute">
            <KeyRound className="w-4 h-4" />
            <span>{isSubmitting ? 'Signing in...' : 'Sign In via /api/v1/auth/token'}</span>
          </button>
        </form>

        <div className="mt-5 pt-4" style={{ borderTop: '2px solid var(--border-main)' }}>
          <div className="demo-notice mb-3">
            Quick-fill demo accounts (<span className="mono">python -m app.cli.seed_demo</span>)
          </div>
          <div className="grid grid-cols-2 gap-2">
            {DEMO_ACCOUNTS.map((acct) => (
              <button
                key={acct.username}
                type="button"
                onClick={() => {
                  setUsername(acct.username);
                  setPassword(acct.password);
                }}
                className="preset-chip text-left"
                style={{ padding: '6px 10px', textTransform: 'none' }}
              >
                <div style={{ fontWeight: 800, fontSize: '0.78rem' }}>{acct.username}</div>
                <div className="muted" style={{ fontSize: '0.68rem', fontWeight: 600 }}>
                  {acct.label}
                </div>
              </button>
            ))}
          </div>
        </div>
      </div>
    </div>
  );
}
