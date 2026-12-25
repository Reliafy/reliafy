// Many parts at once (#1007): the words and checks of the Summary panel's Add several… and Fit
// every empty position… forms (components/BulkSetup.jsx). Pure functions, tested in
// bulkSetup.test.js.
import { formatCount } from "./format.js";

const n = (k, one, many = `${one}s`) => `${formatCount(k || 0)} ${k === 1 ? one : many}`;

// The names a pattern makes, as the server makes them ("{n}" the number; without it the number
// goes at the end), for the line under the field while typing.
export function severalNames(pattern, count, start = 1) {
  const p = String(pattern || "").trim();
  const k = Number(count);
  const s = Number(start === "" || start == null ? 1 : start);
  if (!p || !Number.isInteger(k) || k < 1 || !Number.isInteger(s) || s < 0) return [];
  const withN = p.includes("{n}") ? p : `${p} {n}`;
  return Array.from({ length: Math.min(k, 100) }, (_, i) => withN.split("{n}").join(String(s + i)));
}

// "Motor 1, Motor 2 … Motor 8" (the first two and the last).
export function namesLine(names) {
  if (!names.length) return "";
  if (names.length <= 3) return names.join(", ");
  return `${names[0]}, ${names[1]} … ${names[names.length - 1]}`;
}

// What's missing before Check can run (null: nothing): named, so a greyed button says why.
export function severalMissing(pattern, count) {
  if (!String(pattern || "").trim()) return "Give the names, e.g. Motor {n}.";
  const k = Number(count);
  if (!Number.isInteger(k) || k < 1 || k > 100) return "Say how many: 1 to 100.";
  return null;
}
export function fitAllMissing(on) {
  return on ? null : "Give the date the parts went in.";
}

export const severalDoneText = (count, parent) => `Added ${n(count, "position")} inside ${parent}.`;
export const fitAllDoneText = (count, on) => `Fitted ${n(count, "new item")}, each in from ${on}.`;
export const undoneText = (count, what) => `Undone: ${n(count, what)} taken back.`;

// Where Fit every empty position… is offered: a position or place (not a product's design) with
// positions inside it.
export function offersFitAll(r, { design = false } = {}) {
  return !!r && !design && (r.type === "pos" || r.type === "loc") && (r.kids || []).length > 0;
}
