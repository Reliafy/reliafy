// Maintenance › Calendar (views/MaintenanceCalendar.jsx): which days a view shows, what an entry says, where
// it can be moved, and the hours each week needs. The dates themselves are the server's
// (backend/maintenance/work_calendar.py). Pure functions, tested in maintenanceCalendar.test.js.
import { explorerPath } from "./assetTree.js";
import { formatDate } from "./dates.js";
import { formatCount, formatDecimals } from "./format.js";
import { CALENDAR_PATH, LEGAL_MARK, packagePath, workOrderPath } from "./maintenanceOrders.js";
import { PRIORITY_FILTER, leadText, personFilter, priorityOf } from "./maintenancePeople.js";
import { subjectPath } from "./maintenanceSubjects.js";
import { shortPartsText } from "./stores.js";

export { CALENDAR_PATH };
export const TABS = [{ id: "calendar", label: "Calendar" }, { id: "ahead", label: "Work ahead" }];
export const VIEWS = [{ value: "month", label: "Month" }, { value: "week", label: "Week" }];
export const WEEKDAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];

// How many a day lists before "3 more", and how many the strips above the days do.
export const PER_DAY = { month: 4, week: 12, list: 6 };
export const PER_STRIP = 6;
export const WEEKS_AHEAD = [12, 26, 52];

const DAY = 86400000;
const stamp = (iso) => Date.parse(`${iso}T00:00:00Z`);
export const plusDays = (iso, n) => new Date(stamp(iso) + n * DAY).toISOString().slice(0, 10);
const mondayOf = (iso) => plusDays(iso, -((new Date(stamp(iso)).getUTCDay() + 6) % 7));
const isDay = (text) => /^\d{4}-\d{2}-\d{2}$/.test(text || "") && !Number.isNaN(stamp(text)) && plusDays(text, 0) === text;
const plural = (n, one, many = `${one}s`) => `${formatCount(n)} ${n === 1 ? one : many}`;

// ---- what's asked for --------------------------------------------------------------------------------

// The filters, in the order the bar shows them: the one place a new one goes. Each is a key of the page's
// address, of the API's question and, with the choices the page has loaded, a drop-down.
//   choices({subjects, trades, people, priorities, team}, chosen) → [{value, label}], the "everything" choice first
export const FILTERS = [
  { key: "on", label: "Asset or place", searchable: true,
    choices: ({ subjects = [] }) => (subjects.length ? [{ value: "", label: "Every asset and place" }, ...subjects] : []) },
  { key: "trade", label: "Trade",
    choices: ({ trades = [] }) => (trades.length ? [{ value: "", label: "Every trade" }, ...trades.map((t) => ({ value: t, label: t }))] : []) },
  // As the Orders list has them, and like it only where some work is somebody's, or has a priority.
  { key: "person", label: "Assigned to",
    choices: ({ people = [], team }, chosen) => (people.length || chosen ? personFilter([{ people }], team, chosen) : []) },
  { key: "priority", label: "Priority", choices: ({ priorities = [] }, chosen) => (priorities.length || chosen ? PRIORITY_FILTER : []) },
];

// The page's address, read: {tab, view, day (any day in what's shown), narrow: {on, trade, person, priority}}. Never a day that
// has gone: what's still to do from one is late, and what's done is on the Orders page.
export function readCalendar(params, today) {
  const day = params.get("day");
  return {
    tab: params.get("tab") === "ahead" ? "ahead" : "calendar",
    view: params.get("view") === "week" ? "week" : "month",
    day: isDay(day) && day > today ? day : today,
    narrow: Object.fromEntries(FILTERS.map((f) => [f.key, params.get(f.key) || ""])),
  };
}

// The first and last day a view shows: a month in whole weeks (on a phone, as a list, its own days), or a
// week. A month leaves out its weeks before the one `today` is in: nothing is on them.
export function rangeOf(view, day, { list = false, today = "" } = {}) {
  if (view === "week") {
    const start = mondayOf(day);
    return { start, end: plusDays(start, 6) };
  }
  const first = `${day.slice(0, 7)}-01`;
  const last = plusDays(stepOf("month", first, 1), -1);
  const from = first < today && today <= last ? today : first;
  return list ? { start: from, end: last } : { start: mondayOf(from), end: plusDays(mondayOf(last), 6) };
}

// The day to show one month or week on (or back).
export function stepOf(view, day, by) {
  if (view === "week") return plusDays(mondayOf(day), 7 * by);
  const [y, m] = day.split("-").map(Number);
  return new Date(Date.UTC(y, m - 1 + by, 1)).toISOString().slice(0, 10);
}

// Whether the month or week before has anything left of it to show.
export const canStepBack = (view, day, today) => (view === "week" ? mondayOf(day) : `${day.slice(0, 7)}-01`) > today;

