// Deferring and skipping a visit (backend/maintenance/visit_moves.py): the words for one that has moved,
// and the Defer and Skip dialog's checks and request bodies. A visit is the next time a task on its own,
// or a work package, is due, its job raised or not. Pure functions, tested in visitMoves.test.js.
import { formatDate } from "./dates.js";
import { formatDecimals } from "./format.js";
import { keptText } from "./visitsMeet.js";

const day = (iso) => formatDate(iso) || "";
const weekday = (iso) => formatDate(iso, { weekday: true }) || "";
const reading = (value, unit) => `${formatDecimals(value)} ${unit === "hours" ? "h" : unit}`;
const plural = (n, one, many = `${one}s`) => `${n} ${n === 1 ? one : many}`;
const sentence = (text) => (/[.!?]$/.test(text) ? text : `${text}.`);

// The day an open visit is held: where it moved to, or its own date.
export const visitHeldOn = (wo) => wo?.moved_to || wo?.visit_on || wo?.due || null;

// "Sam, 3 Jan 2027": who moved it, and when (just when, for somebody no longer here).
export const whoWhen = (e) => [e?.by_name, e?.on && day(e.on)].filter(Boolean).join(", ");
const reasonBy = (e) => {
  const why = String(e?.reason || "").trim();
  return sentence(whoWhen(e) ? `${why.replace(/\.$/, "")} (${whoWhen(e)})` : why);
};

// Why one that would go to the working day after went to the one before: the task itself is required by law
// (`by_law` "task"), or one on the package's visit is ("package").
const LAW_WHY = {
  task: "It's required by law, a regulation or a standard",
  package: "A task on it is required by law, a regulation or a standard",
};

// What moved a visit, in one or two sentences, or "" when nothing did. `v`: a visit as its job, its task
// or its package shows it, or the visit read on its own (which has its readings too).
export function movedText(v) {
  if (!v) return "";
  const out = [];
  const last = (v.deferrals || []).at(-1);
  if (v.skipped && !v.moved) return `The one due ${day(v.skipped.original_due || v.original_due)} was skipped: ${reasonBy(v.skipped)}`;
  if (v.moved === "deferred" && last) {
    const byUse = last.to_reading != null && v.original_reading != null;
    const from = byUse ? reading(v.original_reading, v.unit) : day(v.original_due);
    const to = byUse ? reading(last.to_reading, v.unit) : day(v.due);
    const n = v.deferrals.length;
    out.push(n === 1 ? `Deferred from ${from} to ${to}: ${reasonBy(last)}`
      : `Deferred ${n} times, from ${from} to ${to}. The last time: ${reasonBy(last)}`);
  } else if (v.moved === "non_working") {
    const own = `Due ${weekday(v.original_due)}, which isn't a working day`;
    out.push(LAW_WHY[v.by_law] ? `${own}. ${LAW_WHY[v.by_law]}, so it's on ${weekday(v.due)}.` : `${own}, so it's on ${weekday(v.due)}.`);
  } else if (v.moved === "returned") {
    out.push(`Due ${day(v.original_due)} before it was out of service, now ${day(v.due)}.`);
  } else if (v.moved === "joined") {
    out.push(v.due === v.original_due ? `Done with ${v.with.name} that day.`
      : `Due ${day(v.original_due)}, done with ${v.with.name} on ${day(v.due)}.`);
  } else if (keptText(v)) {
    const why = keptText(v);
    out.push(sentence(why[0].toUpperCase() + why.slice(1)));
  }
  if (v.skipped) out.push(`Skipped: ${reasonBy(v.skipped)}`);
  if (v.in_window === true) out.push("Done inside its original window.");
  if (v.in_window === false) out.push(`Done after its original window, which ended ${day(v.on_time_until)}.`);
  return out.join(" ");
}

// The line under a date in a list: "moved from 1 Jan 2027", "done with Annual overhaul, moved from 1 Jan 2027", why
// one linked to another's visit is still on its own date, or "".
export function movedFrom(v) {
  const from = v?.moved && v.original_due && v.original_due !== v.due ? `moved from ${day(v.original_due)}` : "";
  return [v?.moved === "joined" && v.with ? `done with ${v.with.name}` : "", from].filter(Boolean).join(", ") || keptText(v);
}

// The visit before this one, when it was skipped, or "".
export function lastSkipText(v) {
  const s = v?.last_skipped;
  if (!s) return "";
  return `The one due ${day(s.original_due)} was skipped${s.missed ? `, with the ${s.missed} after it` : ""}: ${reasonBy(s)}`;
}

