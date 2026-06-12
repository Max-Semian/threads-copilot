const API_BASE = window.location.origin;

function getToken() {
  return sessionStorage.getItem('api_token');
}

function setToken(token) {
  if (token) sessionStorage.setItem('api_token', token);
  else sessionStorage.removeItem('api_token');
}

function isLoggedIn() {
  return !!getToken();
}

function logout() {
  setToken(null);
  window.location.hash = '';
  window.location.reload();
}

async function api(path, options = {}) {
  const url = `${API_BASE}${path}`;
  const headers = { 'Content-Type': 'application/json', ...options.headers };

  // Attach Bearer token if available and not the login endpoint
  const token = getToken();
  if (token && !path.startsWith('/auth/login')) {
    headers['Authorization'] = `Bearer ${token}`;
  }

  const config = {
    headers,
    ...options,
  };
  if (config.body && typeof config.body === 'object' && !(config.body instanceof FormData)) {
    config.body = JSON.stringify(config.body);
  }
  const res = await fetch(url, config);
  if (path === '/webhooks/threads' && res.status === 200) {
    return res;
  }
  if (!res.ok) {
    let msg = `HTTP ${res.status}`;
    try {
      const err = await res.json();
      msg = err.detail || msg;
    } catch {}
    throw new Error(msg);
  }
  const ct = res.headers.get('content-type') || '';
  if (ct.includes('text/html')) return res.text();
  if (ct.includes('text/csv')) return res.blob();
  return res.json();
}

// Shorthand methods
const API = {
  get: (path) => api(path),
  post: (path, body) => api(path, { method: 'POST', body }),
  patch: (path, body) => api(path, { method: 'PATCH', body }),
  delete: (path) => api(path, { method: 'DELETE' }),
  download: async (path) => {
    const url = `${API_BASE}${path}`;
    const headers = {};
    const token = getToken();
    if (token) headers['Authorization'] = `Bearer ${token}`;
    const res = await fetch(url, { headers });
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    return res.blob();
  },
};

function toast(msg, type = 'info') {
  const container = document.getElementById('toast');
  const el = document.createElement('div');
  el.className = `toast toast-${type}`;
  el.textContent = msg;
  container.appendChild(el);
  setTimeout(() => el.remove(), 3500);
}