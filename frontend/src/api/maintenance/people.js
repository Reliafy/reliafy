import { postJson, putJson, request } from "../core.js";

// ---- who does the work (backend/routers/maintenance/people.py) -------------------------------------
// A person is {uid} (a member of the team) or {name} (somebody outside it); the lead can be {group_id}, a group
// of the team's people.

// {team, members: [{uid, name, me, has_rate, rate?}], groups: [{id, name, people}], left, can_set_rates}: rate only for whoever runs the workspace.
export const getMaintenancePeople = () => request("/api/maintenance/people");
// {today, week_ends, late, this_week, later}: the open work orders I'm on.
export const getMyWork = () => request("/api/maintenance/my-work");
// Everything one person has goes to another (to: null, to nobody).
export const handOver = (uid, to) => postJson("/api/maintenance/people/hand-over", { uid, to });
export const setUsualRate = (uid, rate) => putJson(`/api/maintenance/people/${encodeURIComponent(uid)}/rate`, { rate });

// Who usually does a task or a package: {people, priority, raised_by, open_jobs}.
export const getUsual = (targetId) => request(`/api/maintenance/usual/${encodeURIComponent(targetId)}`);
export const setUsual = (targetId, body) => putJson(`/api/maintenance/usual/${encodeURIComponent(targetId)}`, body);

// Several open work orders at once: {changed, work_orders}.
export const assignWorkOrders = (ids, people) => postJson("/api/maintenance/work-orders/assign", { work_order_ids: ids, people });
// It's for a group I'm in, or nobody has it: I lead it now.
export const takeWorkOrder = (id) => postJson(`/api/maintenance/work-orders/${encodeURIComponent(id)}/take`, {});
export const prioritiseWorkOrders = (ids, priority) =>
  postJson("/api/maintenance/work-orders/priority", { work_order_ids: ids, priority });
export const planWorkOrders = (ids, plannedFor) =>
  postJson("/api/maintenance/work-orders/planned", { work_order_ids: ids, planned_for: plannedFor });
