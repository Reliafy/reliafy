import { request } from "./core.js";

// ---- Personal API tokens ------------------------------------------------------

export function listApiTokens() {
  return request("/api/tokens");
}

// ``scopes``: any of "ingest", "read", "write".
export function createApiToken(name, scopes) {
  return request("/api/tokens", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ name, scopes }),
  });
}

export function revokeApiToken(id) {
  return request(`/api/tokens/${id}`, { method: "DELETE" });
}

// ---- OAuth: connecting Claude (and other MCP clients) --------------------------

// The pending authorization request behind /oauth/consent?request=<handle>:
// client name, where the browser will be sent back to, loopback or not.
export function getOAuthRequest(handle) {
  return request(`/oauth/authorize/request?request=${encodeURIComponent(handle)}`);
}

// Approve or deny it as the signed-in user; resolves to { redirect_to }. The
// handle goes in the query as well as the body: the MCP switch reads it there
// to let the Reliafy app's own sign-in through while connectors are off.
export function decideOAuthRequest(handle, approve) {
  return request(`/oauth/authorize/decision?request=${encodeURIComponent(handle)}`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ request: handle, approve }),
  });
}

// Settings > Connected apps.
export function listOAuthGrants() {
  return request("/api/me/oauth-grants");
}

export function revokeOAuthGrant(id) {
  return request(`/api/me/oauth-grants/${encodeURIComponent(id)}`, { method: "DELETE" });
}

// Pages added by optional extensions that this user may see:
// { mounts: [{ extension, id, label, title, path, section, bundle }] }.
export function getExtensionMounts() {
  return request("/api/extensions");
}

// Un-hide all dismissed sample artifacts.
export function restoreSamples() {
  return request("/api/samples/restore", { method: "POST" });
}

// Hide every shared sample for this user (inverse of restoreSamples).
export function removeSamples() {
  return request("/api/samples/remove", { method: "POST" });
}
