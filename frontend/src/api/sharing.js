import { jsonBody, publicRequest, request, unlockHeaders } from "./core.js";

// ---- Direct sharing ------------------------------------------------------------

export function createShare(collection, artifactId, email) {
  return request("/api/shares", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ collection, artifact_id: artifactId, email }),
  });
}

export function listShares(collection, artifactId) {
  return request(`/api/shares?collection=${collection}&artifact_id=${artifactId}`);
}

export function revokeShare(shareId) {
  return request(`/api/shares/${shareId}`, { method: "DELETE" });
}

// ---- Public share links -----------------------------------------------------

// A new link (an artifact can have several). ``options``: { label,
// expires_in_days, password, generate_password }. A generated passphrase
// comes back once, as ``passphrase``.
export function createPublicLink(collection, artifactId, options = {}) {
  return request("/api/public-links", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ collection, artifact_id: artifactId, ...options }),
  });
}

// Every live link to an artifact, newest first: { links: [...] }.
export function listPublicLinks(collection, artifactId) {
  const q = new URLSearchParams({ collection, artifact_id: artifactId });
  return request(`/api/public-links?${q}`);
}

// Every live link the user has made, newest first: { links: [...] } (Reports).
export function listAllPublicLinks() {
  return request("/api/public-links");
}

// Relabel, or set / rotate / remove the password: { label } |
// { password } | { generate_password: true } | { remove_password: true }.
export function updatePublicLink(token, changes) {
  return request(`/api/public-links/${encodeURIComponent(token)}`, {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(changes),
  });
}

export function revokePublicLink(token) {
  return request(`/api/public-links/${encodeURIComponent(token)}`, { method: "DELETE" });
}

// ---- Reports (#30): several items on one share page ---------------------------
// A report is published with a public link (collection "reports").
export const listReports = () => request("/api/reports");
export const listReportItems = () => request("/api/reports/items");
export const createReport = (report) => request("/api/reports", jsonBody("POST", report));
export const updateReport = (id, report) =>
  request(`/api/reports/${encodeURIComponent(id)}`, jsonBody("PUT", report));
export const deleteReport = (id) => request(`/api/reports/${encodeURIComponent(id)}`, { method: "DELETE" });
// The report as readers see it (each section as its share page shows it), for Reports' View.
export const viewReport = (id) => request(`/api/reports/${encodeURIComponent(id)}/view`);
// Its issues: numbered copies of the page as it read the day each was made. The list answers
// { issues, changed: { number, changes }, can_issue, pro_needed, can_delete, delete_blocked }.
const issuesPath = (reportId, issueId) =>
  `/api/reports/${encodeURIComponent(reportId)}/issues${issueId ? `/${encodeURIComponent(issueId)}` : ""}`;
export const listReportIssues = (reportId) => request(issuesPath(reportId));
export const issueReport = (reportId, note) => request(issuesPath(reportId), jsonBody("POST", { note }));
export const viewReportIssue = (reportId, issueId) => request(issuesPath(reportId, issueId));
// The issues that keep a copy of an item, before it's deleted: { issues: [{ report_id, title, number }] }.
export const listIssuesHolding = (collection, id) =>
  request(`/api/reports/issues/holding?${new URLSearchParams({ collection, artifact_id: id })}`);
export const deleteReportIssue = (reportId, issueId) => request(issuesPath(reportId, issueId), { method: "DELETE" });
// The assistant words the items' stored figures; nothing is saved (#41).
export const draftReportNotes = (title, sections) =>
  request("/api/reports/draft", jsonBody("POST", { title, sections }));

// Unauthenticated: resolve a public link to its artifact payload. A
// protected link without a valid unlock token rejects with status 401 and
// ``passwordRequired`` set.
export async function getPublicArtifact(token, unlock) {
  try {
    return await publicRequest(`/api/public/${encodeURIComponent(token)}`, { headers: unlockHeaders(unlock) });
  } catch (err) {
    if (err.status === 401) err.passwordRequired = true;
    throw err;
  }
}

// Trade a protected link's password for an unlock token:
// { unlock_token, expires_at }.
export function unlockPublicLink(token, password) {
  return publicRequest(`/api/public/${encodeURIComponent(token)}/unlock`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ password }),
  });
}
