// What a change to a task's timing touches (TaskChange.jsx), from the server's answer
// (backend/maintenance/task_impact.py): the package that visits the task and the open work orders with
// a line for it. The server works it all out on a copy; this module only decides whether there's
// anything to ask, what's picked to start with, and the words and rows on screen.
//
// A change is saved as it always was when it touches neither. Otherwise the person sees the task before
// and after, says how it sits in its package, and which work orders lose its line.
import { COUNTS_HEADING, countedFrom } from "./countsFrom.js";
import { dayText } from "./measuringPoint.js";
import { formatCount, formatDecimals } from "./format.js";
import { tasksOf } from "./rcmWorksheet.js";
import { cap } from "./reportPlan.js";

// A task's fields that say when it's done; the rest of an edit (its name, what it needs) touches nothing else.
const TIMING = ["interval", "unit", "also_interval", "also_unit", "rule", "season", "excluding", "start", "point_id", "trigger", "counts_from"];

// The person closed the question: nothing was saved, and nothing needs saying.
export class Cancelled extends Error {
  constructor() { super("Nothing was changed."); this.cancelled = true; }
}

const sorted = (v) => (v && typeof v === "object" && !Array.isArray(v) ? Object.fromEntries(Object.keys(v).sort().map((k) => [k, v[k]])) : v ?? null);
const same = (a, b) => JSON.stringify(sorted(a)) === JSON.stringify(sorted(b));

// The change to ask about for an edit to a task ({task_id, interval, …}), or null when it leaves its
// timing alone. `task`: the task as it was, where the caller has it, so a form that sends every field
// back asks nothing unless one of them changed.
// `modeId`: the failure mode whose decision it's changed from, so the answer names only the others it's done for.
export function timingChange(taskId, body, task = null, modeId = null) {
  if (!taskId || !body) return null;
  const given = Object.fromEntries(Object.entries(body).filter(([k]) => TIMING.includes(k)));
  if (!Object.keys(given).length) return null;
  // As the task holds it: no start is "", no second limit 0. A trigger is only sent when it changed.
  const kept = { start: task?.first_due || "", also_interval: task?.also_interval || 0 };
  const alike = ([k, v]) => k !== "trigger" && k !== "counts_from" && (k in kept ? same(v || (k === "start" ? "" : 0), kept[k]) : same(v, task[k]));
  if (task && Object.entries(given).every(alike)) return null;
  return { task_id: taskId, ...(modeId ? { failure_mode_id: modeId } : {}), ...given };
}

// Whether a failure mode's new decision could change or drop a task it already has: only then is the
// server asked. A note, the evidence, what's done when a check finds it or one more task touch no other work.
export function decisionTouches(ref, decision) {
  const live = tasksOf(ref).filter((t) => t.id);
  if (!live.length || decision === undefined) return false;
  if (!decision) return true;
  const members = decision.outcomes || [decision];
  if (!members.some((o) => o.interval != null || o.task_id || ["on_condition", "fixed_interval", "failure_finding"].includes(o.outcome))) return true;
  const own = (o, i) => (o.task_id ? live.find((t) => t.id === o.task_id) : i === 0 ? live[0] : null);
  const moved = (o, i) => {
    const t = own(o, i);
    if (!t) return false;
    if (o.interval != null && (Number(o.interval) !== Number(t.interval) || (o.interval_unit || t.unit) !== t.unit)) return true;
    return TIMING.some((k) => k !== "interval" && k !== "unit" && k in o);
  };
  if (members.some(moved)) return true;
  const had = ref.decision?.outcomes || [];
  if (decision.outcomes) {
    const kept = new Set(members.map((o) => o.task_id).filter(Boolean));
    return kept.size > 0 && live.some((t) => !kept.has(t.id) && had.some((o) => o.task_id === t.id));
  }
  return had.length > 1; // a combination made one task: the others come off
}

// The tasks to ask about: one whose package no longer suits it, or with an open work order the change
// leaves it on for nothing.
export const toAsk = (out) => (out?.tasks || []).filter((t) => (t.fit && t.fixes?.length) || (t.jobs || []).some((j) => !j.needed && !j.taken_off));