// What Undo takes back: the last deferral, else the last skip while the next visit's job isn't raised; or null.
export function undoLabel(v) {
  if (v?.deferrals?.length) return v.deferrals.length > 1 ? "Undo the last deferral" : "Undo the deferral";
  return v?.last_skipped && !v.work_order ? "Undo the skip" : null;
}

// Why it can't be skipped, or null: a job with something recorded on it is closed instead.
export const skipBlocked = (v) => (v?.started ? `Job #${v.work_order.number} has been started: close it with what was done` : null);

// "Each deferral so far", oldest first: [{key, text, why}].
export const deferralRows = (v) => (v?.deferrals || []).map((e, i) => ({
  key: `${e.on}:${i}`,
  text: e.to_reading != null && v.unit ? `To ${reading(e.to_reading, v.unit)}` : `${day(e.from)} to ${day(e.to)}`,
  why: reasonBy(e),
}));

// ---- the dialog

export const newMove = () => ({ how: "date", to: "", reading: "", reason: "", ok: false, passed: false });

const plusDays = (iso, n) => new Date(Date.parse(`${iso}T00:00:00Z`) + n * 86400000).toISOString().slice(0, 10);
// The first and last days it can move to: after its date now, not in the past, before the next one.
export const moveRange = (v, today) => ({
  min: v.due >= today ? plusDays(v.due, 1) : today, max: v.before ? plusDays(v.before, -1) : undefined,
});

const lawMissing = (v, form, verb) => (v.law?.length && !form.ok ? `Tick that it may be ${verb} first.` : null);

// Why Defer is greyed, in words, or null.
export function deferMissing(v, form, today) {
  if (form.how === "reading") {
    const to = Number(form.reading);
    if (form.reading === "" || !Number.isFinite(to)) return "Enter the new reading.";
    if (to <= v.reading) return `Enter a reading after ${reading(v.reading, v.unit)}.`;
  } else {
    if (!form.to) return "Pick the new date.";
    if (form.to < today) return "Pick today or a later date.";
    if (form.to <= v.due) return `Pick a date after ${day(v.due)}.`;
    if (v.before && form.to >= v.before) return `Pick a date before ${day(v.before)}, when the next one is due.`;
  }
  return form.reason.trim() ? lawMissing(v, form, "deferred") : "Say why.";
}

export const skipMissing = (v, form) => (form.reason.trim() ? lawMissing(v, form, "skipped") : "Say why.");

const base = (v, form) => ({ reason: form.reason.trim(), ...(v.law?.length ? { legal_ok: form.ok === true } : {}) });
export const deferBody = (v, form) => ({
  ...(form.how === "reading" ? { to_reading: Number(form.reading) } : { to: form.to }), ...base(v, form),
});
export const skipBody = (v, form) => ({ ...base(v, form), ...(v.passed && form.passed ? { passed_too: true } : {}) });

// When it's due, as the dialog opens: "Due 5 Jan 2027 (at 4,000 h)." Off a non-working day, both days and why.
export function dueText(v) {
  if (v.moved === "non_working") return movedText(v);
  const at = v.reading != null ? ` (at ${reading(v.reading, v.unit)})` : "";
  const was = v.due !== v.original_due ? ` It was first due ${day(v.original_due)}.` : "";
  return `Due ${day(v.due)}${at}.${was}`;
}

// What a deferral does, said before it's saved.
export function deferEffect(v) {
  return [
    v.work_order ? `Job #${v.work_order.number} moves with it.` : null,
    `Lists and counts go by the new date. On the record it's on time only if it's done by ${day(v.on_time_until)}.`,
  ].filter(Boolean).join(" ");
}

const nextOne = (on) => (on ? `The next one is due ${day(on)}.` : "The next one has no date yet.");

// What a skip does. A package's that have passed since are visits of their own: still owed, unless they're
// skipped with it (`form.passed`, passedText).
export function skipEffect(v, form = null) {
  const cancels = v.work_order ? `Job #${v.work_order.number} is cancelled.` : null;
  if (v.passed) {
    const since = `${v.passed.count} after it`;
    return (form?.passed ? [`The one due ${day(v.due)} and the ${since} aren't held, and count as missed.`, nextOne(v.passed.after), cancels]
      : [`The one due ${day(v.due)} isn't held, and counts as missed.`, cancels, `${passedText(v)} still due: a new work order is raised on the next run.`])
      .filter(Boolean).join(" ");
  }
  return [
    `The one due ${day(v.due)} isn't held, and counts as missed.`,
    v.skip_misses ? `${plural(v.skip_misses, "more has", "more have")} gone by since and ${v.skip_misses === 1 ? "is" : "are"} missed with it.` : null,
    nextOne(v.after_skip),
    cancels,
  ].filter(Boolean).join(" ");
}

