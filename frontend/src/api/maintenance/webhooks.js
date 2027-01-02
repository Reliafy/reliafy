import { request } from "../core.js";
// ---- webhooks: the addresses told when maintenance work changes ------------------------
const BASE = "/api/maintenance/webhooks";
const at = (id, what = "") => `${BASE}/${encodeURIComponent(id)}${what}`;
const send = (method, body) => ({
  method, headers: { "Content-Type": "application/json" }, body: JSON.stringify(body || {}),
});

export const listWebhooks = () => request(BASE);
// The answer's `secret` is the only time it's ever sent.
export const createWebhook = (url, events) => request(BASE, send("POST", { url, events }));
export const updateWebhook = (id, changes) => request(at(id), send("PATCH", changes));
export const deleteWebhook = (id) => request(at(id), { method: "DELETE" });
export const pauseWebhook = (id) => request(at(id, "/pause"), send("POST"));
// from: "last" (the event it stopped at) or "now".
export const resumeWebhook = (id, from) => request(at(id, "/resume"), send("POST", { from }));
export const replaceWebhookSecret = (id) => request(at(id, "/secret"), send("POST"));
export const testWebhook = (id) => request(at(id, "/test"), send("POST"));
export const listWebhookDeliveries = (id) => request(at(id, "/deliveries"));
