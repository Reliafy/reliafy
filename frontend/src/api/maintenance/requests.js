import { postJson, qs, request } from "../core.js";
// ---- requests: a problem somebody reported, and what became of it ----------------------
// {key, words, on_id?, priority?}: `key` is this form's own, so a second send is the same request.
export function makeRequest(body) {
  return postJson("/api/maintenance/requests", body);
}
export function sendRequestPhoto(id, key, file) {
  return request(`/api/maintenance/requests/${encodeURIComponent(id)}/photos/${encodeURIComponent(key)}`, {
    method: "POST", headers: { "Content-Type": file.type || "application/octet-stream" }, body: file,
  });
}
export function listRequests(scope = {}) {
  return request(`/api/maintenance/requests${qs(scope)}`);
}
export function countNewRequests() {
  return request("/api/maintenance/requests/count");
}
export function listMyRequests() {
  return request("/api/maintenance/requests/mine");
}
// What's open on an asset or place already: {jobs, more_jobs, waiting}.
export function getAlreadyReported(onId) {
  return request(`/api/maintenance/requests/already${qs({ on_id: onId })}`);
}
export function getRequest(id) {
  return request(`/api/maintenance/requests/${encodeURIComponent(id)}`);
}
export function raiseRequestJob(id, body = {}) {
  return postJson(`/api/maintenance/requests/${encodeURIComponent(id)}/job`, body);
}
export function linkRequest(id, workOrderId) {
  return postJson(`/api/maintenance/requests/${encodeURIComponent(id)}/link`, { work_order_id: workOrderId });
}
export function declineRequest(id, reason) {
  return postJson(`/api/maintenance/requests/${encodeURIComponent(id)}/decline`, { reason });
}
export function reopenRequest(id) {
  return postJson(`/api/maintenance/requests/${encodeURIComponent(id)}/reopen`, {});
}
// What a printed label is on, and which of the reader's workspaces has it: {workspace, kind, id, ...}.
export function getScanned(id) {
  return request(`/api/maintenance/scan/${encodeURIComponent(id)}`);
}
