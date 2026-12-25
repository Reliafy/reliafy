// What a job records as it's done: its checklist's answers, when the asset was stopped, and putting its close right.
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

// What a closed job was closed with, for the form that puts it right: {can, in_the_way: [{text, work_order?}],
// answers, said, names: {id: name}}.
export function getCloseAnswers(id) {
  return request(`/api/maintenance/work-orders/${id}/close-answers`);
}
// Put a close right: {reason, on?, actions?, notes?, legal?}. Returns the work order, with corrected: {words, cancelled, left, items_retired}.
export function correctClose(id, body) {
  return postJson(`/api/maintenance/work-orders/${id}/correct-close`, body);
}
// Open a job again that was closed by mistake. Returns the work order, with reopened: {cancelled, left, items_retired}.
export function reopenWorkOrder(id, reason) {
  return postJson(`/api/maintenance/work-orders/${id}/reopen`, { reason });
}
// What a closed job left out about work required by law: [{task_id, who?, result?, number?, expires?}]. Only what's still
// blank; anything already said is put right with correctClose. Returns the work order.
export function addLegalResult(id, legal) {
  return postJson(`/api/maintenance/work-orders/${id}/legal`, { legal });
}
// What happened on a job, newest first: {rows: [{at, on, by_name, text, more: [lines]}]}.
export function getJobHistory(id) {
  return request(`/api/maintenance/work-orders/${id}/history`);
}
