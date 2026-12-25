import { authedFetch, patchJson, postJson, request, sendJson } from "../core.js";
// Delete… in a tree: a position, location or item with everything below it
// (retire with cascade: never refused, its history kept). The preview counts
// what would go and writes nothing; restoreTree undoes the latest delete.
const TREE_PATHS = { position: "positions", location: "locations", item: "items" };
export function deleteTreePreview(kind, id) {
  return postJson(`/api/maintenance/${TREE_PATHS[kind]}/${id}/retire`, { cascade: true, dry_run: true });
}
export function deleteTree(kind, id, reason = "") {
  return postJson(`/api/maintenance/${TREE_PATHS[kind]}/${id}/retire`, { cascade: true, reason });
}
export function restoreTree(kind, id) {
  return postJson(`/api/maintenance/${TREE_PATHS[kind]}/${id}/restore`, { cascade: true });
}
// A row of a position's RCM (a function, performance standard, functional
// failure or failure mode) deleted with everything under it: deleteRcmPreview
// counts what would go and writes nothing; restoreRcm undoes the latest delete.
const RCM_PATHS = { function: "functions", standard: "standards", functional_failure: "functional-failures", failure_mode: "failure-modes" };
export function deleteRcmPreview(kind, id) {
  return sendJson("DELETE")(`/api/maintenance/${RCM_PATHS[kind]}/${id}?cascade=true&dry_run=true`);
}
export function deleteRcm(kind, id) {
  return sendJson("DELETE")(`/api/maintenance/${RCM_PATHS[kind]}/${id}?cascade=true`);
}
export function restoreRcm(id) {
  return postJson(`/api/maintenance/rcm/${id}/restore`, {});
}
export function getMaintenanceLocation(id) {
  return request(`/api/maintenance/locations/${id}`);
}
export function updateMaintenanceLocation(id, body) {
  return patchJson(`/api/maintenance/locations/${id}`, body);
}
export function getPositionClasses() {
  return request("/api/maintenance/classes");
}
// unit: days (lives on the calendar, the default) or a counter's unit (hours, km) for lives by use.
export function getClassLifeData(positionClass, unit) {
  const q = new URLSearchParams({ position_class: positionClass });
  if (unit && unit !== "days") q.set("unit", unit);
  return request(`/api/maintenance/classes/life-data?${q}`);
}

export function addMaintenanceMeter(positionId, name, unit) {
  return postJson(`/api/maintenance/positions/${positionId}/meters`, { name, unit });
}
export function recordMaintenanceReading(meterId, value, on) {
  return postJson(`/api/maintenance/meters/${meterId}/readings`, { value, on });
}
export function getMaintenanceSettings() {
  return request("/api/maintenance/settings");
}
export function setMaintenanceSettings(body) {
  return patchJson("/api/maintenance/settings", body);
}

// Document links (http(s) only) on an item or position (target_id) or a class (position_class).
export function addMaintenanceDocument(body) {
  return postJson("/api/maintenance/documents", body);
}
export function removeMaintenanceDocument(id) {
  return request(`/api/maintenance/documents/${id}`, { method: "DELETE" });
}

// PDFs kept in the workspace, on the same targets as links: the request body is
// the file. Reading one needs the session, so the viewer shows it from a blob.
export function uploadMaintenanceDocument(target, file, { title = "", kind = "other" } = {}) {
  const q = new URLSearchParams({ ...target, title, kind, filename: file.name || "document.pdf" });
  return request(`/api/maintenance/documents/upload?${q}`, {
    method: "POST",
    headers: { "Content-Type": "application/pdf" },
    body: file,
  });
}
export async function getMaintenanceDocumentBlob(id) {
  const res = await authedFetch(`/api/maintenance/documents/${id}/file`);
  if (!res.ok) {
    throw new Error(res.status === 404 ? "This PDF isn't there any more. Refresh the page."
      : `The PDF didn't load (${res.status}). Try again.`);
  }
  const blob = await res.blob();
  return blob.type === "application/pdf" ? blob : new Blob([blob], { type: "application/pdf" });
}
export function setClassReplacementCost(positionClass, replacementCost) {
  return request("/api/maintenance/classes/replacement-cost", {
    method: "PUT", headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ position_class: positionClass, replacement_cost: replacementCost }),
  });
}

export function getPositionClass(name) {
  return request(`/api/maintenance/classes/one?position_class=${encodeURIComponent(name)}`);
}
export function setClassCosts(body) {
  return request("/api/maintenance/classes/costs", {
    method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body),
  });
}
// unit: days or a counter's unit; left out, a refit keeps the class's unit.
export function fitClassModel(positionClass, distribution = "weibull", unit) {
  return postJson("/api/maintenance/classes/fit", { position_class: positionClass, distribution, ...(unit ? { unit } : {}) });
}
export function decideProposal(id, accept, note = "") {
  return postJson(`/api/maintenance/proposals/${id}/${accept ? "accept" : "reject"}`, { note });
}

export function connectPositions(body) {
  return postJson("/api/maintenance/interfaces", body);
}
export function disconnectPositions(id) {
  return postJson(`/api/maintenance/interfaces/${id}/remove`, {});
}
export function createRedundancyGroup(body) {
  return postJson("/api/maintenance/groups", body);
}
export function setGroupDuty(groupId, positionId) {
  return postJson(`/api/maintenance/groups/${groupId}/duty`, { position_id: positionId });
}
export function retireRedundancyGroup(groupId) {
  return postJson(`/api/maintenance/groups/${groupId}/retire`, {});
}
// Rename a redundancy set, change k, mode or standby, add / remove members, or how a standby one
// takes over ({start_probability, dormancy}: "" clears one).
export function updateRedundancyGroup(groupId, body) {
  return patchJson(`/api/maintenance/groups/${groupId}`, body);
}
// The positions inside one and the redundancy sets among them (the Explorer's Redundancy pane).
export function getRedundancyInside(positionId) {
  return request(`/api/maintenance/positions/${positionId}/redundancy`);
}
export function getPositionImpact(id) {
  return request(`/api/maintenance/positions/${id}/impact`);
}
// body: {check: true} for what to ask first ({ask}); {arrangements} with the answers.
// ``signal``: lets the caller give up (ProductSummary's "Making…" times out).
export function generatePositionRbd(id, body = {}, { signal } = {}) {
  return request(`/api/maintenance/positions/${id}/rbd`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body || {}),
    ...(signal ? { signal } : {}),
  });
}