// The failure modes that follow the change without being asked: the others, where it's made from one of
// them (`named`: the change says which); else every one the task is done for. "" when there are none.
export function modesNote(row, named = false) {
  const texts = (row?.modes || []).map((m) => m.text).filter(Boolean);
  if (!texts.length || !row.after) return "";
  return named ? `It's also done for ${texts.join(", ")}, so it changes there too.`
    : `It's done for ${texts.join(", ")}: ${texts.length === 1 ? "that decision changes" : "those decisions change"} with it.`;
}

// How a task sits in its package, as choices: the server's fixes, and leaving it. `value` is the fix's
// place in the list ("0", "1"…) or "" for leaving it.
export function fixChoices(row) {
  if (!row?.fit) return [];
  const pkg = row.after?.package?.name ? `“${row.after.package.name}”` : "its package";
  const visited = row.after?.package?.visited || "";
  return [
    ...(row.fixes || []).map((f, i) => ({
      value: String(i), label: f.text,
      hint: [f.gives, f.next_due ? `${f.overdue ? "overdue since" : "next due"} ${dayText(f.next_due)}` : "",
        f.counts_from === "plan" ? countedFrom("plan") : ""].filter(Boolean).join(", "),
    })),
    { value: "", label: `Leave it as it is in ${pkg}`, hint: visited && row.fit.kind === "less_often" ? `${visited}: less often than ${row.after.how_often}` : visited },
  ];
}

// Picked to start with: the fix the server suggests. Visited too often, every Nth visit (left alone, it's
// only done early); not often enough, whatever gives the interval asked for, even out of its package.
export function startFix(row) {
  const i = (row?.fixes || []).findIndex((f) => f.suggested);
  return i < 0 ? "" : String(i);
}

// The fix as /settle takes it, or null for leaving it.
export function fixBody(row, value) {
  const f = value === "" || value == null ? null : row?.fixes?.[Number(value)];
  return f ? { do: f.do, ...(f.every_nth ? { every_nth: f.every_nth } : {}), ...(f.package_id ? { package_id: f.package_id } : {}) } : null;
}

// The changes to read again with what's picked, in order: the change itself (or a list), then each task's
// place and the work orders it comes off, so the figures are those of what will be saved.
export const withFixes = (change, rows, picked, said = {}) => [...[].concat(change), ...settleBodies(rows, picked, said)];

// A work order's line comes off when the task isn't wanted on it, unless the person said otherwise (`said`).
// `taken_off`: it's off in what was just read, because it was asked to be.
export const canComeOff = (job) => !!(job.can_take_off || job.taken_off);
export const takesOff = (job, said = {}) => canComeOff(job) && (said[job.id] ?? !job.needed);

// Off a visit the plan still has the task on, that visit is skipped for it: which day, and whether a law
// requires the task, so it's asked about as any skip is.
export const skippedVisit = (job, said = {}) => (takesOff(job, said) && job.skips ? `Its visit on ${dayText(job.skips)} is then skipped.` : "");
export const lawAsked = (row, said = {}) => (row.jobs || []).some((j) => j.by_law && skippedVisit(j, said));

// Why the change can't be saved yet, or null. `checked`: {task id: true} once the person says it may be skipped.
export function changeMissing(rows, said, checked) {
  const open = rows.filter((r) => lawAsked(r, said) && !checked[r.task.id]);
  if (!open.length) return null;
  return rows.length === 1 ? "Tick that it may be skipped first." : `Tick that “${open[0].task.name}” may be skipped first.`;
}

// What's sent once the change is saved: [{task_id, package?, take_off?, legal_ok?}], a task with nothing to put right
// left out. `checked` only when it's saved: the figures are read without it.
export function settleBodies(rows, picked, said, checked = {}) {
  return rows.map((row) => {
    const fix = fixBody(row, picked[row.task.id]);
    const off = (row.jobs || []).filter((j) => takesOff(j, said)).map((j) => j.id);
    return { task_id: row.task.id, ...(fix ? { package: fix } : {}), ...(off.length ? { take_off: off } : {}),
      ...(lawAsked(row, said) && checked[row.task.id] ? { legal_ok: true } : {}) };
  }).filter((x) => x.package || x.take_off);
}

// The tasks asked about, as the latest answer has them; their choices stay the ones the change alone gives.
export const rowsNow = (rows, out) => rows.map((r) => {
  const x = (out?.tasks || []).find((t) => t.task.id === r.task.id) || r;
  return { ...x, choices: fixChoices(r), fit: r.fit, fixes: r.fixes };
});

