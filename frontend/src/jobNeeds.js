// What the work on a job needs, for its page (work_order().needs): each task's permits, isolation,
// access, people, tools, parts and method, and why the task exists, as copied when the job was raised.
// Permits and isolation are said first, on their own (safetyOf); the rest as rows to read (needsRows,
// whyRows). Pure functions, tested in jobNeeds.test.js.
import { SOURCE_WORDS, lineText, rollupLines } from "./lsaTab.js";
import { formatNumber } from "./format.js";

const hours = (v) => `${formatNumber(v, { sig: 4 })} h`;
const upper = (s) => (s ? s[0].toUpperCase() + s.slice(1) : "");

// One task's entry ({} when the job has none for it).
export const needsOf = (wo, taskId) => (wo?.needs?.tasks || []).find((t) => t.task_id === taskId) || null;

// A task's name as this job's readers tell it from another: with the place its line is at, on a
// package's job ("Check the seal, Pump 1").
function calledOn(wo) {
  const at = new Map((wo?.lines || []).map((l) => [l.task_id, l.subject?.name]));
  return (t) => [t.name, at.get(t.task_id)].filter(Boolean).join(", ");
}

// Which of the job's tasks something is for: "" when every one is (or there's one), up to three by
// name, else how many.
function forWhom(some, all, called) {
  if (some.length === all.length) return all.length > 1 ? "every line" : "";
  return some.length <= 3 ? some.map(called).join("; ") : `${some.length} of ${all.length} lines`;
}

// What must be in place before the work starts: {rows: [{label: "Permit" | "Isolation", text, on}],
// changed: [{name, text}]}, or null when nothing is recorded. The same permit (any case) is one row,
// `on` saying which lines it's for. `changed`: tasks whose permits or isolation aren't what they were
// when the job was raised (named on a package's job), with what the task says now.
export function safetyOf(wo) {
  const tasks = wo?.needs?.tasks || [];
  const called = calledOn(wo);
  const rows = new Map();
  const add = (label, text, t) => {
    const key = `${label}:${String(text).trim().toLowerCase()}`;
    if (!rows.has(key)) rows.set(key, { label, text, tasks: [] });
    if (!rows.get(key).tasks.includes(t)) rows.get(key).tasks.push(t);
  };
  for (const t of tasks) for (const p of t.permits || []) add("Permit", p, t);
  for (const t of tasks) if (t.isolation) add("Isolation", t.isolation, t);
  const changed = tasks.filter((t) => t.task_now).map((t) => ({ name: tasks.length > 1 ? called(t) : "", text: nowText(t) }));
  if (!rows.size && !changed.length) return null;
  return { rows: [...rows.values()].map((r) => ({ label: r.label, text: r.text, on: forWhom(r.tasks, tasks, called) })), changed };
}

// What the task says now, only what differs from the copy: "permits are now Hot work; isolation is now none".
function nowText(t) {
  const now = t.task_now;
  const permits = (now.permits || []).join(", ");
  return [
    permits !== (t.permits || []).join(", ") && `permits are now ${permits || "none"}`,
    (now.isolation || "") !== (t.isolation || "") && `isolation is now ${now.isolation || "none"}`,
  ].filter(Boolean).join("; ");
}

// Where these came from, when they weren't kept with the job as it was raised ("" when they all were).
export function copiedNote(needs) {
  if (!needs || needs.copied) return "";
  const many = needs.tasks.length > 1;
  if (needs.tasks.some((t) => t.copied)) {
    return "Some lines were raised before their needs were kept with the job. Those show their task as it is now.";
  }
  return `Raised before these were kept with the job, so this is what its ${many ? "tasks say" : "task says"} now.`;
}

// A task's needs as rows: [{label, text}], only those with something in them. `safety`: its permits
// and isolation too (a finished job, where nothing says them first).
export function needsRows(t, { safety = false } = {}) {
  if (!t) return [];
  const list = (kind) => (t[kind] || []).map((x) => lineText(kind, x) + (x.note ? ` (${x.note})` : "")).join(", ");
  return [
    safety && { label: "Permits", text: (t.permits || []).join(", ") },
    safety && { label: "Isolation", text: t.isolation },
    { label: "Labour", text: (t.labour || []).map((x) => lineText("labour", { ...x, trade: x.trade || t.trade })).join(", ") },
    { label: "Takes", text: t.duration_hours != null ? hours(t.duration_hours) : "" },
    { label: "Downtime", text: t.downtime_hours != null ? hours(t.downtime_hours) : "" },
    { label: "Access equipment", text: t.access_equipment },
    { label: "Tools", text: list("tools") },
    { label: "Parts", text: list("spares") },
    { label: "Consumables", text: list("consumables") },
    { label: "Method", text: t.method },
  ].filter((r) => r && r.text);
}

// Why a task exists, as rows: where it came from (its reference with it), and the failure modes it
// prevents, each with what it leads to.
export function whyRows(why) {
  if (!why) return [];
  const source = why.source === "rcm" ? "RCM decision" : upper(SOURCE_WORDS[why.source] || "");
  const modes = (why.failure_modes || []).map((m) => m.text + (m.consequence_text ? ` (${m.consequence_text.toLowerCase()})` : ""));
  return [
    { label: "Source", text: [source, why.reference].filter(Boolean).join(": ") },
    { label: "Prevents", text: modes.join(", ") },
  ].filter((r) => r.text);
}

// A package's job added up: labour by trade, tools, parts to stage and consumables. Its permits are
// said first, on their own, while it's open.
export const togetherRows = (needs, { safety = false } = {}) =>
  rollupLines(needs?.together).filter((r) => safety || r.label !== "Permits");

// A line's needs in a few words, for its folded line: "1 × Welder for 2 h · 2 × O-ring".
export function needsSummary(rows) {
  return ["Labour", "Parts", "Tools"].map((label) => rows.find((r) => r.label === label)?.text).filter(Boolean).slice(0, 2).join(" · ");
}
