import { postJson, putJson, qs, request } from "../core.js";

// The next visit of a task or a work package: putting it off, skipping it, how early its job is raised,
// the working days it's moved by, and what its date does when equipment comes back into service.

const visit = (id) => `/api/maintenance/visits/${encodeURIComponent(id)}`;

// A task's, a package's or an open job's next visit (its id): {can, why, original_due, due, deferrals, …}.
export function getVisit(id) {
  return request(visit(id));
}
// Put it off: {to: a date} or {to_reading}, with reason; legal_ok when a law requires a task on it.
export function deferVisit(id, body) {
  return postJson(`${visit(id)}/defer`, body);
}
export function skipVisit(id, body) {
  return postJson(`${visit(id)}/skip`, body);
}
// Take back the last deferral or skip.
export function putVisitBack(id) {
  return postJson(`${visit(id)}/put-back`, {});
}
// {notice_days, non_working}: how early its job is raised, and where a visit on a non-working day goes.
export function setVisitSettings(id, body) {
  return putJson(`${visit(id)}/settings`, body);
}
// The working days and holidays of the workspace, or of a place (its own, or those it takes).
export function getWorkingDays(locationId = null) {
  return request(`/api/maintenance/working-days${qs({ location_id: locationId })}`);
}
export function setWorkingDays(body) {
  return putJson("/api/maintenance/working-days", body);
}
// What bringing a position (or an item) back into service would do to each task's date.
export function getServiceReturn(id, kind = "positions") {
  return request(`/api/maintenance/${kind}/${encodeURIComponent(id)}/service-return`);
}
