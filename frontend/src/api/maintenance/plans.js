import { postJson, qs, request, sendJson } from "../core.js";

// Maintenance plans (views/MaintenancePlans.jsx): the plan of an asset or place, its record and versions,
// and drafts of changes to it.
const one = (id) => `/api/maintenance/plans/${encodeURIComponent(id)}`;
const draftUrl = (id) => `/api/maintenance/plan-drafts/${encodeURIComponent(id)}`;

// Every plan record: {plans, can_edit}.
export function listPlans() {
  return request("/api/maintenance/plans");
}
// The plan of a position or location (or a plan's own id), with or without a record.
export function getPlanOn(id) {
  return request(`/api/maintenance/plans/on/${encodeURIComponent(id)}`);
}
// {subject_id, name?, owner?, reason?, review_every?, review_unit?, next_review?}
export function createPlan(body) {
  return postJson("/api/maintenance/plans", body);
}
// The same fields, with reviewed: true for "reviewed today".
export function updatePlan(id, body) {
  return sendJson("PATCH")(one(id), body);
}
export function retirePlan(id, reason = "") {
  return postJson(`${one(id)}/retire`, { reason });
}
export function markPlanVersion(id, note = "") {
  return postJson(`${one(id)}/versions`, { note });
}
// What changed from one version to another, or to the plan as it is. wording: the words of instructions,
// steps and needs too (slower: each version is rebuilt from the log).
export function comparePlan(id, version, withVersion = "now", wording = false) {
  return request(`${one(id)}/compare${qs({ version, with_version: withVersion, ...(wording ? { wording: 1 } : {}) })}`);
}

export function listPlanDrafts({ status, planId } = {}) {
  return request(`/api/maintenance/plan-drafts${qs({ status, plan_id: planId })}`);
}
export function getPlanDraft(id) {
  return request(draftUrl(id));
}
// {title, changes?: [{do, args, ref?}], plan_id?, reason?}
export function openPlanDraft(body) {
  return postJson("/api/maintenance/plan-drafts", body);
}
// {title?, reason?, changes? (the whole list), jobs?: {work order id: "update" | "leave"}}
export function editPlanDraft(id, body) {
  return sendJson("PATCH")(draftUrl(id), body);
}
// What issuing it would do. take: also takes the plan as it is now as the draft's starting point, so
// what somebody else changed no longer holds it up (only for those who may change it).
export function previewPlanDraft(id, take = false) {
  return take ? postJson(`${draftUrl(id)}/preview`, {}) : request(`${draftUrl(id)}/preview`);
}
export function issuePlanDraft(id, note = "") {
  return postJson(`${draftUrl(id)}/issue`, { note });
}
export function withdrawPlanDraft(id, note = "") {
  return postJson(`${draftUrl(id)}/withdraw`, { note });
}
