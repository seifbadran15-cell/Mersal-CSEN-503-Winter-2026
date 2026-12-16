/*
 * api.js — the REST calls for accounts, users and groups (plain HTTP + JSON).
 * Owner: Member 3
 *
 * These are NOT chat messages — they are "other application-layer protocol
 * use" that the project spec allows (login, user list, creating groups).
 */

let token = null;

export function setToken(t) {
  token = t;
}

async function request(method, path, body) {
  const headers = { 'Content-Type': 'application/json' };
  if (token) headers.Authorization = `Bearer ${token}`;
  let res;
  try {
    res = await fetch(path, { method, headers, body: body ? JSON.stringify(body) : undefined });
  } catch {
    throw Object.assign(new Error('Cannot reach the server. Are you on the same Wi-Fi?'), { status: 0 });
  }
  const data = await res.json().catch(() => ({}));
  if (!res.ok) {
    const detail = Array.isArray(data.detail) ? 'Please fill in every field.' : data.detail;
    throw Object.assign(new Error(detail || data.reason || res.statusText), { status: res.status });
  }
  return data;
}

export const api = {
  register: (username, password, displayName) =>
    request('POST', '/api/register', { username, password, display_name: displayName }),
  login: (username, password) => request('POST', '/api/login', { username, password }),
  logout: () => request('POST', '/api/logout'),
  me: () => request('GET', '/api/me'),
  users: () => request('GET', '/api/users'),
  groups: () => request('GET', '/api/groups'),
  createGroup: (name, members) => request('POST', '/api/groups', { name, members }),
  addMember: (groupId, username) => request('POST', `/api/groups/${groupId}/members`, { username }),
  reportBench: (result) => request('POST', '/api/metrics/bench', result),
};
