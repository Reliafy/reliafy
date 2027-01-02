// Restarts: one job makes other tasks and packages count again from its day. What the close form,
// the restart dialog, the task pane and a closed work order say about it. The server works out every
// date (a preview runs the same thing on a throwaway copy); nothing here does. Pure functions,
// tested in restarts.test.js.

import { formatDay } from "./dates.js";
import { formatDecimals } from "./format.js";
import { readingWords } from "./explorerTasks.js";
import { typedNumber } from "./typedNumber.js";

const plural = (n, word) => `${n} ${word}${n === 1 ? "" : "s"}`;

// When something is next due: "1 Oct 2027", "at 10,900 h", "at 10,900 h, about 3 Feb 2027"; "" when
// it isn't known.
export function dueWords(next) {
  const at = readingWords(next);
  if (!next?.on) return at;
  return at ? `${at}, about ${formatDay(next.on)}` : formatDay(next.on);
}

// What moves, for one row of a preview: {from, to, same}. "" from: it had no date.
export function moveOf(row) {
  const from = dueWords(row?.before);
  const to = dueWords(row?.after);
  return { from, to, same: from === to };
}

// A package's visits after the restart: "then 11,400 h, 11,900 h and 12,400 h", with what each does
// when they differ. [{when, tasks}], the first four.
export function comingVisits(row) {
  return (row?.coming || []).map((v) => ({
    key: v.on || `h${v.hours}`,
    when: v.hours != null ? `${formatDecimals(v.hours, { max: 1 })} h` : formatDay(v.on),
    tasks: (v.names || []).join(", "),
  }));
}

const visitDay = (v) => (v?.on ? `the ${formatDay(v.on)} visit` : `the ${formatDecimals(v?.hours, { max: 1 })} h visit`);
const limitWords = (v) => (v.limit ? formatDay(v.limit) : `${formatDecimals(v.limit_reading, { max: 1 })} h`);

// What to do with a task in a package when no visit falls inside its limit: {label, help, options:
// [{value, label}], value}; null when there's nothing to choose. Nobody choosing gives it its own job.
export function visitChoice(visits) {
  if (!visits || !(visits.needs_choice || visits.choice)) return null;
  const late = visits.days_late > 0 ? `, ${plural(visits.days_late, "day")} after its limit` : "";
  return {
    label: `Its limit is ${limitWords(visits)}, and no visit is on time for it`,
    value: visits.choice || "own_job",
    options: [
      { value: "own_job", label: `Give it its own job ${visits.limit ? "on" : "at"} ${limitWords(visits)}` },
      visits.after && { value: "wait", label: `Wait for ${visitDay(visits.after)}${late}` },
      visits.before && { value: "visit", label: `Do it again on ${visitDay(visits.before)}` },
    ].filter(Boolean),
  };
}

// ---- open jobs of what's restarted ------------------------------------------------------------

export const jobKey = (o) => `${o.work_order_id}:${o.task_id || ""}`;

// The tick that cancels an open job, or takes one task's line off it.
export function openJobLabel(o) {
  const started = o.started ? " (work on it has started)" : "";
  return o.task_id ? `Take ${o.tasks[0]} off #${o.number}, ${o.title}${started}` : `Cancel #${o.number}, ${o.title}${started}`;
}

// ---- closing a job ----------------------------------------------------------------------------

// from_done: of those it also did, the ones to count from the day it was done (required by law, on the plan's dates).
export const NO_RESTARTS = { also_did: [], choices: {}, cancel: [], from_done: [] };

const toggled = (list, x, on) => (on ? [...list.filter((y) => y !== x), x] : list.filter((y) => y !== x));
export const tickAlsoDid = (value, id, on) => ({
  ...value, also_did: toggled(value.also_did, id, on), from_done: on ? value.from_done : toggled(value.from_done, id, false),
});
export const countFromDone = (value, id, on) => ({ ...value, from_done: toggled(value.from_done, id, on) });
export const tickCancel = (value, job, on) => ({
  ...value,
  cancel: on ? [...value.cancel.filter((x) => jobKey(x) !== jobKey(job)), { work_order_id: job.work_order_id, task_id: job.task_id || null }]
    : value.cancel.filter((x) => jobKey(x) !== jobKey(job)),
});
export const chooseVisit = (value, id, choice) => ({ ...value, choices: { ...value.choices, [id]: choice } });

