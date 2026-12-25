import { request } from "./core.js";

// What changed in the active workspace over a period (#41): ``days`` (default
// 30) or ``since`` ("last_visit" or a date). Computed by the server.
// Everything Home shows, in one request: { maintenance, sections, errors }. Each
// section is what its own list endpoint answers; `errors` names the parts that
// failed (homeSummary.js turns it into Home's pieces).
// horizonDays: how far ahead the maintenance overview's "due" looks (the viewer's Horizon choice).
export function getHomeSummary(horizonDays = 30) {
  return request(horizonDays === 30 ? "/api/home/summary" : `/api/home/summary?horizon_days=${encodeURIComponent(horizonDays)}`);
}

export function getWorkspaceChanges({ days = null, since = null } = {}) {
  const q = new URLSearchParams();
  if (since) q.set("since", since);
  else if (days) q.set("days", String(days));
  const qs = q.toString();
  return request(`/api/changes${qs ? `?${qs}` : ""}`);
}
