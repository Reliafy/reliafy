import { putJson, qs, request } from "../core.js";

// The calendar (views/MaintenanceCalendar.jsx): the open jobs and coming visits by day, and the hours each
// week needs. `narrow`: {on, trade, person, priority}, the filters in maintenanceCalendar.js.
const BASE = "/api/maintenance/calendar";

// {days, late, no_date, trades, people, priorities, today, until}. visits false: the jobs alone, which is quick however large the plan.
export function getCalendar({ start, end, perDay, visits = true, ...narrow }) {
  return request(`${BASE}${qs({ start, end, per_day: perDay, ...(visits ? {} : { visits: false }), ...narrow })}`);
}
export function getWorkAhead({ weeks, ...narrow } = {}) {
  return request(`${BASE}/work-ahead${qs({ weeks, ...narrow })}`);
}
// {trade: hours a week, or null to clear it}.
export function setTradeHours(hours) {
  return putJson(`${BASE}/hours`, { hours });
}