// The jobs ticked to cancel that the latest preview still offers. The restart dialog has only these ticks; closing a
// job has the ones below too.
export function stillToCancel(cancel, shown) {
  if (shown?.error) return cancel;
  const jobs = new Set((shown?.open_jobs || []).map(jobKey));
  return cancel.filter((x) => jobs.has(jobKey(x)));
}

// The form's ticks with those the latest preview no longer offers taken out (another day picked, an
// action removed). The same object when nothing changed.
export function stillOffered(value, shown) {
  const did = new Set((shown?.also_did || []).map((r) => r.id));
  const later = new Set((shown?.later || []).map((x) => x.task_id));
  const alsoDid = value.also_did.filter((id) => did.has(id));
  const fromDone = value.from_done.filter((id) => did.has(id) && later.has(id));
  const cancel = stillToCancel(value.cancel, shown);
  if (alsoDid.length === value.also_did.length && cancel.length === value.cancel.length && fromDone.length === value.from_done.length) return value;
  return { ...value, also_did: alsoDid, cancel, from_done: fromDone };
}

// What's sent with the close: undefined when nothing was ticked or chosen, so an ordinary close is as before.
export function closeRestarts(value) {
  const out = {
    ...(value?.also_did?.length ? { also_did: value.also_did } : {}),
    ...(value && Object.keys(value.choices).length ? { choices: value.choices } : {}),
    ...(value?.cancel?.length ? { cancel: value.cancel } : {}),
  };
  return Object.keys(out).length ? out : undefined;
}

// A preview is asked with every tick, the jobs to cancel too: an open job holds its task's date, so without them the
// answer says "stays" for a date that moves. One it no longer offers is passed over (then stillOffered unticks it).
export function previewBody(body, value) {
  const restarts = closeRestarts(value);
  return { actions: body.actions, on: body.on, not_done: body.not_done || [], ...(restarts ? { restarts } : {}),
    ...(value?.from_done?.length ? { count_from_done: value.from_done } : {}) };
}

// A planned task the job may have done as well: "due 23 Jun 2027 · Engine · in Yearly visit".
export function alsoDidMeta(row, subjectId = null) {
  const due = dueWords(row.next);
  return [due ? `due ${due}` : null, row.subject && row.subject.id !== subjectId ? row.subject.name : null,
    row.package ? `in ${row.package.name}` : null].filter(Boolean).join(" · ");
}

// The list opens by itself where work nobody planned may well have done some: a breakdown, or a short list.
export const alsoDidOpen = (wo, rows) => wo?.type === "corrective" || (rows || []).length <= 3;
export const alsoDidSummary = (rows, ticked) => (ticked.length ? `${ticked.length} ticked`
  : `${plural((rows || []).length, "planned task")} here ${rows?.length === 1 ? "isn't" : "aren't"} on this job`);

// Names in a line: "A", "A and B", "A, B, C and 2 more".
const namesWords = (names) => (names.length > 3 ? `${names.slice(0, 3).join(", ")} and ${names.length - 3} more`
  : names.length > 1 ? `${names.slice(0, -1).join(", ")} and ${names[names.length - 1]}` : names[0]);

const QUIET = { not_done: "it's marked not done", problem: "it found a problem" };
// What stays as it is and why: tasks that keep their dates, those required by law (one line for the
// tasks, one for each package with some in it), ones that can't restart from that day, and a finished
// task whose links don't count this time.
export function restNotes(shown) {
  const own = (shown?.kept || []).filter((k) => !k.by_law).map((k) => k.name);
  const law = (shown?.kept || []).filter((k) => k.by_law);
  const tasks = law.filter((k) => k.kind !== "package");
  return [
    ...(shown?.quiet || []).map((q) => `${q.task.name} restarts nothing this time: ${QUIET[q.why] || "it wasn't done"}.`),
    own.length === 1 ? `${own[0]} keeps its dates.` : own.length ? `${namesWords(own)} keep their dates.` : null,
    tasks.length === 1 ? `${tasks[0].name} isn't restarted. ${tasks[0].why}`
      : tasks.length ? `${namesWords(tasks.map((k) => k.name))} aren't restarted. Required by law: they keep their dates until they're done.` : null,
    ...law.filter((k) => k.kind === "package").map((k) => `${k.name} isn't restarted. ${k.why}`),
    ...(shown?.skipped || []).map((s) => `${s.name} isn't restarted: ${s.why}`),
  ].filter(Boolean);
}

