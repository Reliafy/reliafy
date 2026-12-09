// Dates as people read them: day first, a 24-hour clock, and the same text
// whatever language the browser is set to ("1 Nov 2026", never "Nov 1, 2026";
// "14:05", never "2:05 PM"). Every date on a page is written here:
// dates.test.js fails on a locale call anywhere else. Dates for machines
// (exports, file names, `datetime` attributes, feeds) stay ISO and don't come
// through here.
//
// A day on its own ("2026-11-01"), or a clock time with no zone
// ("2026-11-01T14:05"), is shown as written, so it never moves with the
// viewer's time zone. Anything else (a timestamp, a Date) is an instant,
// shown on the workspace's clock (its time zone, from Settings or Team
// settings; UTC when it has none, as the server works out days), or in UTC
// with `utc`. Never the viewer's device zone: a reading taken at 00:00 on
// 1 Dec in Brisbane is 1 Dec, wherever it's looked at from (#969). A value
// that isn't a date gives "": the caller chooses what stands in for it.
//
// Don't cut a timestamp to its first ten characters to get its day: that's
// the UTC day. dayOf() gives the day on the workspace's clock, and
// formatDay() shows it.

import { partsIn, workspaceTimeZone } from "./workspaceDate.js";

export const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
const LONG_MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September",
  "October", "November", "December"];
const WEEKDAYS = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"];

const DAY_ONLY = /^(\d{4})-(\d{2})-(\d{2})$/;
// A clock time with no zone ("2026-12-01T09:30", "2026-12-01 09:30:00"): a
// time on a clock already chosen (a reading's `when`, a plan's moments), shown
// as written.
const WALL_CLOCK = /^(\d{4})-(\d{2})-(\d{2})[T ](\d{2}):(\d{2})(?::\d{2}(?:\.\d+)?)?$/;
const pad = (n) => String(n).padStart(2, "0");

function parts(value, utc) {
  if (value == null || value === "") return null;
  const text = typeof value === "string" ? value.trim() : null;
  const day = text != null ? DAY_ONLY.exec(text) || WALL_CLOCK.exec(text) : null;
  const d = day ? new Date(Date.UTC(Number(day[1]), Number(day[2]) - 1, Number(day[3]), Number(day[4] || 0), Number(day[5] || 0)))
    : value instanceof Date ? value : new Date(value);
  if (Number.isNaN(d.getTime())) return null;
  // "2026-02-31" isn't a day (the Date would roll it into March).
  if (day && (d.getUTCMonth() !== Number(day[2]) - 1 || d.getUTCHours() !== Number(day[4] || 0))) return null;
  return utc || day
    ? { year: d.getUTCFullYear(), month: d.getUTCMonth(), day: d.getUTCDate(), weekday: d.getUTCDay(),
        hour: d.getUTCHours(), minute: d.getUTCMinutes() }
    : partsIn(workspaceTimeZone(), d);
}

const dayWords = (p, { weekday = false, year = true, long = false } = {}) =>
  [weekday ? WEEKDAYS[p.weekday] : null, p.day, (long ? LONG_MONTHS : MONTHS)[p.month], year ? p.year : null]
    .filter((x) => x != null).join(" ");

// "1 Nov 2026". `weekday`: "Sun 1 Nov 2026"; `year: false`: "1 Nov";
// `long` (prose: an article's date): "1 November 2026".
export function formatDate(value, { utc = false, ...how } = {}) {
  const p = parts(value, utc);
  return p ? dayWords(p, how) : "";
}

// "1 Nov 2026, 14:05" (`year: false`: "1 Nov, 14:05").
export function formatDateTime(value, { utc = false, ...how } = {}) {
  const p = parts(value, utc);
  return p ? `${dayWords(p, how)}, ${pad(p.hour)}:${pad(p.minute)}` : "";
}

// "Nov 2026": a month, or a date known only to the month.
export function formatMonth(value, { utc = false } = {}) {
  const p = parts(value, utc);
  return p ? `${MONTHS[p.month]} ${p.year}` : "";
}

// The calendar day ("2026-12-01") a value falls on. A day is itself. A
// timestamp written without a zone ("2026-12-01 10:14", as the server gives a
// reading's `when`) is already on the workspace's clock: its own day. An
// instant (ends in Z or an offset; a Date; epoch ms) is its day on the
// workspace's clock (`utc`: in UTC). "" for what isn't a date.
const HAS_ZONE = /([zZ]|[+-]\d{2}:?\d{2})$/;
const LEADING_DAY = /^(\d{4}-\d{2}-\d{2})(?:[T ]|$)/;
export function dayOf(value, { utc = false } = {}) {
  if (value == null || value === "") return "";
  if (typeof value === "string" && !HAS_ZONE.test(value.trim())) {
    const m = LEADING_DAY.exec(value.trim());
    return m && parts(m[1], true) ? m[1] : "";
  }
  const p = parts(value, utc);
  return p ? `${p.year}-${pad(p.month + 1)}-${pad(p.day)}` : "";
}

// The day a value falls on (dayOf), shown: "1 Dec 2026" (formatDate's options).
export function formatDay(value, how = {}) {
  const day = dayOf(value, how);
  return day ? formatDate(day, how) : "";
}

// A day for a line of text: "20 Oct 2026" (formatDay). Nothing set (null, "",
// 0) gives ""; a value that is set but isn't a date is shown as it came,
// never dropped.
export function dayText(iso) {
  if (!iso) return "";
  return formatDay(iso) || String(iso);
}
