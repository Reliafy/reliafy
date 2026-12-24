import { patchJson, postJson, putJson, request } from "../core.js";

export function getMaintenanceItem(id) {
  return request(`/api/maintenance/items/${id}`);
}
export function updateMaintenanceItem(id, body) {
  return patchJson(`/api/maintenance/items/${id}`, body);
}
export function moveMaintenanceItem(id, positionId, on) {
  return postJson(`/api/maintenance/items/${id}/move`, { position_id: positionId, on });
}
export function voidMaintenanceFitment(id, reason) {
  return postJson(`/api/maintenance/fitments/${id}/void`, { reason });
}
export function correctMaintenanceFitment(id, body) {
  return patchJson(`/api/maintenance/fitments/${id}`, body);
}
export function updateWorkOrder(id, body) {
  return patchJson(`/api/maintenance/work-orders/${id}`, body);
}
export function cancelWorkOrder(id, reason) {
  return postJson(`/api/maintenance/work-orders/${id}/cancel`, { reason });
}
export function updateMaintenanceTask(id, body) {
  return patchJson(`/api/maintenance/tasks/${id}`, body);
}
// The same task (by name) on identical positions, with their intervals ({task, twins}).
export function getTaskTwins(id) {
  return request(`/api/maintenance/tasks/${encodeURIComponent(id)}/twins`);
}
// The condition points a task's trigger can watch ({points: [{id, name, unit,
// alarm_above, alarm_below, on: {id, name}}]}), nearest first.
export function getTaskTriggerPoints(id) {
  return request(`/api/maintenance/tasks/${encodeURIComponent(id)}/trigger-points`);
}
// Something that happened at a position ({event_type, note, when}): the tasks
// there, or inside it, triggered by that event raise their work orders.
// Returns {event, work_orders_raised: [{id, number, title, task}]}.
export function logPositionEvent(positionId, body) {
  return postJson(`/api/maintenance/positions/${encodeURIComponent(positionId)}/events`, body);
}
// What a task by use counts and what it could count instead ({measurement,
// choices, last_done_reading, ...}); positionId: at a position it would move to.
export function getTaskMeasurement(id, positionId = null) {
  return request(`/api/maintenance/tasks/${id}/measurement${positionId ? `?position_id=${encodeURIComponent(positionId)}` : ""}`);
}
// Whether an interval in `unit` on a position would have nothing to count it: {position, unit, needs_counter,
// by_date}. taskId: the task it's being set on, whose second limit by the calendar (by_date) still dates it.
export function getCounterNeed(positionId, unit, taskId = null) {
  return request(`/api/maintenance/positions/${positionId}/counter-need?unit=${encodeURIComponent(unit)}${taskId ? `&task_id=${encodeURIComponent(taskId)}` : ""}`);
}
export function createMaintenanceTask(positionId, body) {
  return postJson(`/api/maintenance/positions/${positionId}/tasks`, body);
}
// A task on a subject: { kind: "position" | "item" | "location", id }.
export function createSubjectTask(subject, body) {
  return postJson(`/api/maintenance/${subject.kind}s/${subject.id}/tasks`, body);
}
export function addFailureMode(positionId, body) {
  return postJson(`/api/maintenance/positions/${positionId}/failure-modes`, body);
}
export function updateFailureMode(id, body) {
  return patchJson(`/api/maintenance/failure-modes/${id}`, body);
}
// What one failure of the mode costs: its own figures, its class's and those in force (failure_costs.py).
export function getFailureModeCosts(id) {
  return request(`/api/maintenance/failure-modes/${id}/costs`);
}
// A failure mode's response (responses.py): kind "failure" (if it fails anyway, its corrective response) or
// "found" (if an inspection finds it, its follow-on): {name?, labour?, cost?, spares?}.
export function setModeResponse(id, kind, body) {
  return putJson(`/api/maintenance/failure-modes/${id}/response/${kind}`, body);
}
export function clearModeResponse(id, kind) {
  return request(`/api/maintenance/failure-modes/${id}/response/${kind}`, { method: "DELETE" });
}
export function mergeFailureMode(id, intoId) {
  return postJson(`/api/maintenance/failure-modes/${id}/merge`, { into_id: intoId });
}
