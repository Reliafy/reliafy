import { patchJson, postJson, putJson, request } from "../core.js";

export function setWorkStatus(id, status, note = "") {
  return postJson(`/api/maintenance/work-orders/${id}/status`, { status, note });
}
export function logLabour(id, body) {
  return postJson(`/api/maintenance/work-orders/${id}/labour`, body);
}
export function addPartUsed(id, body) {
  return postJson(`/api/maintenance/work-orders/${id}/parts`, body);
}
export function addWorkCost(id, body) {
  return postJson(`/api/maintenance/work-orders/${id}/costs`, body);
}
export function checkWorkItem(id, index, done) {
  return postJson(`/api/maintenance/work-orders/${id}/checklist/${index}`, { done });
}
// A work package's work order line answered during the visit, saved at once:
// {state: todo | done | not_done (reason) | problem (finding)}. Returns the work order.
export function markWorkOrderLine(id, taskId, body) {
  return putJson(`/api/maintenance/work-orders/${id}/lines/${encodeURIComponent(taskId)}`, body);
}
// The repair job one finding of a closed work order still needs (key: from its follow_ups). Raised
// once: asked again, the job already raised, with already_raised and a message.
export function raiseFollowUp(id, key) {
  return postJson(`/api/maintenance/work-orders/${id}/follow-ups`, { key });
}
export function removeWorkEntry(id) {
  return postJson(`/api/maintenance/work-entries/${id}/remove`, {});
}

export function addConditionPoint(positionId, body) {
  return postJson(`/api/maintenance/positions/${positionId}/condition-points`, body);
}
export function recordCondition(pointId, value, on) {
  return postJson(`/api/maintenance/condition-points/${pointId}/readings`, { value, on });
}

export function listMaintenanceParts({ itemClassId, manufacturerId } = {}) {
  const q = new URLSearchParams();
  if (itemClassId) q.set("item_class_id", itemClassId);
  if (manufacturerId) q.set("manufacturer_id", manufacturerId);
  const qs = q.toString();
  return request(`/api/maintenance/parts${qs ? `?${qs}` : ""}`);
}
export function createMaintenancePart(body) {
  return postJson("/api/maintenance/parts", body);
}
export function adjustMaintenanceStock(partId, body) {
  return postJson(`/api/maintenance/parts/${partId}/stock`, body);
}
export function setMaintenanceReorder(partId, body) {
  return postJson(`/api/maintenance/parts/${partId}/reorder-point`, body);
}
// A position's parts list (its bill of materials), and where the spares fall short.
export function getPositionParts(positionId) {
  return request(`/api/maintenance/positions/${positionId}/parts`);
}
export function addPositionPart(positionId, body) {
  return postJson(`/api/maintenance/positions/${positionId}/parts`, body);
}
export function updatePositionPart(listingId, body) {
  return patchJson(`/api/maintenance/position-parts/${listingId}`, body);
}
export function removePositionPart(listingId) {
  return request(`/api/maintenance/position-parts/${listingId}`, { method: "DELETE" });
}
export function getSparesCover(includeUnlisted = false) {
  return request(`/api/maintenance/spares?include_unlisted=${includeUnlisted ? "true" : "false"}`);
}
