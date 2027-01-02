// Local accounts (a self-hosted organisation, VITE_AUTH_MODE=local): sign-in
// with an email and password against this install's own server. The session
// is an HttpOnly cookie the browser sends by itself; every request that changes
// something also sends the session's CSRF token (from the reliafy_csrf
// cookie) in X-CSRF-Token, which the server checks.

export const CSRF_COOKIE = "reliafy_csrf";

// The CSRF token from document.cookie ("" when there's none).
export function csrfToken(cookie = typeof document === "undefined" ? "" : document.cookie) {
  for (const part of String(cookie || "").split(";")) {
    const [k, ...v] = part.trim().split("=");
    if (k === CSRF_COOKIE) return decodeURIComponent(v.join("="));
  }
  return "";
}

export function csrfHeaders() {
  const t = csrfToken();
  return t ? { "X-CSRF-Token": t } : {};
}

// The app's user shape (as the Firebase user it stands in for) from the
// server's session view.
export function toUser(view) {
  const u = view?.user;
  if (!u) return null;
  return {
    uid: u.uid,
    email: u.email,
    displayName: u.name || u.email,
    emailVerified: true,
    role: u.role,
    mustChangePassword: !!u.must_change_password,
  };
}

async function call(path, { method = "GET", body } = {}) {
  const res = await fetch(path, {
    method,
    credentials: "same-origin",
    headers: { ...(body !== undefined ? { "Content-Type": "application/json" } : {}), ...csrfHeaders() },
    body: body !== undefined ? JSON.stringify(body) : undefined,
  });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) {
    const err = new Error(data.detail || `Request failed (${res.status})`);
    err.status = res.status;
    throw err;
  }
  return data;
}

export const localStatus = () => call("/api/auth/local/status");
export const localSession = () => call("/api/auth/local/session");
export const localLogin = (email, password) => call("/api/auth/local/login", { method: "POST", body: { email, password } });
export const localLogout = () => call("/api/auth/local/logout", { method: "POST", body: {} });
export const localSetup = (email, name, password) =>
  call("/api/auth/local/setup", { method: "POST", body: { email, name, password } });
export const localChangePassword = (current, next) =>
  call("/api/auth/local/password", { method: "POST", body: { current, new: next } });
export const passwordLinkInfo = (token) =>
  call(`/api/auth/local/password-link?token=${encodeURIComponent(token)}`);
export const submitPasswordLink = (token, password) =>
  call("/api/auth/local/password-link", { method: "POST", body: { token, password } });

// The organisation page (administrators).
export const listOrgUsers = () => call("/api/org/users");
export const addOrgUser = (fields) => call("/api/org/users", { method: "POST", body: fields });
export const updateOrgUser = (uid, fields) =>
  call(`/api/org/users/${encodeURIComponent(uid)}`, { method: "PATCH", body: fields });
export const resetOrgUser = (uid, method) =>
  call(`/api/org/users/${encodeURIComponent(uid)}/reset`, { method: "POST", body: { method } });

export const MIN_PASSWORD = 10;

// Why a new password can't be used yet ("" when it can).
export function passwordProblem(password, confirm, email = "") {
  if (!password || password.length < MIN_PASSWORD) return `Use at least ${MIN_PASSWORD} characters.`;
  if (email && password.trim().toLowerCase() === email.trim().toLowerCase()) return "Don't use your email address as the password.";
  if (confirm !== undefined && confirm !== password) return "The two passwords don't match.";
  return "";
}
