import { patchJson, postJson, qs, request } from "../core.js";

// Jobs on paper, copied, and linked to each other; and the Orders page's saved views.
const BASE = "/api/maintenance/work-orders";

// {today, sheets, more, visits}: {ids: "a,b"}, or {start, end, on, trade, person, priority, late}.
export function getJobSheets(asked) {
  return request(`${BASE}/sheets${qs(asked)}`);
}
// {title?, due?, planned_for?, notes?}. Returns the new work order.
export function copyWorkOrder(id, body) {
  return postJson(`${BASE}/${id}/copy`, body);
}
// how: waits_for | same_cause | repair_from. Returns the work order.
export function linkWorkOrders(id, otherId, how) {
  return postJson(`${BASE}/${id}/links`, { other_id: otherId, how });
}
export function unlinkWorkOrders(id, otherId, how) {
  return request(`${BASE}/${id}/links/${otherId}${qs({ how })}`, { method: "DELETE" });
}
// {views: [{id, name, tab, filters, everyone}]}: each change answers with them, and save with `id` too.
export function listOrderViews() {
  return request(`${BASE}/views`);
}
export function saveOrderView(body, id = null) {
  return id ? patchJson(`${BASE}/views/${id}`, body) : postJson(`${BASE}/views`, body);
}
export function removeOrderView(id) {
  return request(`${BASE}/views/${id}`, { method: "DELETE" });
}
// What failed on a closed job: {action_id?, position_id?, failure_mode_id? | failure_mode_text?, reason?}. Returns the work order.
export function sayWhatFailed(id, body) {
  return postJson(`${BASE}/${id}/what-failed`, body);
}
