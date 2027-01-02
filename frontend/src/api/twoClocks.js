import { authedFetch, downloadFile, postJson, request } from "./core.js";

// ---- Two clocks (hours and starts, cycles, landings...) ---------------------
// A life on two clocks at a usage rate (its second clock per unit of the first): a saved model, or a
// fresh fit's at_rate_path. { rate, times?, reliability? } → B-lives with 90% lower
// bounds, the curve with its band, the sentence.
export function modelAtRate(modelId, body) {
  return request(`/api/models/${modelId}/at-rate`, { method: "POST", body: JSON.stringify(body || {}),
    headers: { "Content-Type": "application/json" } });
}

// Correlated lives: the joint reliability at one time per life, from the fit's (or the saved
// model's) ``functions.joint_path``.
export function jointReliability(path, at) {
  return request(path, { method: "POST", body: JSON.stringify({ at }),
    headers: { "Content-Type": "application/json" } });
}

export function fitAtRate(path, body) {
  return request(path, { method: "POST", body: JSON.stringify(body || {}),
    headers: { "Content-Type": "application/json" } });
}

// The Explorer: a row on a life on two clocks given its own usage rate
// (null: back to the position's operating plan's).
export function setPositionModelUsageRate(linkId, usageRate) {
  return request(`/api/maintenance/position-models/${linkId}/usage-rate`, { method: "PUT",
    body: JSON.stringify({ usage_rate: usageRate }), headers: { "Content-Type": "application/json" } });
}

// Spares for the year (Nov 2026): every part a failure or a task uses in a scope (id: a position
// and what's inside it, within root; a location; a class; a product: its items, or fleetSize new
// ones when none is built), one row each. Also over MCP: maintenance get.spares_year.
function sparesYearQuery({ id, root, months, serviceLevel, fleetSize, hoursPerDay, leaveOut } = {}) {
  const q = new URLSearchParams();
  if (id) q.set("id", id);
  if (root) q.set("root", root);
  if (months) q.set("months", String(months));
  if (serviceLevel) q.set("service_level", serviceLevel);
  if (fleetSize) q.set("fleet_size", String(fleetSize));
  if (hoursPerDay) q.set("hours_per_day", String(hoursPerDay));
  if (leaveOut?.length) q.set("leave_out", leaveOut.join(","));
  return q;
}
export function getSparesYear(opts = {}) {
  return request(`/api/maintenance/spares-year?${sparesYearQuery(opts)}`);
}
export async function getSparesYearCsv(opts = {}) {
  const q = sparesYearQuery(opts);
  q.set("format", "csv");
  const res = await authedFetch(`/api/maintenance/spares-year?${q}`);
  if (!res.ok) throw new Error(`The export failed (${res.status}). Try again.`);
  return res.blob();
}
// A package's next visit: its parts against usable stock and lead time; leaveOut: task ids off the visit.
export function getPackageParts(packageId, { leaveOut } = {}) {
  const q = new URLSearchParams();
  if (leaveOut?.length) q.set("leave_out", leaveOut.join(","));
  return request(`/api/maintenance/packages/${packageId}/parts?${q}`);
}
// A stock count: {location_id, counted, on, by?, reason?}: what was on the shelf on the day counted.
export function countMaintenanceStock(partId, body) {
  return postJson(`/api/maintenance/parts/${partId}/count`, body);
}

// The organisation's diagnostic bundle (local accounts, administrators): a zip
// of redacted logs, versions and health checks. Nothing is sent anywhere.
export function downloadDiagnostics(days = 7) {
  return downloadFile(`/api/org/diagnostics?days=${encodeURIComponent(days)}`, "reliafy-diagnostics.zip");
}
// Where a saved non-repairable model is used, by its id ({rbds, fleets, analyses, positions|null}).
export function getModelUsedIn(id) {
  return request(`/api/models/${encodeURIComponent(id)}/used-in`);
}
