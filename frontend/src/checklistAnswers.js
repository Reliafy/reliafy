// What a checklist line takes for an answer: a tick, pass or fail, a number, or one of a few choices
// (backend/maintenance/checklist_answers.py). The task form's lines (ChecklistField.jsx) and the job's
// (ChecklistLine.jsx). Pure functions, tested in checklistAnswers.test.js.
import { formatDecimals } from "./format.js";
import { withUnit } from "./measurementsTab.js";

export const ANSWER_KINDS = [
  { value: "tick", label: "A tick" },
  { value: "pass_fail", label: "Pass or fail" },
  { value: "number", label: "A number" },
  { value: "choice", label: "One of a few choices" },
];

// ---- the task's form: its lines as text, and what each asks for ------------------------------

const BLANK = { kind: "tick", unit: "", lowest: "", highest: "", point_id: "", choices: "" };

const linesIn = (text) => String(text || "").split("\n").map((x) => x.trim()).filter(Boolean);
const text = (v) => (v == null ? "" : String(v));

// The form's value for a task (or a new one): its lines as typed, and a row for each different line.
export function checklistForm(task) {
  const asked = new Map((task?.checklist_answers || []).map((a) => [a.text, a]));
  const typed = (task?.checklist || []).join("\n");
  const rows = [...new Set(linesIn(typed))].map((words) => {
    const a = asked.get(words);
    return !a ? { ...BLANK, text: words } : {
      ...BLANK, text: words, kind: a.kind, unit: text(a.unit), lowest: text(a.lowest), highest: text(a.highest),
      point_id: a.point_id || "", choices: (a.choices || []).join("\n"),
    };
  });
  return { text: typed, rows };
}

// The lines typed again: each keeps what it asked for. A line whose words changed is matched to the
// line that went, in order, so correcting a word doesn't lose what it asks.
export function retyped(form, typed) {
  const words = [...new Set(linesIn(typed))];
  const held = new Map(form.rows.map((r) => [r.text, r]));
  const gone = form.rows.filter((r) => !words.includes(r.text));
  return { text: typed, rows: words.map((w) => held.get(w) || { ...(gone.shift() || BLANK), text: w }) };
}

export const withRow = (form, i, patch) => ({ ...form, rows: form.rows.map((r, j) => (j === i ? { ...r, ...patch } : r)) });

// Whether any line asks for more than a tick.
export const asksMore = (form) => form.rows.some((r) => r.kind !== "tick");

const choicesIn = (r) => linesIn(r.choices);
const number = (v) => (String(v).trim() === "" ? null : Number(v));

// What's missing or wrong in a line's answer, before it's sent ("" when nothing).
export function rowProblem(r) {
  if (r.kind === "choice") {
    const c = choicesIn(r);
    if (c.length < 2) return "Give at least two choices, one per line.";
    if (new Set(c.map((x) => x.toLowerCase())).size !== c.length) return "Two of the choices are the same.";
    if (c.length > 12) return "Give at most 12 choices.";
  }
  if (r.kind === "number") {
    const lo = number(r.lowest);
    const hi = number(r.highest);
    if (Number.isNaN(lo) || Number.isNaN(hi)) return "The limits are numbers.";
    if (lo != null && hi != null && lo > hi) return "The lowest is above the highest.";
  }
  return "";
}
export const formProblem = (form) => form.rows.map(rowProblem).find(Boolean) || "";

// The checklist as sent. A task whose lines are, and were, all ticks sends its words alone.
export function checklistBody(form, task = null) {
  const words = linesIn(form.text);
  if (!asksMore(form) && !(task?.checklist_answers || []).length) return words;
  const rows = new Map(form.rows.map((r) => [r.text, r]));
  return words.map((w) => {
    const r = rows.get(w);
    if (r.kind === "choice") return { text: w, kind: r.kind, choices: choicesIn(r) };
    if (r.kind !== "number") return { text: w, kind: r.kind };
    return {
      text: w, kind: r.kind, ...(r.point_id ? { point_id: r.point_id } : r.unit.trim() ? { unit: r.unit.trim() } : {}),
      ...(number(r.lowest) != null ? { lowest: number(r.lowest) } : {}), ...(number(r.highest) != null ? { highest: number(r.highest) } : {}),
    };
  });
}

// What the lines ask for, in a few words, for the folded line: "2 lines ask for more than a tick".
export function askedSummary(form) {
  const n = form.rows.filter((r) => r.kind !== "tick").length;
  return n === 0 ? "" : n === 1 ? "1 line asks for more than a tick" : `${n} lines ask for more than a tick`;
}

// The checklist in a few words, for a folded card: "4 steps, 2 ask for more than a tick" ("" with none).
export function checklistSummary(form) {
  const n = form.rows.length;
  const more = form.rows.filter((r) => r.kind !== "tick").length;
  return !n ? "" : `${n} ${n === 1 ? "step" : "steps"}${more ? `, ${more} ${more === 1 ? "asks" : "ask"} for more than a tick` : ""}`;
}

// ---- the job's lines ---------------------------------------------------------------------------

const num = (v) => formatDecimals(Number(v), { max: 6 });

// The limits a number should be inside: "at most 4.5 mm/s", "2 to 4 bar" ("" with none).
export function limitsText(ask) {
  const { lowest: lo, highest: hi } = ask || {};
  const unit = ask?.unit || "";
  if (lo != null && hi != null) return `${num(lo)} to ${withUnit(num(hi), unit)}`;
  if (lo != null) return `at least ${withUnit(num(lo), unit)}`;
  return hi != null ? `at most ${withUnit(num(hi), unit)}` : "";
}

// An answer in words: "Passed", "Failed", "7.2 mm/s", or the choice ("" when there's none).
export function answerText(line) {
  const v = line?.answer?.value;
  if (v == null) return "";
  if (line.ask?.kind === "pass_fail") return v === "pass" ? "Passed" : "Failed";
  return line.ask?.kind === "number" ? withUnit(num(v), line.ask.unit || "") : String(v);
}

// What's wrong with a line's answer: it failed, or its number is outside its limits ("" when nothing is).
export function wrongText(line) {
  if (line?.answer?.ok !== false) return "";
  if (line.ask?.kind === "pass_fail") return "Failed.";
  return `${answerText(line)} is outside its limits: it should be ${limitsText(line.ask)}.`;
}

// What's wrong with a number as typed, before it's sent ("" when nothing is).
export function typedProblem(typed) {
  const t = String(typed ?? "").trim();
  if (t === "") return "";
  return Number.isFinite(Number(t)) ? "" : "Enter a number.";
}

// A line of a visit whose task was marked not done isn't being asked for.
const notAsked = (wo) => new Set((wo?.lines || []).filter((l) => l.state === "not_done").map((l) => l.task_id));

// The lines that ask for more than a tick and have no answer: their words, in order.
export function unansweredLines(wo) {
  const off = notAsked(wo);
  return (wo?.checklist || []).filter((c) => c.ask && !c.answer && !off.has(c.task_id)).map((c) => c.text);
}

// The measurements the job's checklist asks for on an open job: read there, so they aren't asked for
// again under Readings and settings.
export function pointsAsked(wo) {
  return new Set((wo?.checklist || []).map((c) => c.ask?.point_id).filter(Boolean));
}

// The repair job for what a line found: the one raised (on the line for good), or the finding to raise it from.
export function lineRepair(wo, line) {
  if (line?.work_order) return { job: line.work_order };
  const found = line?.key && (wo?.follow_ups || []).find((f) => f.key === `check:${line.key}`);
  return found ? { job: found.work_order, key: found.key } : null;
}
