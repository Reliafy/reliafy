// Reliafy Maintenance: names and titles are short labels (at most 200
// characters, as the server checks them); longer detail has a field of its own.
import { formatCount } from "./format.js";

export const SHORT_TEXT = 200;
export const LONG_TEXT = 4000; // descriptions, notes, reasons

// Characters as the server counts them: trimmed, by code point (an emoji is one).
export function textLength(value) {
  return Array.from(String(value ?? "").trim()).length;
}

export function tooLong(value, max = SHORT_TEXT) {
  return textLength(value) > max;
}

// The note under an input nearing or past its limit, or null while it's well
// within it: {text, over}. `hint` says where longer detail goes.
export function lengthNote(value, max = SHORT_TEXT, hint = "") {
  const n = textLength(value);
  if (n <= max * 0.8) return null;
  if (n <= max) return { text: `${n} / ${max} characters`, over: false };
  return { text: `${n} / ${max} characters: shorten it${hint ? ` and ${hint}` : ""}.`, over: true };
}

// Where the detail goes instead, for the length note.
export const TASK_HINT = "put the detail in the instructions";
export const DESCRIPTION_HINT = "put the detail in the description";

// A live character counter for a box with a soft limit (a function's text):
// {n, max, text, tone, over, blocked, message}. `tone`: "" well within it,
// "near" (amber) in its last tenth, "over" (red) past it. A text saved before
// the limit (`before`) that's longer stays as it is and can still be edited,
// but a change to it can't be saved until it's within the limit (`blocked`);
// a new text (no `before`) can't be saved past it either.
export function charCount(value, { max = SHORT_TEXT, before = null } = {}) {
  const n = textLength(value);
  const over = n > max;
  const near = !over && n >= Math.ceil(max * 0.9);
  const changed = before == null || String(value ?? "").trim() !== String(before ?? "").trim();
  const fmt = (x) => formatCount(x);
  return {
    n,
    max,
    text: `${fmt(n)} / ${fmt(max)}`,
    tone: over ? "over" : near ? "near" : "",
    over,
    blocked: over && changed,
    message: over ? `Shorten it to ${fmt(max)} characters or fewer${changed ? " to save the change" : ""} (it's ${fmt(n)}).` : "",
  };
}

// "Replace at age" (Derryn, 12 Nov 2026: one name for it everywhere): the work orders count it from the
// last time it was done or the item was replaced, as the RBD's age replacement does.
export const AGE_NOTE = "Replace at age: counted from when it was last done, and a new item fitted (after a failure, say) " +
  "restarts the count. In a package on fixed dates it's done on the package's dates instead.";

// Why a form's Create (or, with `todo`, its Save) is greyed, in words beside it ("" when nothing's
// missing), naming the field: a name not given, or one too long.
export function nameMissing(value, what = "it", todo = "create it") {
  if (!textLength(value)) return `Give ${what} a name to ${todo}.`;
  return lengthMissing(value, "the name") || "";
}

// The same for any box typed past its limit ("Shorten the details to 4,000 characters."), or null.
export function lengthMissing(value, what, max = SHORT_TEXT) {
  return tooLong(value, max) ? `Shorten ${what} to ${formatCount(max)} characters.` : null;
}
