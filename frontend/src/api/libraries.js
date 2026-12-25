import { postJson, putJson, request } from "./core.js";

// ---- Libraries (backend/routers/libraries.py): the user's own libraries of data and models,
// shared with workspaces or published, beside the built-in handbooks. Reads work signed out
// (public libraries only); writes need sign-in.
const libsPath = (id = null, rest = "") =>
  `/api/libraries${id ? `/${encodeURIComponent(id)}` : ""}${rest}`;
const libEntryPath = (id, entryId, rest = "") => libsPath(id, `/entries/${encodeURIComponent(entryId)}${rest}`);
// {libraries: [card], signed_in, workspace_id, licences: [{id, name}]}
export function listLibraries() {
  return request(libsPath());
}
// {entries: [entry + library], builtin: [card]}; type "data" | "model".
export function listLibraryEntries(type, q = "") {
  const params = new URLSearchParams();
  if (type) params.set("type", type);
  if (q) params.set("q", q);
  const s = params.toString();
  return request(`${libsPath(null, "/entries")}${s ? `?${s}` : ""}`);
}
export function getLibrary(id) {
  return request(libsPath(id));
}
export function getLibraryEntry(id, entryId) {
  return request(libEntryPath(id, entryId));
}
// {name, description?, source?, citation?, notes?}
export function createLibrary(body) {
  return request(libsPath(), asJsonBody("POST", body));
}
export function updateLibrary(id, changes) {
  return request(libsPath(id), asJsonBody("PATCH", changes));
}
// {visibility, workspaces?, licence?, source?, citation?, rights_confirmed?}
export function setLibraryVisibility(id, body) {
  return request(libsPath(id, "/visibility"), asJsonBody("PUT", body));
}
export function deleteLibrary(id) {
  return request(libsPath(id), { method: "DELETE" });
}
// {dataset_id} or {model_id, collection}: a snapshot of it now. -> {entry, library}
export function addLibraryEntry(id, body) {
  return request(libsPath(id, "/entries"), asJsonBody("POST", body));
}
export function removeLibraryEntry(id, entryId) {
  return request(libEntryPath(id, entryId), { method: "DELETE" });
}
export function refreshLibraryEntry(id, entryId) {
  return request(libEntryPath(id, entryId, "/refresh"), asJsonBody("POST", {}));
}
// {name?, with_dataset?} -> {dataset: {id, name, url, reused} | null, model: {id, name, url} | null}
export function copyLibraryEntry(id, entryId, body = {}) {
  return request(libEntryPath(id, entryId, "/use"), asJsonBody("POST", body));
}
function asJsonBody(method, body) {
  return { method, headers: { "Content-Type": "application/json" }, body: JSON.stringify(body || {}) };
}

// How a position runs (its operating plan; operatingPlan.js has the shape). A position's or an
// item's (an item runs as the position it's fitted to); `root`: the asset opened, so a plan
// above it is never used.
// `daysFrom`: the first of the 14 days given day by day (default today).
export function getOperatingPlan(kind, id, root = null, daysFrom = null) {
  const q = new URLSearchParams({ ...(root ? { root } : {}), ...(daysFrom ? { days_from: daysFrom } : {}) }).toString();
  return request(`/api/maintenance/${kind === "item" ? "items" : "positions"}/${id}/operating-plan${q ? `?${q}` : ""}`);
}
// The Explorer's Operations tab in one read: each position's duty (its own, or the one it takes
// from above it), other use, shutdown and outage windows (own and inherited) and time zone, inside
// `root` (the asset opened).
export function getOperations(root = null) {
  return request(`/api/maintenance/operations${root ? `?root=${encodeURIComponent(root)}` : ""}`);
}
// A planned outage on a position: {start?, until?, reason}. Back in service ends it; `body` says what
// its tasks' dates do for the time it was out: {choice: keep | carry_on | restart, tasks: {id: choice}}.
export function takeOutOfService(positionId, body) {
  return postJson(`/api/maintenance/positions/${positionId}/out-of-service`, body);
}
export function backInService(positionId, body = {}) {
  return postJson(`/api/maintenance/positions/${positionId}/back-in-service`, body);
}
// The forecast for a position and everything inside it (inside `root`, the asset opened): tasks on
// dates, work per period, expected failures and cost with a 90% range, and what each rests on.
export function getPositionForecast(positionId, { root = null, period = "month", periods = 12 } = {}) {
  const q = new URLSearchParams({ period, periods: String(periods) });
  if (root) q.set("root", root);
  return request(`/api/maintenance/positions/${positionId}/forecast?${q}`);
}
// A forecast's details (the Explorer's Forecast rows and Forecast…): `q` {root?, basis? (calendar |
// hours), period?, months?, end?, hours?, every?, reading?, task_id?, package_id?}
// (forecastDetails.js detailsQuery builds it).
export function getForecastDetails(positionId, q = {}) {
  const p = new URLSearchParams(Object.entries(q).filter(([, v]) => v != null && v !== "").map(([k, v]) => [k, String(v)]));
  return request(`/api/maintenance/positions/${encodeURIComponent(positionId)}/forecast/details?${p}`);
}
// {plan, name?, time_zone?, from?, notes?}: how it runs from a date (default today).
export function setOperatingPlan(positionId, body) {
  return putJson(`/api/maintenance/positions/${positionId}/operating-plan`, body);
}
export function endOperatingPlan(positionId, until = null) {
  return postJson(`/api/maintenance/positions/${positionId}/operating-plan/end`, until ? { until } : {});
}
