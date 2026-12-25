// Work required by law, a regulation or a standard: what a job asks when it's closed (who inspected it, the result,
// the certificate), what a closed job says of it, and the list of it all (components/LegalParts.jsx,
// views/MaintenanceLegalWork.jsx; backend/maintenance/legal_results.py, legal_work.py). Pure functions, tested in
// legalWork.test.js.
import { explorerPath } from "./assetTree.js";
import { formatDate } from "./dates.js";
import { formatCount } from "./format.js";
import { LEGAL_MARK, workOrderPath } from "./maintenanceOrders.js";
import { subjectPath } from "./maintenanceSubjects.js";

export const RESULTS = [
  { value: "passed", label: "Passed", tone: "success" },
  { value: "conditions", label: "Passed with conditions", tone: "warning" },
  { value: "failed", label: "Failed", tone: "danger" },
];
export const resultOf = (value) => RESULTS.find((r) => r.value === value) || null;
export const FIELDS = ["who", "result", "number", "expires"];

const listed = (words) => (words.length < 2 ? words.join("") : `${words.slice(0, -1).join(", ")} and ${words.at(-1)}`);
const plural = (n, one, many = `${one}s`) => `${formatCount(n)} ${n === 1 ? one : many}`;

// "Required by law: Lifting Regulations 2006", or without saying which: "Required by law".
export const lawText = (law) => (law ? `${LEGAL_MARK}: ${law}` : LEGAL_MARK);

// ---- which tasks a job asks about ----------------------------------------------------------------------

// The tasks to say a result for as the job is closed: its own required by law (on a package's visit, the lines that
// were done), then those ticked under "This also did" (alsoDid: the preview's rows, ticked).
export function askedOf(wo, alsoDid = []) {
  const undone = new Set((wo.package ? wo.lines || [] : []).filter((l) => !["done", "problem"].includes(l.state)).map((l) => l.task_id));
  const own = (wo.legal || []).filter((r) => !r.again && !undone.has(r.task_id));
  const has = new Set(own.map((r) => r.task_id));
  const also = alsoDid.filter((r) => r.by_law && !has.has(r.id))
    .map((r) => ({ task_id: r.id, name: r.name, law: r.law || "", on: r.subject || null, again: false }));
  return [...own, ...also];
}

// Those that failed on the job this one was raised from: it may have been inspected again here, or not.
export const againOf = (wo) => (wo.legal || []).filter((r) => r.again);

// Each task's name, with what it's on where another has the same name: "Annual inspection on Hoist 2".
export function legalName(row, rows) {
  const same = (rows || []).filter((r) => r.name === row.name).length > 1;
  return same && row.on?.name ? `${row.name} on ${row.on.name}` : row.name;
}

// The law they all come under, "" when they differ or none says: said once rather than on each.
export const oneLaw = (rows) => (rows?.length && rows.every((r) => r.law === rows[0].law) ? rows[0].law || "" : "");

// ---- the answers as they're given ----------------------------------------------------------------------

// One inspector and one certificate for all of them, a result each. `own`: a task that had another inspector or
// certificate: {task_id: {who, number, expires}}. `again`: the ones ticked as inspected again.
export const NO_ANSWERS = { who: "", number: "", expires: "", results: {}, own: {}, again: [] };
const SHARED = ["who", "number", "expires"];

// The form as it opens on what's already said, to change it.
export function startAnswers(rows) {
  const of = (r, k) => r[k] || "";
  const first = rows[0] || {};
  const same = rows.every((r) => SHARED.every((k) => of(r, k) === of(first, k)));
  const pick = (r) => Object.fromEntries(SHARED.map((k) => [k, of(r, k)]));
  return {
    ...NO_ANSWERS, ...(same ? pick(first) : {}),
    results: Object.fromEntries(rows.filter((r) => r.result).map((r) => [r.task_id, r.result])),
    own: same ? {} : Object.fromEntries(rows.map((r) => [r.task_id, pick(r)])),
  };
}

const said = (form, row) => ({ ...(form.own[row.task_id] || Object.fromEntries(SHARED.map((k) => [k, form[k]]))), result: form.results[row.task_id] || "" });

