import { postJson, request } from "../core.js";

// ---- Reliafy Maintenance (local only for now) --------------------------------------

// withTree: false leaves the asset tree out (Home reads none of it; on a large
// workspace it is most of the answer).
export function getMaintenanceOverview({ withTree = true } = {}) {
  return request(`/api/maintenance/overview${withTree ? "" : "?tree=false"}`);
}

// The asset trees for the tree pane: every position once, flat, with its status,
// plus the locations, the spares placed at them and the items with no home.
// within: one asset (a position, or a place): that asset alone, nothing of another one.
export function getMaintenanceTree({ within = null } = {}) {
  return request(`/api/maintenance/tree${within ? `?within=${encodeURIComponent(within)}` : ""}`);
}

// Work orders, newest first: status "open" for every one not yet done (most overdue
// first), "done" for the closed and cancelled ones; locationId for those on positions
// at that location or a location inside it; query to search them; limit for the first
// so many ({work_orders, total}); person (a uid, "me", "nobody" or "name:Acme Pumps") and priority
// (or "none") to narrow them.
export function listMaintenanceWorkOrders({ status, locationId, query, limit, person, priority } = {}) {
  const q = new URLSearchParams();
  if (status) q.set("status", status);
  if (locationId) q.set("location_id", locationId);
  if (query && query.trim()) q.set("q", query.trim());
  if (limit) q.set("limit", String(limit));
  if (person) q.set("person", person);
  if (priority) q.set("priority", priority);
  const qs = q.toString();
  return request(`/api/maintenance/work-orders${qs ? `?${qs}` : ""}`);
}

export function createMaintenancePosition(body) {
  return postJson("/api/maintenance/positions", body);
}

export function getMaintenancePosition(id) {
  return request(`/api/maintenance/positions/${id}`);
}

export function updateMaintenancePosition(id, body) {
  return request(`/api/maintenance/positions/${id}`, {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
}

export function fitMaintenanceItem(positionId, body) {
  return postJson(`/api/maintenance/positions/${positionId}/fit`, body);
}

// Many parts at once (#1007). Add several: positions inside parentId from a name pattern ("Motor {n}")
// and a count; dry_run (the default) lists the names. Its answer's position_ids take it back.
export function addSeveralPositions(body) {
  return postJson("/api/maintenance/setup/add-several", body);
}
export function undoAddSeveral(positionIds) {
  return postJson("/api/maintenance/setup/add-several/undo", { position_ids: positionIds });
}
// Add a backup… (Dec 2026): copies of a position beside it, `total` in all (the original included),
// and the redundancy set they make with it (mode "active": any 1 running; "standby": duty and cold
// standby), or one more member of the set it's in. dryRun (the default) only lists the names.
export function addBackup(positionId, { total = 2, mode = "active", dryRun = true } = {}) {
  return postJson(`/api/maintenance/positions/${encodeURIComponent(positionId)}/backup`, { total, mode, dry_run: dryRun });
}
// Take back an Add a backup: its answer's `undo` ({position_ids, group_id, created}).
export function undoAddBackup(undo) {
  return postJson("/api/maintenance/setup/backup/undo", undo);
}
// Fit every empty position new: a new item on one date in every empty position inside root_id;
// dry_run (the default) lists them. Its answer's fitments take it back.
export function fitEveryEmpty(body) {
  return postJson("/api/maintenance/setup/fit-every-empty", body);
}
export function undoFitEveryEmpty(fitments) {
  return postJson("/api/maintenance/setup/fit-every-empty/undo", { fitments });
}

// A position that never fails (a frame: it always works), or (false) one that can fail again.
export function setNeverFails(positionId, neverFails = true) {
  return postJson(`/api/maintenance/positions/${positionId}/never-fails`, { never_fails: neverFails });
}

export function removeMaintenanceItem(positionId, body) {
  return postJson(`/api/maintenance/positions/${positionId}/remove`, body);
}

// Replace the fitted item, a renewal (the Explorer's Replace…): {on, reason, failure_mode_id |
// failure_mode_text, item_id | new_item}. With work management on it's a work order closed at once.
export function replaceMaintenanceItem(positionId, body) {
  return postJson(`/api/maintenance/positions/${positionId}/replace`, body);
}

// The Data model page (graph access only): the live graph's labels and
// relationships, and the stored design ({available: false, reason} without one).
export function getGraphSchema() {
  return request("/api/maintenance/graph/schema");
}

export function getGraphDesign() {
  return request("/api/maintenance/graph/design");
}