export const hasRestarts = (shown) => !!shown && ((shown.restarted || []).length > 0 || restNotes(shown).length > 0);

// ---- a restart by hand ------------------------------------------------------------------------

// The visits a package can restart at: [{value: "1", label: "Step 1 of 4: Change oil"}]; [] when
// they're all the same (or it has layers, which restart together at the first).
export function stepOptions(steps) {
  const list = steps?.steps || [];
  if (list.length < 2) return [];
  return list.map((s) => ({
    value: String(s.step),
    label: `Step ${s.step} of ${steps.length}: ${s.tasks.length ? s.tasks.map((t) => t.name).join(", ") : "nothing due"}`,
  }));
}

export const restartForm = (today) => ({ by: "day", on: today, reading: "", step: "1", reason: "", choices: {}, cancel: [] });

// What stops a restart by hand being saved, naming the field; null when it can be.
export function restartProblem(f, { reasonNeeded = true } = {}) {
  if (f.by === "reading") {
    const n = typedNumber(f.reading);
    if (n == null) return "Enter the reading it counts from.";
    if (!(n >= 0)) return "The reading is a number, 0 or more.";
  } else if (!f.on) return "Pick the day it counts from.";
  if (reasonNeeded && !f.reason.trim()) return "Say why it's restarted.";
  return null;
}

export function restartBody(kind, id, f, { preview = false } = {}) {
  return {
    kind, id, reason: f.reason.trim(),
    ...(f.by === "reading" ? { reading: typedNumber(f.reading) } : { on: f.on }),
    ...(kind === "package" && f.step !== "1" ? { step: Number(f.step) } : {}),
    ...(Object.keys(f.choices).length ? { choices: f.choices } : {}),
    ...(f.cancel.length ? { cancel: f.cancel } : {}), ...(preview ? { dry_run: true } : {}),
  };
}

// ---- what finishing a task restarts -------------------------------------------------------------

export const LINK_KINDS = [
  { value: "none", label: "Nothing else" },
  { value: "links", label: "Tasks and packages I pick" },
  { value: "everything", label: "Everything on the asset" },
];

export function linksForm(data) {
  return {
    what: data.everything ? "everything" : data.links.length ? "links" : "none",
    picked: data.links.map((x) => `${x.kind}:${x.id}`),
    onProblem: data.on_problem, onNotDone: data.on_not_done,
  };
}

export function linksBody(f) {
  const set = f.what !== "none";
  return {
    links: f.what === "links" ? f.picked.map((k) => ({ kind: k.slice(0, k.indexOf(":")), id: k.slice(k.indexOf(":") + 1) })) : [],
    everything: f.what === "everything", on_problem: set && f.onProblem, on_not_done: set && f.onNotDone,
  };
}

export const linksProblem = (f) => (f.what === "links" && f.picked.length === 0 ? "Pick at least one task or package." : null);

// What "everything" leaves as it is, under it in the links dialog and the restart dialog.
export const LEFT_OUT = "tasks set to keep their dates, and tasks required by law with the packages they're in";

// The candidates in two groups, those matching what's typed, with anything already linked that's no
// longer on the asset kept in so it can be unticked.
export function linkChoices(data, find = "") {
  const words = find.trim().toLowerCase().split(/\s+/).filter(Boolean);
  const fits = (x) => words.every((w) => `${x.name} ${x.subject?.name || ""}`.toLowerCase().includes(w));
  const group = (kind, list) => {
    const known = new Set(list.map((x) => x.id));
    const more = data.links.filter((x) => x.kind === kind && !known.has(x.id));
    return [...list, ...more].filter(fits)
      .map((x) => ({ key: `${kind}:${x.id}`, name: x.name, meta: [x.subject?.name, x.cadence].filter(Boolean).join(" · "), note: x.note || "" }));
  };
  return { packages: group("package", data.candidates.packages), tasks: group("task", data.candidates.tasks) };
}