// A task given its own inspector and certificate, starting from the shared ones; or going back to them.
export function withOwn(form, taskId, on) {
  const own = { ...form.own };
  if (on) own[taskId] = Object.fromEntries(SHARED.map((k) => [k, form[k]]));
  else delete own[taskId];
  return { ...form, own };
}
export const setOwn = (form, taskId, patch) => ({ ...form, own: { ...form.own, [taskId]: { ...form.own[taskId], ...patch } } });
export const setResult = (form, taskId, result) => ({ ...form, results: { ...form.results, [taskId]: result } });

// A certificate can't run out before the work was done. "" when the day is fine.
export const expiresProblem = (expires, on) => (expires && on && expires < on
  ? `That's before the work was done (${formatDate(on)}). Check the two days.` : "");

// Why the job can't be closed yet, short enough for its button; null once who and the result are given for each.
// The certificate is never asked for: it often comes later.
export function legalBlocker(rows, form, on = "") {
  if (!rows.length) return null;
  const answers = rows.map((r) => ({ row: r, ...said(form, r) }));
  const nobody = answers.find((a) => !a.who.trim());
  if (nobody) return `Say who inspected it${form.own[nobody.row.task_id] ? `: ${legalName(nobody.row, rows)}` : ""}`;
  const left = answers.filter((a) => !a.result);
  if (left.length > 1) return `Choose ${left.length} more results`;
  if (left.length) return rows.length === 1 ? "Choose the result" : `Choose the result: ${legalName(left[0].row, rows)}`;
  return answers.some((a) => expiresProblem(a.expires, on)) ? "Check when the certificate runs out" : null;
}

// What's sent with the close: [{task_id, who, result, number, expires}], what's blank left out. A result with nothing
// else said is still one; a task nothing was said of isn't sent.
export function legalBody(rows, form) {
  return rows.map((r) => {
    const a = said(form, r);
    return { task_id: r.task_id, ...Object.fromEntries(FIELDS.map((k) => [k, String(a[k] || "").trim()]).filter(([, v]) => v)) };
  }).filter((x) => Object.keys(x).length > 1);
}

// All of it, blanks and all, for a close that's put right; null when it's as it was.
export function legalPutRight(rows, form) {
  const now = rows.map((r) => ({ task_id: r.task_id, ...Object.fromEntries(FIELDS.map((k) => [k, String(said(form, r)[k] || "").trim() || null])) }));
  return rows.some((r, i) => FIELDS.some((k) => (r[k] || null) !== now[i][k])) ? now : null;
}

// ---- what a closed job left out ------------------------------------------------------------------------

export const blanksOf = (row) => FIELDS.filter((k) => !row[k]);
export const withBlanks = (rows) => (rows || []).filter((r) => blanksOf(r).length > 0);

// Only what's still blank, for a job closed without it. A certificate given for several goes on each that has none.
export function fillBody(rows, form) {
  return legalBody(rows, form).map((x) => {
    const blank = blanksOf(rows.find((r) => r.task_id === x.task_id));
    return Object.fromEntries(Object.entries(x).filter(([k]) => k === "task_id" || blank.includes(k)));
  }).filter((x) => Object.keys(x).length > 1);
}

const MISSING = { who: "who inspected it", result: "the result" };
export const NO_PROOF = "No proof yet";
// "Not said: who inspected it and the result", "" when both are.
export function notSaidText(missing) {
  const words = (missing || []).filter((k) => k in MISSING).map((k) => MISSING[k]);
  return words.length ? `Not said: ${listed(words)}` : "";
}
// What a job's page and the list put beside it.
export const missingTexts = (missing) => [notSaidText(missing), (missing || []).includes("proof") ? NO_PROOF : ""].filter(Boolean);

// "Certificate C-104, runs out on 3 Mar 2027": what's said of the certificate, "" with nothing.
export function certificateText(row) {
  const ends = row.expires ? `${row.expired ? "ran out" : "runs out"} on ${formatDate(row.expires)}` : "";
  return row.number ? [`Certificate ${row.number}`, ends].filter(Boolean).join(", ") : ends ? `Certificate ${ends}` : "";
}

