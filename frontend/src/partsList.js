import { typedNumber, ungroup } from "./typedNumber.js";
import { pasteBlock } from "./itemReadings.js";

// Add several… as a list (components/PartsList.jsx): each part's name and, where it's known, its Weibull life,
// a row each, typed or pasted from a spreadsheet. Pure functions, tested in partsList.test.js.

export const PART_COLUMNS = ["name", "alpha", "beta"];
export const MAX_PARTS = 100; // the server's (bulk_setup.MAX_SEVERAL)
const START_ROWS = 5;

const blank = () => ({ name: "", alpha: "", beta: "" });
export const isBlank = (row) => PART_COLUMNS.every((c) => !String(row[c] ?? "").trim());
export const startRows = () => Array.from({ length: START_ROWS }, blank);

// One more blank row whenever the last is typed in, up to the most one go adds.
export function withRoom(rows) {
  return rows.length < MAX_PARTS && !isBlank(rows[rows.length - 1]) ? [...rows, blank()] : rows;
}

const figure = (text) => typedNumber(ungroup(String(text ?? "")));

// A block pasted at a row and a column: it fills right and down from there. A heading row over it (words
// where the figures go) is dropped. {rows, left}: `left` counts what had no box to go in.
export function pastedParts(rows, text, at, col) {
  const block = pasteBlock(text);
  if (!block) return null;
  const from = PART_COLUMNS.indexOf(col);
  const heading = (r) => from + r.length > 1 && r.length > 1 && r.slice(from ? 0 : 1).filter(Boolean).every((c) => Number.isNaN(figure(c)));
  const body = block.length > 1 && heading(block[0]) && !block.slice(1).every(heading) ? block.slice(1) : block;
  const next = [...rows];
  let left = 0;
  body.forEach((cells, i) => {
    cells.forEach((value, j) => {
      if (!value) return;
      const c = PART_COLUMNS[from + j];
      if (!c || at + i >= MAX_PARTS) { left += 1; return; }
      while (next.length <= at + i) next.push(blank());
      next[at + i] = { ...next[at + i], [c]: value };
    });
  });
  return { rows: withRoom(next), left };
}

// What was typed: {parts: [{name, life: {alpha, beta} | null}], problems: {row: text}}. Blank rows are left out.
export function readParts(rows) {
  const parts = [], problems = {}, seen = new Set();
  rows.forEach((row, i) => {
    if (isBlank(row)) return;
    const name = String(row.name || "").trim();
    const alpha = figure(row.alpha), beta = figure(row.beta);
    const key = name.toLowerCase();
    if (!name) problems[i] = "Give the part a name.";
    else if (seen.has(key)) problems[i] = `${name} is here twice: parts side by side need different names.`;
    else if ([alpha, beta].some((v) => v !== null && !(v > 0 && Number.isFinite(v)))) problems[i] = "Its scale and shape are numbers above 0.";
    else if ((alpha === null) !== (beta === null)) problems[i] = `A life needs both: its ${alpha === null ? "scale" : "shape"} is missing.`;
    seen.add(key);
    if (!problems[i]) parts.push({ name, life: alpha === null ? null : { alpha, beta } });
  });
  return { parts, problems };
}

const count = (k, one) => `${k} ${one}${k === 1 ? "" : "s"}`;

// The button's words: "Add 5 parts and 5 life models".
export function addLabel(parts) {
  const lives = parts.filter((p) => p.life).length;
  return `Add ${count(parts.length, "part")}${lives ? ` and ${count(lives, "life model")}` : ""}`;
}

// What was done, in words. `failed`: [{name, why}], the parts whose life wasn't saved.
export function partsDoneText({ added, lives, skipped = [], failed = [] }, parent) {
  const done = `Added ${count(added, "position")}${lives ? ` and ${count(lives, "life model")}` : ""} inside ${parent}.`;
  const there = skipped.length ? ` Already there, left as ${skipped.length === 1 ? "it is" : "they are"}: ${skipped.join(", ")}.` : "";
  const not = failed.length ? ` No life saved for ${failed.map((f) => `${f.name} (${f.why})`).join("; ")}: add it on the part.` : "";
  return done + there + not;
}
