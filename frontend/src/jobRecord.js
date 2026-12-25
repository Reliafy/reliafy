// A job's record: who did each thing on it, what it says of a close that was put right, and the form that puts one
// right (components/JobRecord.jsx, CorrectClose.jsx; backend/maintenance/who_did.py, close_corrections.py). Pure
// functions, tested in jobRecord.test.js.
import { formatDate } from "./dates.js";

const day = (iso) => (iso ? formatDate(iso) : "");
const capital = (text) => (text ? text[0].toUpperCase() + text.slice(1) : "");
const listed = (words) => (words.length < 2 ? words.join("") : `${words.slice(0, -1).join(", ")} and ${words.at(-1)}`);

// Who, and the day, beside what they did: "Sam Lee, 25 Dec 2026". "" when nobody is named.
export const byText = (name, on) => (name ? [name, day(on)].filter(Boolean).join(", ") : "");

// A job's note as it stands, in the pieces it was written in: [{text, by}], each with who and the day.
export const notesOf = (wo) => (wo.note_lines || []).map((n) => ({ text: n.text, by: byText(n.by_name, n.on) || day(n.on) }));

// Who ticked a checklist's line, or answered it.
export function lineBy(line) {
  if (line?.answer) return byText(line.answer.by_name, line.answer.on);
  return line?.done ? byText(line.done_by_name, line.done_on) : "";
}

// "closed 25 Dec 2026 by Sam Lee", for the page's head.
export const endedText = (wo) => (wo.closed ? `${wo.status === "cancelled" ? "cancelled" : "closed"} ${day(wo.closed)}${wo.closed_by_name ? ` by ${wo.closed_by_name}` : ""}` : "");

// Each time a close was put right or undone, the first first: "Corrected 27 Dec 2026 by Alex Reed: it was repaired,
// not replaced. Why: the wrong box was ticked."
export function correctionLines(wo) {
  return (wo.corrections || []).map((c) => {
    const what = c.how === "reopened" ? "Closed by mistake, and opened again" : "Close corrected";
    const said = (c.words || []).join("; ");
    return `${what} ${day(c.on)}${c.by_name ? ` by ${c.by_name}` : ""}${said ? `: ${said}` : ""}. Why: ${c.reason}${/[.!?]$/.test(c.reason) ? "" : "."}`;
  });
}

// ---- the form that puts a close right ------------------------------------------------------------------

const kindOf = (a) => (a.kind === "inspect" && a.finding === "ok" && !a.failure_mode_id ? "checked" : a.kind);

// The form as it opens: what the job was closed with (GET close-answers). type: the job's.
export function startCorrecting(read, type) {
  return {
    how: read.can ? "correct" : "notes", reason: "", on: read.answers.on, notes: read.answers.notes || "",
    actions: read.answers.actions.map((a) => ({
      kind: kindOf(a), failed: a.kind === "replace" ? a.reason === "failure" : type === "corrective" ? null : false,
      reason: a.reason, finding: a.finding || "", where: a.position_id || "", cause: a.cause || "", notes: a.notes || "",
      mode: { choice: a.failure_mode_id ? `id:${a.failure_mode_id}` : "", typed: "" },
      kept: a.item_id ? { id: a.item_id, name: read.names?.[a.item_id] || "the item recorded" } : null,
      part_id: a.part_id || "", from: a.from_location_id || "", quantity: a.quantity ?? null,
    })),
  };
}

// Why it can't be sent yet, in words, or null. blocker: what an action still needs (WorkActions.jsx); problem: what's
// wrong with the answers about work required by law (LegalParts.jsx).
export function correctingMissing(form, read, blocker, changed, problem = null) {
  if (form.how === "correct" && !form.on) return "Give the day it was done.";
  if (form.how === "correct" && blocker) return `${blocker}.`;
  if (form.how !== "reopen" && problem) return problem;
  if (form.how !== "reopen" && !changed) return "Nothing is different yet.";
  return form.reason.trim() ? null : "Say why, for the job's history.";
}

// What's sent. The server leaves out what's the same as before. legal: legalWork.js legalPutRight's, null when it's as it was.
export function correctionBody(form, bodies, legal = null) {
  const reason = form.reason.trim();
  const said = { reason, notes: form.notes, ...(legal ? { legal } : {}) };
  return form.how === "notes" ? said : { ...said, on: form.on, actions: bodies };
}

// What else changed with it, for a line on the page once it's saved: "" when nothing did.
export function followedText(done) {
  const number = (x) => `#${x.number}`;
  const said = [];
  if (done?.cancelled?.length) {
    said.push(`${listed(done.cancelled.map(number))} ${done.cancelled.length === 1 ? "was" : "were"} raised from the old answer and nobody had started ${done.cancelled.length === 1 ? "it, so it's" : "them, so they're"} cancelled. ${done.cancelled.length === 1 ? "A new one is" : "New ones are"} raised when the work is due`);
  }
  if (done?.left?.length) {
    said.push(`${listed(done.left.map(number))} ${done.left.length === 1 ? "was" : "were"} raised from the old answer and ${done.left.length === 1 ? "has" : "have"} been worked on, so ${done.left.length === 1 ? "it's" : "they're"} left as ${done.left.length === 1 ? "it is" : "they are"}. Check ${done.left.length === 1 ? "its date" : "their dates"}`);
  }
  if (done?.items_retired?.length) {
    said.push(`${capital(listed(done.items_retired.map((x) => x.name)))}, recorded as fitted when it wasn't, ${done.items_retired.length === 1 ? "is" : "are"} retired`);
  }
  return said.map((x) => `${x}.`).join(" ");
}