// "January 2027", or "11 to 17 Jan 2027".
export function rangeTitle(view, day) {
  if (view === "month") return formatDate(`${day.slice(0, 7)}-01`, { long: true }).replace(/^1 /, "");
  const { start, end } = rangeOf("week", day);
  return `${formatDate(start, { year: start.slice(0, 4) !== end.slice(0, 4) })} to ${formatDate(end)}`;
}

export const weeksOf = (days) => Array.from({ length: Math.ceil(days.length / 7) }, (_, i) => days.slice(i * 7, i * 7 + 7));

// "Mon 1 Feb 2027", with what the day is: "today", or the holiday's name.
export const dayLabel = (iso) => formatDate(iso, { weekday: true });
export function dayNote(day, today) {
  return [day.on === today ? "Today" : "", day.off ? day.off.name || "Not worked" : ""].filter(Boolean).join(" · ");
}
export const shutdownText = (s) => `Shutdown: ${s.name}`;

// The days a phone's list shows: from today, and of the days gone only today's. One with nothing on it shows
// when it says something of its own (a holiday, a shutdown); the empty ones between are left out.
export const listedDays = (days, today) => days.filter((d) => d.on >= today && (d.count || d.shutdowns.length || d.off?.name || d.on === today));

// ---- an entry --------------------------------------------------------------------------------------------

export const entryKey = (e) => `${e.kind}:${e.id}:${e.on || ""}`;
export const entryName = (e) => (e.kind === "job" ? `#${e.number} ${e.name}` : e.name);
export function entryPath(e) {
  if (e.kind === "job") return workOrderPath(e.id);
  if (e.package) return packagePath(e.id);
  if (e.subject?.kind === "position") return explorerPath("positions", { sel: e.subject.id, tab: "maintenance", mtask: e.id });
  return subjectPath(e.subject);
}

export const hoursText = (n) => `${formatDecimals(n, { max: 1 })} h`;

// The line under its name: what it's on, who has it (a visit: who usually does it), its trade, how long, and
// which parts the stores won't have by its day ("S-100 short by 1").
export function entryMeta(e) {
  const on = e.subject ? [e.subject.name, e.subject.within && `in ${e.subject.within}`].filter(Boolean).join(" ") : "";
  return [on, leadText(e.people), e.kind === "visit" && e.package ? plural(e.tasks, "task") : "", e.trade, e.hours ? hoursText(e.hours).replace(" ", "\u00a0") : "", shortPartsText(e.short_parts)]
    .filter(Boolean).join(" · ");
}

export const SHORT_OF_PARTS = "Short of parts";
export { LEGAL_MARK };
// All of it, for pointing at one in a month's cell, where its lines are cut and its chips have no room.
export const entryHint = (e) => [entryName(e), entryMeta(e), priorityOf(e.priority)?.label, e.by_law && LEGAL_MARK, e.short_parts?.length > 0 && SHORT_OF_PARTS]
  .filter(Boolean).join("\n");

// What its date is, where it isn't just the day it's shown on: "Late, due 3 Jan 2027", "Due 20 Jan 2027". A
// package's visit may be still to come and do a task that's late already.
export function entryWhen(e, today) {
  const due = e.due || e.on;
  if (e.late) return `${e.kind === "visit" && e.on >= today ? "Late work in it" : "Late"}, due ${formatDate(due)}`;
  if (e.kind === "job") return e.planned_for && e.due && e.planned_for !== e.due ? `Due ${formatDate(e.due)}` : "";
  return e.on < today ? `Due ${formatDate(due)}, still on time` : "";
}

// The strips above the days: work whose day has gone, and open jobs with no date. [{id, title, count, entries}].
export function stripsOf(read) {
  if (!read) return [];
  const { late, no_date: undated } = read;
  // Some of it may be inside its on-time days still: due, and not late.
  const title = late.entries.length && !late.entries.at(-1).late && late.count === late.entries.length ? "Late, or past its day" : "Late";
  return [{ id: "late", title: late.entries[0]?.late ? title : "Past its day", ...late },
          { id: "no_date", title: "No date yet", ...undated }].filter((s) => s.count);
}

export const moreText = (count, shown) => (count > shown ? `${formatCount(count - shown)} more` : "");

// "12 jobs and visits", with "…" while the visits are still being worked out.
export function countLine(read) {
  if (!read) return "Loading…";
  const n = read.days.reduce((sum, d) => sum + d.count, 0);
  return read.visits ? plural(n, "job or visit", "jobs and visits") : `${plural(n, "job")}. Working out the visits…`;
}

// ---- moving one ----------------------------------------------------------------------------------------------

// Whether an entry can go on `day`: {ok} or {ok: false, why}. A job is planned for any day from today. A
// visit is put off, so only to a later one; the rest (the next one's date, the law, approval) is the
// server's to say, in the Defer dialog.
export function canMove(e, day, today) {
  if (e.kind === "job") return day < today ? { ok: false, why: "Pick today or a later day." } : { ok: true };
  if (!e.movable) return { ok: false, why: stuckText(e) };
  if (day < today) return { ok: false, why: "Pick today or a later day." };
  if (day <= e.on) return { ok: false, why: "A visit can only move later. To do it sooner, raise its job." };
  return { ok: true };
}

