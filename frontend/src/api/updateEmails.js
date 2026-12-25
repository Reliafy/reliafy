import { request } from "./core.js";

// ---- Product-update emails ------------------------------------------------------

// Unsubscribe links carry a signed token (?t=) and work signed-out, so these
// need no user — request() simply sends no Authorization header then.
// Each returns { email (masked), subscribed }; an unknown token is a 404.
function emailTokenUrl(path, token) {
  return `/api/email/${path}?t=${encodeURIComponent(token)}`;
}

export function unsubscribeEmail(token) {
  return request(emailTokenUrl("unsubscribe", token), { method: "POST" });
}

export function resubscribeEmail(token) {
  return request(emailTokenUrl("resubscribe", token), { method: "POST" });
}

// How the editors behave for the signed-in user: { autosave: bool } (the RBD builder saves
// after each change unless it's false).
export function getEditorPreferences() {
  return request("/api/me/editor-preferences");
}

export function setEditorPreferences(prefs) {
  return request("/api/me/editor-preferences", {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(prefs),
  });
}

// The signed-in user's email preferences: { updates: bool }.
export function getEmailPreferences() {
  return request("/api/me/email-preferences");
}

export function setEmailPreferences(prefs) {
  return request("/api/me/email-preferences", {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(prefs),
  });
}
