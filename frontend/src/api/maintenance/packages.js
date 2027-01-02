import { postJson, qs, request } from "../core.js";

// Work packages (Reliafy Maintenance; the Explorer's LSA tab): tasks done
// together on one visit, one work order per visit. A scope ({position_id} or
// {location_id}) lists those there or inside it, or holding a task there.

export function listPackages(scope = {}) {
  return request(`/api/maintenance/packages${qs(scope)}`);
}
export function getPackage(id) {
  return request(`/api/maintenance/packages/${encodeURIComponent(id)}`);
}
// Drafts from the tasks in no package (nothing saved); with weekday, the longer
// cadences are layers on the shortest.
export function proposePackages(scope = {}, weekday = null) {
  return request(`/api/maintenance/packages/propose${qs({ ...scope, weekday })}`);
}
// Several at once, all or nothing: [{ref?, ...a create's fields}], a layer's parent_id "@<ref>".
export function createPackages(packages) {
  return postJson("/api/maintenance/packages/batch", { packages });
}
export function createPackage(body) {
  return postJson("/api/maintenance/packages", body);
}
export function addPackageTask(id, body) {
  return postJson(`/api/maintenance/packages/${encodeURIComponent(id)}/tasks`, body);
}
export function removePackageTask(id, taskId) {
  return request(`/api/maintenance/packages/${encodeURIComponent(id)}/tasks/${encodeURIComponent(taskId)}`, { method: "DELETE" });
}
// Accept, with a reason, that the package visits a task later than the task's own limit allows
// (its own_limit), or take that back (accept false). No date moves. Answers the package.
export function acceptTaskLimit(id, taskId, { reason = "", accept = true } = {}) {
  return postJson(`/api/maintenance/packages/${encodeURIComponent(id)}/tasks/${encodeURIComponent(taskId)}/accept-limit`,
    accept ? { reason } : { accept: false });
}
// Change a package: name, timing (timing, every, unit, weekday, nth, day, clear_pattern),
// tolerance (tolerance, tolerance_unit; 0 removes it), trade, notes, or its tasks' visit
// rules (tasks: [{task_id, visit_rule, every_nth?, suppresses}]). Answers the package.
export function updatePackage(id, body) {
  return request(`/api/maintenance/packages/${encodeURIComponent(id)}`, {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body || {}),
  });
}
// How a top package's visits meet others on its asset: {covers?, joins?, needs?: [package ids],
// early_days?, when_covered?: "restart" | "keep" | "by_timing"}. Left out keeps what's stored;
// [] clears a list. Its next visits, and theirs, follow it. Answers the package, with `warnings`.
export function setPackageOverlap(id, body) {
  return request(`/api/maintenance/packages/${encodeURIComponent(id)}/overlap`, {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body || {}),
  });
}
// The choices for a package's overlap links: its asset's live top packages, each with its overlap and next visits
// (GET packages/strategy; positionId: any position on the asset).
export function getOverlapChoices(positionId) {
  return request(`/api/maintenance/packages/strategy${qs({ position_id: positionId })}`);
}
// change: pause ({reason, until?, full_visit?}), resume, retire ({reason?}) or restore.
// Raise one package's next visit now, on its own: {work_order, raised, lines_added, package}.
export function raisePackageVisit(id) {
  return postJson(`/api/maintenance/packages/${encodeURIComponent(id)}/raise`, {});
}

export function changePackage(id, change, body = {}) {
  return postJson(`/api/maintenance/packages/${encodeURIComponent(id)}/${change}`, body);
}
// Every task on a position or place and below it, one row each (the LSA tab's table).
export function getTaskTable(scope = {}) {
  return request(`/api/maintenance/task-table${qs(scope)}`);
}
// One task's LSA page: the task with its resources (what doing it needs), the
// failure modes it serves, and the points, channels and parts its lines can pick from.
export function getTaskLsa(id) {
  return request(`/api/maintenance/tasks/${encodeURIComponent(id)}/lsa`);
}
