// A work package's work order: its lines (one per task), each answered Done,
// Done with a problem or Not done, saved at once (PUT …/lines/:task_id), and
// what closing it sends. Pure functions, tested in packageLines.test.js.
import { failureModeBody, failureModeNamed, failureModeReady } from "./maintenanceModes.js";
import { dayText } from "./measuringPoint.js";
import { rootCauseLabel } from "./failureReports.js";

export const LINE_CHOICES = [
  { value: "done", label: "Done" },
  { value: "problem", label: "Done with a problem" },
  { value: "not_done", label: "Not done" },
];

// What a choice asks for before it's saved: a reason (not done) or a note (a problem).
export const choiceAsks = (choice) =>
  choice === "not_done" ? "Why not?" : choice === "problem" ? "What was wrong?" : null;

// What a problem was, as an inspection records it: found failed and degraded are findings at the
// line's position, so the life data has them; anything else (a missing label) is only noted.
export const PROBLEM_FINDINGS = [
  { value: "found_failed", label: "Found failed" },
  { value: "degraded", label: "Degraded" },
  { value: "other", label: "Something else" },
];
const FINDING_WORDS = { found_failed: "Found failed", degraded: "Degraded" };

// Whether saying why makes sense: something that failed or was on its way to.
export const asksCause = (found) => found in FINDING_WORDS;

// Whether naming a failure mode makes sense: a finding, at a position (a line on a place has none).
export const asksMode = (line, found) => found in FINDING_WORDS && Array.isArray(line?.failure_modes);

// A line's answer as it starts being written: its saved words, finding and failure mode when that's
// the choice saved, else blank, but for the failure mode a problem most likely is: the one its task is for.
export function draftOf(line, choice) {
  if (choice !== lineChoice(line)) {
    return { choice, text: "", found: "", mode: choice === "problem" && line.failure_mode_id ? { choice: `id:${line.failure_mode_id}`, typed: "" } : null };
  }
  const f = line.finding || {};
  const mode = f.failure_mode_id ? { choice: `id:${f.failure_mode_id}`, typed: "" }
    : f.failure_mode_text ? { choice: "new", typed: f.failure_mode_text } : null;
  return { choice, text: lineText(line), found: choice === "problem" ? findingOf(f) : "", mode, ...(f.cause ? { cause: f.cause } : {}) };
}

// A saved finding as one of the answers above ("" for a replacement or repair saved another way).
const findingOf = (f) => (f.kind === "inspect" && f.finding in FINDING_WORDS ? f.finding : f.kind === "other" ? "other" : "");

// Whether an answer says enough to save: a reason; for a problem, what it was, and in words unless
// its failure mode is named.
export function draftReady(d) {
  const words = !!String(d?.text || "").trim();
  if (d?.choice !== "problem") return words;
  if (!d.found || !failureModeReady(d.mode)) return false;
  return words || (d.found !== "other" && failureModeNamed(d.mode));
}

// The lines grouped by where they are (a position or a location), in the order they come.
export function groupLines(lines) {
  const groups = [];
  const at = new Map();
  for (const line of lines || []) {
    const s = line.subject;
    const key = s ? `${s.kind}:${s.id}` : "";
    if (!at.has(key)) {
      at.set(key, { key, subject: s || null, lines: [] });
      groups.push(at.get(key));
    }
    at.get(key).lines.push(line);
  }
  return groups;
}

// A line's saved answer as a choice ("" for not answered yet).
export const lineChoice = (line) => (["done", "problem", "not_done"].includes(line?.state) ? line.state : "");

// The words saved with a line's answer: the reason, or the problem's note.
export const lineText = (line) =>
  line?.state === "not_done" ? line.reason || "" : line?.state === "problem" ? line.finding?.notes || "" : "";

// A saved answer in words, under its line: "Not done: no access", "Found failed: Seal leaks. Dripping",
// "Problem: cracked glass" ("" when there's nothing to say).
export function lineSaid(line) {
  const text = lineText(line);
  if (line?.state !== "problem") return text && `Not done: ${text}`;
  const f = line.finding || {};
  const mode = (line.failure_modes || []).find((m) => m.id === f.failure_mode_id)?.text || f.failure_mode_text || "";
  const said = [mode, text, f.cause && `Cause: ${rootCauseLabel(f.cause).toLowerCase()}`].filter(Boolean).join(". ");
  const what = f.kind === "inspect" ? FINDING_WORDS[f.finding] : "";
  return what ? (said ? `${what}: ${said}` : what) : said && `Problem: ${said}`;
}

// The body that marks a line: a reason for not done; for a problem, a finding at the line's position
// (recorded when it closes): an inspection's, found failed or degraded and by which failure mode, or
// for something else the note alone.
export function markBody(choice, text = "", { found = "other", mode = null, cause = "" } = {}) {
  const t = String(text || "").trim();
  if (choice === "done") return { state: "done" };
  if (choice === "not_done") return { state: "not_done", reason: t };
  if (choice !== "problem") return { state: "todo" };
  if (!(found in FINDING_WORDS)) return { state: "problem", finding: { kind: "other", notes: t } };
  const named = Object.fromEntries(Object.entries(failureModeBody(mode)).filter(([, v]) => v));
  return { state: "problem", finding: { kind: "inspect", finding: found, ...named, ...(cause ? { cause } : {}), notes: t } };
}

// Lines with no answer yet: their names, in order, with where when another line has the same name
// ("Grease bearings on Pump A").
export function unanswered(lines) {
  const names = (lines || []).map((l) => l.name);
  return (lines || []).filter((l) => !lineChoice(l))
    .map((l) => (l.subject?.name && names.indexOf(l.name) !== names.lastIndexOf(l.name) ? `${l.name} on ${l.subject.name}` : l.name));
}

// What the Close button says while lines are unanswered (null once all are).
export function closeBlocker(lines) {
  const left = unanswered(lines);
  if (left.length === 0) return null;
  return left.length === 1 ? "Answer 1 more line to close" : `Answer ${left.length} more lines to close`;
}

// The close body: what was done, and on a package's work order, each line not done with its reason.
// `restarts`: what was ticked and chosen about other planned work (restarts.js), only when something was.
export function closePayload({ actions = [], on, notes = "", readings = [], lines = null, restarts }) {
  const body = { actions, on, notes, readings, ...(restarts ? { restarts } : {}) };
  if (lines) {
    body.not_done = lines.filter((l) => l.state === "not_done")
      .map((l) => ({ task_id: l.task_id, reason: l.reason || "" }));
  }
  return body;
}

// A line taken off before the work started, as the plan changed: "Change the oil was taken off on 23 Dec 2026: the plan changed."
export function takenOffText(x) {
  const why = (x.reason || "").trim().replace(/\.$/, "");
  return `${x.name} was taken off on ${dayText(x.on)}${why ? `: ${why[0].toLowerCase()}${why.slice(1)}` : ""}.`;
}
