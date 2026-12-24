// "The next one counts from": the day a task or package was done, or the plan's dates
// (backend/maintenance/plan_dates.py; CountsFrom.jsx draws it). The words, the example under the
// choice, and what's sent.
import { formatDate } from "./dates.js";
import { formatDecimals } from "./format.js";
import { isCalendar, unitWord } from "./howOften.js";

export const COUNTS_HEADING = "The next one counts from";
export const COUNTS_WORDS = { done: "The day it was done", plan: "The plan's dates" };
export const COUNTS_CHOICES = [{ value: "done", label: COUNTS_WORDS.done }, { value: "plan", label: COUNTS_WORDS.plan }];
// "counted from the plan's dates", in a sentence.
export const countedFrom = (value) => `counted from ${COUNTS_WORDS[value].replace(/^T/, "t")}`;
export const COUNT_FROM_DONE = "Count from the day it was done instead";

// A package keeps its choice as its timing.
export const countsOfTiming = (timing) => (timing === "from_last_visit" ? "done" : "plan");
export const timingOfCounts = (value) => (value === "done" ? "from_last_visit" : "fixed");

const DAY = 86400000;
const DAYS_PER = { days: 1, weeks: 7, months: 30.4375, years: 365.25 };
const at = (iso) => Date.parse(`${iso}T00:00:00Z`);
const isoOf = (ms) => new Date(ms).toISOString().slice(0, 10);

// A day and n units on: a month's end stays in its month (31 Jan and 1 month is 28 Feb).
export function addTo(iso, n, unit) {
  if (unit === "days" || unit === "weeks" || !Number.isInteger(n)) return isoOf(at(iso) + Math.round(n * DAYS_PER[unit]) * DAY);
  const [y, m, d] = iso.split("-").map(Number);
  const month = m - 1 + n * (unit === "years" ? 12 : 1);
  const last = new Date(Date.UTC(y, month + 1, 0)).getUTCDate();
  return isoOf(Date.UTC(y, month, Math.min(d, last)));
}

// The first of the plan's dates after a day: each worked out from the one they count from, so they don't drift.
export function planDateAfter(from, n, unit, day) {
  let k = Math.max(1, Math.floor((at(day) - at(from)) / DAY / (n * DAYS_PER[unit])) - 1);
  while (addTo(from, k * n, unit) <= day) k += 1;
  return addTo(from, k * n, unit);
}

// The day it's done: its year only when that isn't this year.
const doneOn = (iso, today) => formatDate(iso, { year: iso.slice(0, 4) !== today.slice(0, 4) });
const reading = (value, unit) => `${formatDecimals(value)} ${unit === "hours" ? "h" : unitWord(unit, value)}`;

// How much later than one interval after it was done the plan's next is, in words ("" when it isn't).
function overWords(n, unit, days) {
  if (days <= 0) return "";
  if (unit === "days") return `${n + days} days after it was done`;
  return `${formatDecimals(n)} ${unitWord(unit, n)} and ${days} ${days === 1 ? "day" : "days"} after it was done`;
}

// Where a saved task's dates go on from, for the example: the plan's own, or, choosing it now, the date it
// has. asSaved: false once its interval has been changed, so the next one it has no longer stands (one never
// done counts from the day it was made then). {date, first (whether that's one of them), reading, due,
// due_reading}; null for a new task.
export function planOf(task, asSaved = true) {
  if (!task?.counts_from) return null;
  const limit = (task.limits || [])[0] || {};
  const never = !task.first_due && !task.last_done;
  const from = task.counts_from.plan
    || (never && !asSaved && limit.next_due && isCalendar(task.unit)
      ? { date: addTo(limit.next_due, -Number(task.interval), task.unit), first: false, reading: null }
      : { date: task.first_due || task.last_done || limit.next_due, first: !!task.first_due || never, reading: null });
  return { ...from, due: asSaved && isCalendar(task.unit) ? limit.next_due || null : null, due_reading: asSaved ? limit.due_at_reading ?? null : null };
}

// The same for a package by its hour meter (its cadence.by_hours): the next of its readings to come.
export function planOfMeter(meter, every) {
  const [from, now, n] = [Number(meter?.anchor_reading), Number(meter?.reading?.value ?? meter?.anchor_reading), Number(every)];
  if (meter?.anchor_reading == null || !(n > 0)) return null;
  return { reading: from, due_reading: from + (Math.floor((now - from) / n) + 1) * n };
}

// Where the next dates shown under How often start, on the plan's dates (howOften.js previewFor): its next
// one still to come, each counted from the plan's own first date.
export function planPreview(plan, { today, lastDone = "" }) {
  return { from: plan.due ? [plan.due, today].sort()[1] : lastDone || plan.date, after: !plan.due && !(plan.first && !lastDone),
    anchor: plan.date, fixed: true };
}

// One line of help with the task's own dates: "Done 31 Dec: next 2 Jan 2028." It's done a little early
// (two days, a twentieth of an interval by use), or today when it's due by now.
//   value          done or plan
//   every, unit    how often
//   plan           planOf(task); null on a new task
//   lastDone, firstDue   as typed (a new task, or changed since)
//   planned        [due, next]: dates worked out by the server (a package on a pattern), in place of the rest
//   law            a law, a regulation or a standard requires it: says how long after it was done that is
export function countsExample({ value, every, unit, plan = null, lastDone = "", firstDue = "", planned = null, today, law = false }) {
  const n = Number(every);
  if (!(n > 0) || !unit) return "";
  if (!isCalendar(unit)) return readingExample({ value, n, unit, plan, law });
  const from = firstDue || lastDone || plan?.date || today;
  const isDate = !!firstDue || (!lastDone && !!plan?.first);
  const due = planned?.[0] || plan?.due || (isDate ? from : planDateAfter(from, n, unit, lastDone || from));
  const length = n * DAYS_PER[unit];
  const early = length >= 10 ? 2 : length >= 2 ? 1 : 0;
  const done = [isoOf(at(due) - early * DAY), today].sort()[1];
  const own = addTo(done, n, unit);
  if (value !== "plan") return `Done ${doneOn(done, today)}: next ${formatDate(own)}.`;
  const next = planned?.[1] || planDateAfter(firstDue || plan?.date || (isDate ? from : due), n, unit, done > due ? done : due);
  const over = law ? overWords(n, unit, Math.round((at(next) - at(own)) / DAY)) : "";
  return `Done ${doneOn(done, today)}: next ${formatDate(next)}${over ? `, ${over}` : ""}.`;
}

function readingExample({ value, n, unit, plan, law }) {
  const known = plan?.due_reading != null;
  const due = known ? plan.due_reading : (plan?.reading ?? 0) + n;
  const early = Math.min(Math.max(1, Math.round(n / 20)), n / 2);
  const done = due - early;
  const next = value === "plan" ? due + n : done + n;
  const over = law && next - done > n ? `, ${reading(next - done, unit)} after it was done` : "";
  const start = known || plan?.reading != null ? `Done at ${reading(done, unit)}` : `Due at ${reading(due, unit)} and done at ${reading(done, unit)}`;
  return `${start}: next at ${reading(next, unit)}${over}.`;
}