// The words on the button that gives what's still blank on a closed job; null with nothing blank.
export function fillLabel(rows) {
  if (!withBlanks(rows).length) return null;
  return rows.some((r) => r.missing?.some((k) => k !== "proof")) ? "Add what's missing…" : "Add certificate details…";
}

// The marks in a job's head: that a law requires it, then what an auditor would ask about first.
export function legalMarks(wo) {
  const rows = wo?.legal || [];
  if (!rows.length && !wo?.by_law) return [];
  const closed = wo.status === "closed";
  return [
    { label: LEGAL_MARK },
    closed && rows.some((r) => r.result === "failed") && { label: "Failed", tone: "danger" },
    closed && rows.some((r) => r.missing?.includes("who") || r.missing?.includes("result")) && { label: "Something missing", tone: "warning" },
    closed && rows.some((r) => r.missing?.includes("proof")) && { label: NO_PROOF, tone: "warning" },
  ].filter(Boolean);
}

// ---- the list of it all --------------------------------------------------------------------------------

export const SHOWS = [
  { value: "overdue", label: "Overdue" },
  { value: "failed", label: "Failed" },
  { value: "missing", label: "Something missing" },
  { value: "run_out", label: "Certificate run out" },
];
export const showOf = (value) => (SHOWS.some((s) => s.value === value) ? value : "");
export const showOptions = (counts) => [{ value: "", label: "Everything" },
  ...SHOWS.map((s) => ({ value: s.value, label: counts ? `${s.label} (${formatCount(counts[s.value])})` : s.label }))];

// "12 tasks are required by law: 2 overdue, 1 failed when it was last inspected, 3 with something missing and 1
// certificate run out." What isn't is left out; with none of them, that all is in order.
export function legalSentence(counts) {
  const n = counts.all;
  if (!n) return "";
  const said = [counts.overdue && `${formatCount(counts.overdue)} overdue`,
    counts.failed && `${formatCount(counts.failed)} failed`,
    counts.missing && `${formatCount(counts.missing)} with something missing`,
    counts.run_out && `${plural(counts.run_out, "certificate")} run out`].filter(Boolean);
  const all = `${plural(n, "task")} ${n === 1 ? "is" : "are"} required by law`;
  return said.length ? `${all}: ${listed(said)}.` : `${all}. None is overdue, failed or missing anything.`;
}

// Why a task has no next date, or none that counts.
const WAITS = { out_of_service: "Out of service", event: "When its event happens", paused: "Its package is paused" };
export const waitsWords = (row) => WAITS[row.waits] || "";
export const lateWords = (row) => (row.overdue ? (row.days_late ? `${plural(row.days_late, "day")} overdue` : "Overdue") : "");

// Where a row's task is worked on: the asset it's on, open at the task.
export function legalTaskPath(row) {
  if (row.on.kind === "position") return explorerPath("positions", { sel: row.on.id, tab: "maintenance", mtask: row.task_id });
  return subjectPath(row.on);
}

// What a row's ⋯ opens besides its task: the job it was last done on, and the one that's open.
export function legalRowLinks(row) {
  return [
    row.last && { id: "last", label: `Open the last job #${row.last.work_order.number}`, to: workOrderPath(row.last.work_order.id) },
    row.failed && row.failed.work_order.id !== row.last?.work_order.id
      && { id: "failed", label: `Open the job that failed #${row.failed.work_order.number}`, to: workOrderPath(row.failed.work_order.id) },
    row.open_work_order && { id: "open-job", label: `Open work order #${row.open_work_order.number}`, to: workOrderPath(row.open_work_order.id) },
  ].filter(Boolean);
}

// The chip in the Result column: what the last inspection came to. A failed one stays until something later passes,
// so a later job with no result says both.
export function resultChips(row) {
  const last = resultOf(row.last?.result);
  if (last) return [last];
  return row.failed ? [{ ...resultOf("failed"), label: `Failed ${formatDate(row.failed.on)}` }] : [];
}

// "Inspected again" when the last word on it came from the repair's job, not from doing the task.
export const lastDoneNote = (row) => (row.last?.again ? `Inspected again ${formatDate(row.last.on)}` : "");
