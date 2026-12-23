// How often, on a failure mode's task in RCM (RcmHowOften.jsx): the same form as a task's own
// "How often" (howOften.js), so a decision can hold any timing a task can: an interval by use or by the
// calendar, a second limit, a calendar rule, planned shutdowns, a season and dates left out.
//
// A task that exists is changed with a task's own body (taskBody). A task a decision is about to
// make goes with the decision: `decisionTiming` gives the same thing in a decision's words
// (`interval_unit` for `unit`), only what's set, and the server checks it before anything is saved.
import { INTERVAL_UNITS, startUnit } from "./decisionCheck.js";
import { formFromTask, howOftenProblem, isCalendar, seasonProblem, seasonWords, takesSeason, taskAnchor, taskBody } from "./howOften.js";
import { everyText } from "./rcmWorksheet.js";

// The units offered: the usual ones, and any the task has already.
export function rcmUnits(form) {
  const extra = [form?.unit, form?.alsoUnit].filter((u) => u && !INTERVAL_UNITS.includes(u));
  return [...new Set(extra), ...INTERVAL_UNITS];
}

// The form a new task starts with: the decision's interval when it has one, else empty in the unit
// used last.
export function newRcmHow(d, { interval = "" } = {}) {
  return formFromTask({ interval: interval === "" ? null : interval, unit: startUnit(d || {}), rule: null });
}

// What's wrong with it, in words, or null.
export const rcmHowProblem = (form) => howOftenProblem(form) || seasonProblem(form);

// The body that changes a saved task (PATCH), its pattern counted from where it counts now.
export const rcmTaskBody = (form, task, today) => taskBody(form, taskAnchor(task, today, form));

// The timing a decision's new task is made with. `start`: the date it's first due, when typed.
export function decisionTiming(form, today, start = "") {
  const body = taskBody({ ...form, firstDue: start }, taskAnchor(null, today, { ...form, firstDue: start }));
  const out = { interval: body.interval, interval_unit: body.unit };
  if (body.rule) out.rule = body.rule;
  if (body.also_interval) Object.assign(out, { also_interval: body.also_interval, also_unit: body.also_unit });
  if (body.season) out.season = body.season;
  if (body.excluding) out.excluding = body.excluding;
  if (start) out.start = start;
  return out;
}

// Whether a first due date can be set on it: something in it counts by the calendar.
export const takesFirstDate = (form) => form.type === "interval" || form.type === "rule"
  || (form.type === "hours" && Number(form.also) > 0 && isCalendar(form.alsoUnit));

// An interval worked out by the calculator, put in the form: "every N unit", in place of a pattern.
// A second limit stays, unless it's in the same unit (the calculated one is the one meant).
export function withCalculated(form, value, unit) {
  const same = form.alsoUnit === unit;
  return { ...form, type: isCalendar(unit) ? "interval" : "hours", every: String(value), unit, ...(same ? { also: "" } : {}) };
}

// Whether the form still says the interval that was worked out: then the calculation is kept with the task.
export const isCalculated = (form, worked) => !!worked && (form.type === "interval" || form.type === "hours")
  && Number(form.every) === Number(worked.value) && form.unit === worked.unit;

// A task's timing on its own row, without the event that also raises it (said on a line of its own).
export const timingWords = (task) => everyText(task ? { ...task, trigger: null } : null);

// "June to October only · 2 dates left out": what the folded season part holds, or "".
export function seasonSummary(form) {
  if (!takesSeason(form)) return "";
  const n = (form.excluding || []).filter((r) => r.from).length;
  const words = form.season ? seasonWords(form.season) : null;
  return [form.season ? `${words || "Some months"} only` : "", n ? `${n} ${n === 1 ? "date" : "dates"} left out` : ""].filter(Boolean).join(" · ");
}
