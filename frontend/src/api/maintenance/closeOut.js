// What a job records as it's done: its checklist's answers, and when the asset was stopped.
import { patchJson, postJson, request } from "../core.js";

const query = (params) => {
  const q = new URLSearchParams(Object.entries(params || {}).filter(([, v]) => v));
  return q.toString() ? `?${q}` : "";
};

// The measurements a checklist line's number can be a reading of ({points: [{id, name, unit, on}]}), nearest
// first: {task_id}, or {position_id | item_id | location_id} for a new task.
export function getChecklistPoints(params) {
  return request(`/api/maintenance/checklist-points${query(params)}`);
}
// A line that asks for more than a tick: {value, note} answers it, {done: false} takes the answer back.
// Returns the work order.
export function answerWorkItem(id, index, body) {
  return postJson(`/api/maintenance/work-orders/${id}/checklist/${index}`, body);
}

// An asset's stop: {work_order_id | report_id | position_id, started, ended} or {…, hours, on}, with planned and note.
export function addStop(body) {
  return postJson("/api/maintenance/stops", body);
}
export function updateStop(id, body) {
  return patchJson(`/api/maintenance/stops/${id}`, body);
}
export function removeStop(id) {
  return request(`/api/maintenance/stops/${id}`, { method: "DELETE" });
}
// The hours a position was stopped between two days (by default the last year), with each stop.
export function getDowntime(positionId, { start = "", end = "" } = {}) {
  return request(`/api/maintenance/positions/${encodeURIComponent(positionId)}/downtime${query({ start, end })}`);
}
