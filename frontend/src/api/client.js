export function createApiClient({ getBaseUrl, getToken, onLog }) {
  async function request(method, path, { body = undefined, form = undefined, skipAuth = false } = {}) {
    const baseUrl = getBaseUrl().replace(/\/$/, '');
    const headers = {};
    const token = getToken();
    if (!skipAuth && token) {
      headers['Authorization'] = `Bearer ${token}`;
    }

    let requestPayload = undefined;
    let loggedReqBody = body ?? null;

    if (form) {
      headers['Content-Type'] = 'application/x-www-form-urlencoded';
      requestPayload = new URLSearchParams(form).toString();
      loggedReqBody = { ...form, password: form.password ? '***' : undefined };
    } else if (body !== undefined) {
      headers['Content-Type'] = 'application/json';
      requestPayload = JSON.stringify(body);
    }

    const t0 = performance.now();
    const res = await fetch(`${baseUrl}${path}`, {
      method,
      headers,
      body: requestPayload,
    });
    const latency = +(performance.now() - t0).toFixed(1);

    let data = null;
    try {
      data = await res.json();
    } catch {
      data = null;
    }

    if (onLog) {
      onLog({
        id: Math.random().toString(36).substring(2, 8),
        time: new Date().toLocaleTimeString(),
        method,
        endpoint: path,
        status: res.status,
        reqBody: loggedReqBody,
        resBody: data,
        latencyMs: latency,
      });
    }

    if (!res.ok) {
      const detail = data?.detail;
      const err = new Error(
        typeof detail === 'string'
          ? detail
          : detail?.message || `HTTP ${res.status}`
      );
      err.status = res.status;
      err.code = typeof detail === 'object' ? detail?.code : null;
      err.payload = data;
      err.latencyMs = latency;
      throw err;
    }

    return { data, status: res.status, latencyMs: latency };
  }

  return {
    health: () => request('GET', '/health', { skipAuth: true }),
    login: (username, password) =>
      request('POST', '/api/v1/auth/token', {
        form: { username, password },
        skipAuth: true,
      }),
    getMe: () => request('GET', '/api/v1/auth/me'),
    submitCommand: (payload) => request('POST', '/api/v1/commands', { body: payload }),
    listCommands: (statusFilter = '') =>
      request('GET', `/api/v1/commands${statusFilter ? `?status=${encodeURIComponent(statusFilter)}` : ''}`),
    getCommand: (commandId) => request('GET', `/api/v1/commands/${commandId}`),
    submitApproval: (commandId, payload) =>
      request('POST', `/api/v1/approvals/${commandId}`, { body: payload }),
    simulateCommand: (commandId) =>
      request('POST', `/api/v1/commands/${commandId}/simulate`),
    executeCommand: (commandId) =>
      request('POST', `/api/v1/commands/${commandId}/execute`),
    listDevices: () => request('GET', '/api/v1/devices'),
    getDeviceState: (deviceId) => request('GET', `/api/v1/devices/${deviceId}/state`),
    postDeviceState: (deviceId, payload) =>
      request('POST', `/api/v1/devices/${deviceId}/state`, { body: payload }),
    simulateFault: (deviceId, preset) =>
      request('POST', `/api/v1/devices/${deviceId}/simulate-fault`, { body: { preset } }),
    listAudit: (limit = 100) => request('GET', `/api/v1/audit?limit=${limit}`),
    getCommandAudit: (commandId) => request('GET', `/api/v1/audit/${commandId}`),
    listOperators: () => request('GET', '/api/v1/operators'),
    createOperator: (payload) => request('POST', '/api/v1/operators', { body: payload }),
    assignDevice: (operatorId, deviceId) =>
      request('POST', `/api/v1/operators/${operatorId}/devices`, { body: { device_id: deviceId } }),
    revokeDevice: (operatorId, deviceId) =>
      request('DELETE', `/api/v1/operators/${operatorId}/devices/${encodeURIComponent(deviceId)}`),
    updateOperatorStatus: (operatorId, isActive) =>
      request('PATCH', `/api/v1/operators/${operatorId}/status`, { body: { is_active: isActive } }),
  };
}