// A package's visits that have passed since the one skipped: "The one since (2 Jan 2027) is", "The 2 since
// (2 Jan 2027 to 3 Jan 2027) are".
function passedText({ passed: { count, first, last } }) {
  return count === 1 ? `The one since (${day(first)}) is` : `The ${count} since (${day(first)} to ${day(last)}) are`;
}
export const passedLabel = (v) => (v.passed ? `Skip the ${v.passed.count === 1 ? "one" : v.passed.count} since as well` : "");

// Cancelling a planned visit's job doesn't settle the visit: when its next job is raised. `v`: the visit read,
// or null when it couldn't be.
export function stillDueText(v, today) {
  if (!v) return "It's still due: a new work order is raised on the next run.";
  const notice = v.settings?.notice_days ?? v.settings?.notice_default ?? 0;
  const raised = plusDays(v.due, -notice);
  return `It's still due: a new work order is raised on ${raised > today ? day(raised) : "the next run"}.`;
}

// The tasks a law requires, for the dialog's warning: "Pressure vessel inspection (AS/NZS 3788)", up to
// five and how many more.
export function lawTasks(v) {
  const names = (v.law || []).map((t) => t.name + (t.reference ? ` (${t.reference})` : ""));
  return names.length > 5 ? [...names.slice(0, 5), `and ${names.length - 5} more`] : names;
}

// What's said once it's done.
export const deferredText = (before, after) => `${before.name} is deferred to ${
  after.reading != null && after.deferrals?.at(-1)?.to_reading != null ? reading(after.reading, after.unit) : day(after.due)}.`;
export const skippedText = (before, after, form = null) => {
  const more = form?.passed && before.passed ? ` and the ${before.passed.count} after it` : "";
  return `Skipped the one due ${day(before.due)}${more}.${after.due ? ` The next is due ${day(after.due)}.` : ""}`;
};

// ---- notice and non-working days

export const NON_WORKING = [
  { value: "stay", label: "Stays on its day" },
  { value: "before", label: "Working day before" },
  { value: "after", label: "Working day after" },
];
const MOVE_WORDS = { stay: "stays on its day", before: "moves to the working day before", after: "moves to the working day after" };
export const movesText = (moves) => MOVE_WORDS[moves] || MOVE_WORDS.stay;

const noticeWords = (n) => (n === 0 ? "on the day it's due" : `${plural(n, "day")} before it's due`);

// "Its job is raised 14 days before it's due. On a non-working day it moves to the working day after."
// One required by law never moves later: it says the working day before.
export function settingsText(s) {
  if (!s) return "";
  const notice = `Its job is raised ${noticeWords(s.notice_days ?? s.notice_default)}.`;
  if (!s.working_days_set) return notice;
  const moves = s.non_working || s.non_working_there;
  const law = moves === "after" && s.law?.length > 0;
  if (law && s.kind === "task") return `${notice} On a non-working day it ${movesText("before")}: it's required by law, a regulation or a standard.`;
  const but = law ? ", or before when a task required by law, a regulation or a standard is on it" : "";
  return `${notice} On a non-working day it ${movesText(moves)}${but}.`;
}

// In the dialog, what the law does to the choice: {title, text}, or null with nothing required on it.
export function settingsLaw(s) {
  if (!s?.law?.length) return null;
  const task = s.kind === "task";
  return {
    title: task ? "Required by law, a regulation or a standard" : "A task on it is required by law, a regulation or a standard",
    text: `${lawTasks(s).join("; ")}. ${task ? "It never moves later" : "A visit with it on never moves later"}: with "Working day after" it goes to the working day before, or stays on its day if that has gone.`,
  };
}

export const settingsForm = (s) => ({ notice: s.notice_days == null ? "" : String(s.notice_days), moves: s.non_working || "" });
export const settingsProblem = (form) => {
  const n = Number(form.notice);
  return form.notice !== "" && !(Number.isInteger(n) && n >= 0 && n <= 366) ? "Notice is a whole number of days, 0 to 366." : null;
};
export const settingsBody = (form) => ({ notice_days: form.notice === "" ? null : Number(form.notice), non_working: form.moves || null });
