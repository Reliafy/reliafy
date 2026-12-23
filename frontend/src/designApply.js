// Design changes reaching built items (Products, operators only): the words and rules of the
// product row's Apply to built items… and New revision…, its table pane (DesignApplyPane.jsx) and
// the Summary's Behind the design column. The server works out what differs
// (GET products/:id/design-changes); a dry run says what would be added, changed or skipped, and
// Apply writes the changes ticked. Pure functions, tested in designApply.test.js.
import { formatDate } from "./dates.js";
import { formatCount } from "./format.js";

export const APPLY_DESIGN = { id: "design-apply", label: "Apply to built items…" };
// "New…" would read as an adding item (menuStandard.isAdd): it isn't, it names a change.
export const NEW_REVISION = { id: "design-revise", label: "New revision…", add: false };

const n = (count, one, many = `${one}s`) => `${formatCount(count || 0)} ${count === 1 ? one : many}`;

// One change's kind, as its first column says it: a sign and what it is.
export const KIND_WORDS = {
  position_added: ["+", "Position"],
  position_removed: ["−", "Position"],
  task_added: ["+", "Task"],
  task_changed: ["~", "Task"],
  task_retired: ["−", "Task"],
  model_linked: ["+", "Life model"],
};
export const kindText = (kind) => (KIND_WORDS[kind] || ["", kind]).join(" ").trim();

// The changes ticked when the pane opens: the server's default (a retired position never).
export const defaultChanges = (changes = []) => new Set(changes.filter((c) => c.default).map((c) => c.key));
// The items ticked when it opens: those with a change that applies, or only `item` when the
// pane was opened from one item's Behind the design.
export function defaultItems(items = [], item = null) {
  if (item && items.some((r) => r.top_position_id === item)) return new Set([item]);
  return new Set(items.filter((r) => r.applies > 0).map((r) => r.top_position_id));
}

// Why Check and Apply are greyed (said beside them), or null.
export function applyProblem({ items = 0, changes = 0, rev = "", sameRev = true } = {}) {
  if (!items) return "Tick the items to apply it to.";
  if (!changes && sameRev) return "Tick a change, or give them a new revision.";
  if (!String(rev || "").trim() && !sameRev) return "Give the revision to mark them with.";
  return null;
}

// Spreading the new tasks' first dates (backend/maintenance/first_dates.py) is offered where the changes
// ticked add tasks to two or more items at once.
export const canSpread = (changes = [], ticked = new Set(), items = 0) => items > 1
  && changes.some((c) => ticked.has(c.key) && (c.kind === "task_added" || c.kind === "position_added"));

// The dry run's first dates, a row per task: {name, dates: "1 Feb 2027 (SN-1), 24 Feb 2027 (SN-2)"}.
export function spreadRows(spread = []) {
  const byName = new Map();
  for (const r of [...spread].sort((a, b) => a.name.localeCompare(b.name) || a.first.localeCompare(b.first))) {
    byName.set(r.name, [...(byName.get(r.name) || []), `${formatDate(r.first)}${r.serial ? ` (${r.serial})` : ""}`]);
  }
  return [...byName].map(([name, dates]) => ({ name, dates: dates.join(", ") }));
}

export const applyLabel = (items) => `Apply to ${n(items, "item")}`;

// The dry run's counts, as labelled numbers (the ones with nothing left out, Items and Skipped kept).
const COUNT_ROWS = [
  ["items", "Items"], ["positions_added", "Positions added"], ["positions_retired", "Positions retired"],
  ["tasks_added", "Tasks added"], ["tasks_changed", "Tasks changed"], ["tasks_retired", "Tasks retired"],
  ["models_linked", "Models linked"], ["skipped", "Skipped"], ["not_offered", "Not offered"],
];
export function countRows(counts = {}) {
  return COUNT_ROWS.filter(([k]) => k === "items" || k === "skipped" || counts[k])
    .map(([k, label]) => ({ key: k, label, value: formatCount(counts[k] || 0) }));
}

// Built items' Behind the design cell: "3 changes", or "—" with none (a count, never a verdict).
export const behindText = (count) => (count ? n(count, "change") : "—");

// "Seal system › Weibull (seal)": where a skipped change is, and what.
export const whereWhat = (row) => [row.where, row.what].filter(Boolean).join(" › ");

// A not-offered removal: "Cooling jacket on 7 items", with each item's facts.
export function notOfferedText(row) {
  return `${row.what} on ${n(row.items, "item")}`;
}
export const notOfferedReasons = (row) => (row.reasons || []).map((r) => `${r.serial}: ${r.reason}`).join("; ");

// The Revisions list's rows: label, the day it was made, items on it.
export const revisionRows = (revs = []) => revs.map((r) => ({ rev: r.rev || "—", on: r.on || null, note: r.note || "",
  items: formatCount(r.items || 0) }));

// Follow the design again: the fields to show side by side (a task's interval and name, a model's
// name, a set's k of n), each [label, the item's, the design's].
export function followRows(view) {
  if (!view) return [];
  const { kind, mine = {}, design = {} } = view;
  if (kind === "task") {
    const every = (t) => (t.interval == null ? "—" : `every ${formatCount(t.interval)} ${t.unit || ""}`.trim());
    return [["Name", mine.name || "—", design.name || "—"], ["How often", every(mine), every(design)],
      ...(mine.instructions !== design.instructions ? [["Instructions", mine.instructions || "—", design.instructions || "—"]] : [])];
  }
  if (kind === "model") return [["Model", mine.name || "—", design.name || "—"]];
  if (kind === "group") {
    const set = (g) => `${g.k ?? "—"} of ${g.members ?? "—"} · ${g.mode || "active"}`;
    return [["Name", mine.name || "—", design.name || "—"], ["Needed", set(mine), set(design)]];
  }
  return [["Mission", mine.name || "—", design.name || "—"]];
}
