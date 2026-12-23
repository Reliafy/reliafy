import { postJson, request } from "./core.js";

// ---- Fleet failure forecasting ---------------------------------------------------

export function listFleets() {
  return request("/api/fleet/fleets");
}

// ``modelKind``: what ``modelId`` is — "life" (a saved non-repairable model; the server
// stores "regression" when it's a regression model, #234), "alt" (an ALT
// model, #234) or "recurrent" (a recurrent-event model — repairable items,
// every failure counted; #235).
export function createFleet(name, modelId, modelKind = "life") {
  return request("/api/fleet/fleets", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ name, model_id: modelId, model_kind: modelKind }),
  });
}

// A quick spares forecast, not saved (Decisions › Forecasts › Spares forecast): the saved-fleet
// engine on {distribution_id, params, extras?, unit?, name?, units?, ages, rate, periods,
// period_label, strategy, replace_at?, failure_cost?, planned_cost?, spares?}.
export function sparesScratchForecast(body) {
  return postJson("/api/fleet/scratch-forecast", body);
}
// The quick forecast as a sentence (Decisions › Forecasts): {units, running, months, start?, work?,
// part?, spares?}: lines by owner, totals with 90% two-sided ranges, rows by period. Nothing is saved.
export function quickForecast(body) {
  return postJson("/api/fleet/quick-forecast", body);
}
// The forecast by owner for an Explorer node (Open in › in the quick forecast tool): `kind`
// position (and everything below it), task or package; `root` the asset opened; months 12–60.
export function getForecastLines({ kind, id, root = null, months = 12, window = null, windowUnit = null, whatif = null, start = null, workingAtStart = false, planWhatif = null }) {
  const base = { position: "positions", task: "tasks", package: "packages" }[kind];
  // The window: 12, 24, 36 or 60 months, or so many days, weeks, months or (operating) hours.
  const q = new URLSearchParams(window != null ? { window: String(window), window_unit: windowUnit || "days" } : { months: String(months) });
  if (root) q.set("root", root);
  // A window that starts later (an ISO day): what falls inside it of the forecast from today; or, if asked,
  // every item in place today taken to be working then.
  if (start) q.set("start", start);
  if (start && workingAtStart) q.set("working_at_start", "true");
  // An unsaved what-if operating plan, {plan, from?, position_id?}: its forecast beside (nothing saved).
  if (planWhatif) q.set("plan_whatif", JSON.stringify(planWhatif));
  // A what-if on supporting tasks: {task_id: {drop: true} | {interval: N}} (nothing is written).
  if (whatif && Object.keys(whatif).length) q.set("whatif", JSON.stringify(whatif));
  return request(`/api/maintenance/${base}/${encodeURIComponent(id)}/forecast-lines?${q}`);
}
// What the quick forecast tool and Optimal replacement take from an Explorer node (Open in ›):
// `kind` position (and everything below it), task or package; `root` the asset opened.
export function getForecastStart({ kind, id, root = null }) {
  const base = { position: "positions", task: "tasks", package: "packages" }[kind];
  const tail = root ? `?root=${encodeURIComponent(root)}` : "";
  return request(`/api/maintenance/${base}/${encodeURIComponent(id)}/forecast-start${tail}`);
}
export function getFleet(id) {
  return request(`/api/fleet/fleets/${id}`);
}

// The same forecast worked out from another saved life in the same unit (a refit): its items and settings kept.
export function changeFleetModel(id, modelId) {
  return request(`/api/fleet/fleets/${id}/model`, {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ model_id: modelId }),
  });
}

export function renameFleet(id, name) {
  return request(`/api/fleet/fleets/${id}`, {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ name }),
  });
}

export function deleteFleet(id) {
  return request(`/api/fleet/fleets/${id}`, { method: "DELETE" });
}

export function putFleetItems(id, settings, items, expectedUpdatedAt) {
  return request(`/api/fleet/fleets/${id}/items`, {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ settings, items, expected_updated_at: expectedUpdatedAt || null }),
  });
}

// The units still running in the fleet's model's data (a repairable model's
// systems), as items to add; nothing is saved.
export function getFleetRunningUnits(id) {
  return request(`/api/fleet/fleets/${id}/running-units`);
}

// A copy of a forecast (items and settings) for another scenario.
export function duplicateFleet(id, name) {
  return request(`/api/fleet/fleets/${id}/duplicate`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ name: name || null }),
  });
}

// Alerts on a fleet's expected failures (evaluated when usage arrives via the API).
export function listFleetAlerts(id) {
  return request(`/api/fleet/fleets/${id}/alerts`);
}

export function createFleetAlert(id, rule) {
  return request(`/api/fleet/fleets/${id}/alerts`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(rule),
  });
}

export function updateFleetAlert(id, alertId, changes) {
  return request(`/api/fleet/fleets/${id}/alerts/${alertId}`, {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(changes),
  });
}

export function deleteFleetAlert(id, alertId) {
  return request(`/api/fleet/fleets/${id}/alerts/${alertId}`, { method: "DELETE" });
}

// ---- Tracked fleets (degradation tracking groups) --------------------------------

export function listTrackedFleets() {
  return request("/api/fleet/tracked");
}

export function createTrackedFleet(name, modelId) {
  return request("/api/fleet/tracked", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ name, model_id: modelId }),
  });
}

export function getTrackedFleet(id) {
  return request(`/api/fleet/tracked/${id}`);
}

export function renameTrackedFleet(id, name) {
  return request(`/api/fleet/tracked/${id}`, {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ name }),
  });
}

export function deleteTrackedFleet(id) {
  return request(`/api/fleet/tracked/${id}`, { method: "DELETE" });
}