// Why it can't be moved (or skipped) at all, or null.
export const stuckText = (e, how = "deferred") => (e.kind === "visit" && !e.movable ? `Only the next visit can be ${how}.` : null);

export const MOVE_LABEL = { job: "Plan for…", visit: "Defer…" };

// The day an arrow key takes an entry being carried to, kept inside the days shown.
const STEPS = { ArrowLeft: -1, ArrowRight: 1, ArrowUp: -7, ArrowDown: 7 };
export function carriedTo(day, key, { start, end }) {
  const to = STEPS[key] && plusDays(day, STEPS[key]);
  return to && to >= start && to <= end ? to : null;
}
export const CARRY_HELP = "Press Space to pick it up, the arrow keys to choose a day, Enter to put it there, Escape to leave it.";
export const carryText = (e, day, today) => {
  const can = canMove(e, day, today);
  return `${entryName(e)}: ${dayLabel(day)}.${can.ok || day === e.on ? "" : ` ${can.why}`}`;
};

// The calendar with a job on the day it was dropped on, shown while it's saved.
export function withJobOn(read, job, day) {
  const moved = { ...job, on: day, planned_for: day };
  const key = entryKey(job);
  const without = (box) => {
    const entries = box.entries.filter((e) => entryKey(e) !== key);
    return entries.length === box.entries.length ? box : { ...box, entries, count: box.count - 1 };
  };
  return {
    ...read, late: without(read.late), no_date: without(read.no_date),
    days: read.days.map((d) => (d.on === day ? { ...without(d), entries: [moved, ...without(d).entries], count: without(d).count + 1 } : without(d))),
  };
}
export const plannedText = (e, day) => (day ? `#${e.number} is planned for ${formatDate(day)}.` : `#${e.number} has no planned date now.`);

// ---- work ahead --------------------------------------------------------------------------------------------------

export const weekText = (w) => `${formatDate(w.from, { year: false })} to ${formatDate(w.to)}`;

// What's in a week: "3 jobs, 12 visits".
export const loadText = (w) => [w.jobs && plural(w.jobs, "job"), w.visits && plural(w.visits, "visit")].filter(Boolean).join(", ") || "Nothing";

// A trade's cell in a week: {trade, need, has, over} (has null: its hours aren't set).
export function weekCell(week, trade) {
  const need = week.hours[trade] || 0;
  const has = trade in (week.has || {}) ? week.has[trade] : null;
  return { trade, need, has, over: week.over?.includes(trade) ? need - has : 0 };
}
export const cellText = ({ need, has }) => (has == null ? hoursText(need) : `${formatDecimals(need, { max: 1 })} of ${hoursText(has)}`);
export const overText = (cell) => `${hoursText(cell.over)} over`;

// What the totals leave out: "4 with no hours entered".
export const noHoursText = (w) => (w.no_hours ? `${formatCount(w.no_hours)} with no hours entered` : "");
export const daysOffText = (w) => (w.days_off ? plural(w.days_off, "day off", "days off") : "");
export const tradeName = (trade) => trade || "No trade";

// Under the table: the work in no week.
export function leftOutText({ late, no_date: undated }) {
  const n = late.jobs + late.visits;
  return [n ? `${plural(n, "late job or visit", "late jobs and visits")} ${n === 1 ? "isn't" : "aren't"} counted in a week until planned for one.` : "",
          undated.jobs ? `${plural(undated.jobs, "job")} with no date ${undated.jobs === 1 ? "isn't" : "aren't"} counted.` : ""].filter(Boolean).join(" ");
}

// Why the hours aren't compared, narrowed to one asset or place, person or priority.
export const notComparedText = ({ trades }, { on, person, priority }) => ((on || person || priority) && trades.some((t) => t.hours != null)
  ? "The hours available are for all your work, so they aren't compared with part of it." : "");

// The Hours available form: {trade: text}, and what it sends (only what changed; "" clears one).
export const hoursForm = (trades) => Object.fromEntries(trades.filter((t) => t.trade).map((t) => [t.trade, t.hours == null ? "" : String(t.hours)]));
export function hoursBody(form, trades) {
  const was = hoursForm(trades);
  return Object.fromEntries(Object.entries(form).filter(([t, v]) => String(v).trim() !== was[t]).map(([t, v]) => [t, String(v).trim() === "" ? null : Number(v)]));
}
export function hoursProblem(form, trades) {
  const bad = Object.entries(form).find(([, v]) => String(v).trim() !== "" && !(Number(v) >= 0));
  if (bad) return `Enter ${bad[0]}'s hours as a number, or leave it blank.`;
  return Object.keys(hoursBody(form, trades)).length ? null : "Nothing has changed.";
}