// "Finishing it restarts Inspect engine and Quarterly service, also when it finds a problem."
export function linksSentence(data) {
  if (!data.everything && !data.links.length) return "Finishing it restarts nothing else.";
  const names = data.links.map((x) => x.name);
  const what = data.everything ? `everything on ${data.asset?.name || "its asset"}`
    : names.length > 1 ? `${names.slice(0, -1).join(", ")} and ${names[names.length - 1]}` : names[0];
  const also = [data.on_problem && "when it finds a problem", data.on_not_done && "when it's marked not done"].filter(Boolean);
  return `Finishing it restarts ${what}${also.length ? `, also ${also.join(" or ")}` : ""}.`;
}

// ---- a meter replaced ---------------------------------------------------------------------------

const num = (v) => formatDecimals(v, { max: 3 });
const withUnit = (v, unit) => `${num(v)}${unit ? ` ${unit}` : ""}`;

// What a counter's meter shows now (its life, less what earlier meters ran); a counter never swapped
// shows its life.
export const meterReading = (point) => (point?.meter ? point.meter.reading : point?.reading);

// A counter whose meter can be recorded as replaced: read by hand or by a feed, not worked out from a
// signal channel, not retired.
export const canReplaceMeter = (point) => point?.kind === "counter" && !point.derived && !point.retired;

export const meterForm = (point, today) => ({
  on: today, last: meterReading(point) == null ? "" : String(meterReading(point)), first: "0", used: false, started: "", note: "", reason: "",
});
export const correctForm = (r) => ({
  on: r.on, last: String(r.last_reading), first: String(r.first_reading), used: Number(r.started_at) > 0,
  started: Number(r.started_at) > 0 ? String(r.started_at) : "", note: r.note || "", reason: "",
});

export function meterProblem(f, { correcting = false } = {}) {
  const last = typedNumber(f.last);
  const first = typedNumber(f.first);
  const started = f.used ? typedNumber(f.started) : 0;
  if (!correcting && !f.on) return "Pick the day it was replaced.";
  if (last == null || !(last >= 0)) return "Enter the old meter's last reading.";
  if (first == null || !(first >= 0)) return "Enter the new meter's first reading.";
  if (started == null || !(started >= 0)) return "Enter what the new meter read when it was fitted.";
  if (started > first) return "The new meter can't have read more when it was fitted than at its first reading.";
  if (correcting && !f.reason.trim()) return "Say why it's corrected.";
  return null;
}

export function meterBody(f, { correcting = false } = {}) {
  const numbers = { last_reading: typedNumber(f.last), first_reading: typedNumber(f.first), started_at: f.used ? typedNumber(f.started) : 0 };
  return correcting ? { ...numbers, reason: f.reason.trim() } : { ...numbers, on: f.on, note: f.note.trim() };
}

// "9,000 h so far and 3 h on the new meter: 9,003 h in all." `before`: use counted by earlier meters.
export function lifeSentence(f, unit = "", before = 0) {
  const last = typedNumber(f.last);
  const first = typedNumber(f.first);
  const started = f.used ? typedNumber(f.started) : 0;
  if (![last, first, started].every((v) => Number.isFinite(v)) || started > first) return "";
  const soFar = before + last;
  return `${withUnit(soFar, unit)} so far and ${withUnit(first - started, unit)} on the new meter: ${withUnit(soFar + first - started, unit)} in all.`;
}

// Use counted by the meters before the one there now.
export const earlierUse = (point) => (point?.meter && point.reading != null ? point.reading - point.meter.reading : 0);
// …and before the one a replacement took out (`life`: the use at the new one's first reading).
export const lifeBefore = (r) => Number(r.life) - (Number(r.first_reading) - Number(r.started_at || 0)) - Number(r.last_reading);

export function replacedWords(r, unit = "") {
  const from = Number(r.started_at) > 0 ? `, fitted at ${withUnit(r.started_at, unit)}` : "";
  return `Replaced ${formatDay(r.on)}: the old one stopped at ${withUnit(r.last_reading, unit)}, the new one first read ${withUnit(r.first_reading, unit)}${from}.`;
}
