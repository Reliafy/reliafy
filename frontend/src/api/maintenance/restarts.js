import { postJson, request } from "../core.js";

// Restarts (Reliafy Maintenance): what finishing a task restarts, a restart by hand, what closing
// a job would move, and a counter's meter replaced.

// What finishing a task restarts, what could be listed, what its dates count from and its history.
export function getTaskRestarts(id) {
  return request(`/api/maintenance/tasks/${encodeURIComponent(id)}/restarts`);
}
// {links: [{kind: "task"|"package", id}], everything, on_problem, on_not_done}
export function setTaskRestarts(id, body) {
  return postJson(`/api/maintenance/tasks/${encodeURIComponent(id)}/restarts`, body, { method: "PUT" });
}
// A task, a package or everything on a position, from a day or a reading; dry_run shows what would move.
export function restartSchedule(body) {
  return postJson("/api/maintenance/restarts", body);
}
// What closing a work order with this body would restart: nothing is saved.
export function previewClose(id, body) {
  return postJson(`/api/maintenance/work-orders/${encodeURIComponent(id)}/close/preview`, body);
}
const meterPath = (id) => `/api/maintenance/points/${encodeURIComponent(id)}/meter-replaced`;
export function recordMeterReplaced(id, body) {
  return postJson(meterPath(id), body);
}
export function correctMeterReplaced(id, body) {
  return postJson(meterPath(id), body, { method: "PATCH" });
}
export function undoMeterReplaced(id, reason) {
  return postJson(`${meterPath(id)}/undo`, { reason });
}
