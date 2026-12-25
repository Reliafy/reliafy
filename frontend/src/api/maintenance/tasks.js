import { postJson, request, sendJson } from "../core.js";
// Optimise… on a task (backend/maintenance/task_optimise.py): how often to do it, for each failure
// mode it prevents, from that mode's life model. body: failure_mode_id, model_type + model_id, the
// costs, pf_interval (+ pf_unit, act_time), target_unavailability. Reads only.
// A supporting task's impact fitted from its history (support_fit.py): k with its 90% two-sided range, or
// why it can't be estimated; `use` is what to save as its support. Reads only.
export function getSupportFit(taskId) {
  return request(`/api/maintenance/tasks/${encodeURIComponent(taskId)}/support-fit`);
}
export function optimiseTask(taskId, body = {}) {
  return postJson(`/api/maintenance/tasks/${encodeURIComponent(taskId)}/optimise`, body);
}
// What the task is worth against not doing it, over months from today (task_value.py; reads only).
export function taskValue(taskId, body = {}) {
  return postJson(`/api/maintenance/tasks/${encodeURIComponent(taskId)}/value`, body);
}
// A package's layered visits: a task every visit, one every k-th; the pattern now and the best (reads only).
export function packageLayered(packageId, { light = null, deep = null } = {}) {
  const q = new URLSearchParams();
  if (light) q.set("light_task_id", light);
  if (deep) q.set("deep_task_id", deep);
  const tail = q.toString() ? `?${q}` : "";
  return request(`/api/maintenance/packages/${encodeURIComponent(packageId)}/layered${tail}`);
}
// Its "Use every N": the task's interval, the analysis saved as the mode's evidence, a line in its notes.
export function applyTaskOptimise(taskId, body = {}) {
  return postJson(`/api/maintenance/tasks/${encodeURIComponent(taskId)}/optimise/use`, body);
}
// The next dates a "how often" gives, worked out on the server by RePyability (nothing saved): body
// {rule, start?, after?, also?, count?, position_id?} (howOften.js previewFor builds it).
export function scheduleDates(body) {
  return postJson("/api/maintenance/schedule/dates", body);
}
// What a task's interval rests on ({rests_on: [{mode, model, analysis, use, moved}]}).
export function getTaskIntervalBasis(taskId) {
  return request(`/api/maintenance/tasks/${encodeURIComponent(taskId)}/interval-basis`);
}
// The tasks whose interval Optimise rests on each model ({tasks: {model id: [...]}}).
export function getModelTasks(ids) {
  return request(`/api/maintenance/model-tasks?model_ids=${encodeURIComponent(ids.join(","))}`);
}
// The workspace's hourly rates by trade ({rates: [{trade, rate, tasks}]}): they price each task's labour.
export function listTradeRates() {
  return request("/api/maintenance/trade-rates");
}
export function setTradeRate(trade, rate) {
  return sendJson("PUT")("/api/maintenance/trade-rates", { trade, rate });
}
// What changes to tasks touch, before they're made (task_impact.py; reads only): each a task's ({task_id,
// interval, …}), an RCM decision's ({failure_mode_id, consequence, decision}) or a proposal's ({proposal_id}).
export function planImpact(changes, months = 12) {
  return postJson("/api/maintenance/plan/impact", { changes, months });
}
// The follow-up to a change: how the task sits in its package ({do: "every_nth", every_nth}, …) and the
// open work orders to take its line off.
export function settleTask(taskId, body) {
  return postJson(`/api/maintenance/tasks/${encodeURIComponent(taskId)}/settle`, body);
}
export function getFailureModeTasks(id) {
  return request(`/api/maintenance/failure-modes/${id}/tasks`);
}
// Another task for the failure mode: {name, interval, unit, outcome?, instructions?}.
export function addFailureModeTask(id, body) {
  return postJson(`/api/maintenance/failure-modes/${id}/tasks`, body);
}
// The task also prevents that failure mode (its other links stay); and the reverse.
export function linkTaskFailureMode(taskId, modeId) {
  return postJson(`/api/maintenance/tasks/${taskId}/failure-modes/${modeId}`);
}
export function unlinkTaskFailureMode(taskId, modeId) {
  return sendJson("DELETE")(`/api/maintenance/tasks/${taskId}/failure-modes/${modeId}`);
}
export function addPastFitment(positionId, body) {
  return postJson(`/api/maintenance/positions/${positionId}/past-fitments`, body);
}
export function retireMaintenanceTask(id, reason) {
  return postJson(`/api/maintenance/tasks/${id}/retire`, { reason });
}
export function retireMaintenancePosition(id, reason) {
  return postJson(`/api/maintenance/positions/${id}/retire`, { reason });
}