export const startPicks = (rows) => Object.fromEntries(rows.map((r) => [r.task.id, startFix(r)]));

// The answer the question opens on: read again with the fix that's picked to start with, so no figure or
// tick changes under the reader. A fix can change which lines come off, so it's read until the two agree.
// {out, key}: `key` is what was asked, as JSON; null when it couldn't be read (the dialog tries again).
export async function openingAnswer(change, first, read) {
  const rows = toAsk(first);
  const picked = startPicks(rows);
  let at = { out: first, key: null };
  for (let i = 0; i < 3; i += 1) {
    const key = JSON.stringify(withFixes(change, rowsNow(rows, at.out), picked));
    if (key === at.key) break;
    try { at = { out: await read(JSON.parse(key)), key }; } catch { break; }
  }
  return at;
}

const count = (n) => (n == null ? "–" : `${formatCount(n)} ${n === 1 ? "time" : "times"}`);
// Late: its visit, or its own day, has passed and is still to do.
const due = (x) => (!x ? "–" : x.next_due ? `${dayText(x.next_due)}${x.late ? ", late" : ""}` : x.next_at_reading != null ? `at ${formatCount(x.next_at_reading)} ${x.unit}`
  : x.next_counted ? `${dayText(x.next_counted)}, counted from the day it was added` : "–");

// A task's rows, now and after: [{label, now, after}]. Retired: nothing after it. What the next one counts
// from (countsFrom.js) is a row only when the change moves it.
export function taskFacts(row, months) {
  const { before: a, after: b } = row;
  const visits = a?.package || b?.package;
  const at = (x) => (!x ? "Retired" : cap(x.how_often) || "–");
  const sits = (x) => (x?.package ? `${x.package.name}, ${x.package.visits}` : "On its own");
  return [
    { label: "How often", now: at(a), after: at(b) },
    ...(visits && b ? [{ label: "Done on", now: sits(a), after: sits(b) }] : []),
    ...(a?.counts_from && b?.counts_from && a.counts_from !== b.counts_from ? [{ label: COUNTS_HEADING, now: a.counts_from, after: b.counts_from }] : []),
    { label: "Next due", now: due(a), after: b ? due(b) : "–" },
    { label: `In the next ${formatCount(months)} months`, now: a ? count(a.times) : "–", after: b ? count(b.times) : "None" },
  ];
}

// The work over the forecast, the other tasks on the same visits counted in: a visit's own cost is shared.
export function totalFacts(out, money) {
  const { before: a, after: b } = out?.totals || {};
  if (!a || !b) return [];
  const hours = (x) => `${formatDecimals(x.hours, { max: 1 })} h`;
  return [
    ...(a.hours || b.hours ? [{ label: "Labour", now: hours(a), after: hours(b) }] : []),
    ...(a.cost || b.cost ? [{ label: "Cost", now: money(a.cost), after: money(b.cost) }] : []),
  ];
}

// What the totals leave out, in words, or "".
export function totalsNote(out) {
  const b = out?.totals?.after || {};
  const a = out?.totals?.before || {};
  const names = (k) => [...new Set([...(a[k] || []), ...(b[k] || [])])];
  const bits = [];
  if (out?.counts?.same_visits) {
    const n = out.counts.same_visits;
    bits.push(`Labour and cost count the ${n === 1 ? "other task" : `${formatCount(n)} other tasks`} on the same visits.`);
  }
  if (names("no_dates").length) bits.push(`Not counted, with no dates to forecast: ${names("no_dates").join(", ")}.`);
  if (names("no_cost").length) bits.push(`No cost set: ${names("no_cost").join(", ")}.`);
  return bits.join(" ");
}

// The dialog's title and button when the caller hasn't its own.
export function askWords(rows) {
  const one = rows.length === 1 ? rows[0] : null;
  if (one?.what === "retired") return { title: `Stop “${one.task.name}”?`, confirmLabel: "Save the change" };
  if (one) return { title: `Change how often “${one.task.name}” is done?`, confirmLabel: "Save the change" };
  return { title: `Change ${formatCount(rows.length)} tasks?`, confirmLabel: "Save the changes" };
}
