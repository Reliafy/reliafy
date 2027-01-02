// Readings that look wrong, on upload of degradation or measurement data (and exact repeated rows in
// life data with an item column: lifeRepeatsChecked)
// (CMA-J06: an inch reading among millimetres and a repeated row went in
// silently and moved a projection by 7 years). Said, never fixed silently:
// the dialog offers to leave the rows out, or to convert an inch value.
// Pure, so `node --test src/` covers it.
import { readSheet } from "./datasetSplit.js";
import { roundSig } from "./format.js";

//: A reading this many times larger or smaller than its item's usual value is out of scale (a 25.4×
//: inch slip is past it; a real trend over a survey isn't).
export const SCALE_FACTOR = 10;
const INCH = 25.4;

const num = (v) => {
  const t = String(v ?? "").trim();
  if (!t) return null;
  const n = Number(t);
  return Number.isFinite(n) ? n : null;
};

const median = (vals) => {
  const s = [...vals].sort((a, b) => a - b);
  const k = Math.floor(s.length / 2);
  return s.length % 2 ? s[k] : (s[k - 1] + s[k]) / 2;
};

// { duplicates, repeated, scale } for the file's text: ``duplicates`` the rows (data
// rows counted from 1) that repeat an earlier row exactly, ``repeated`` the items (``i``) on them; ``scale`` the
// readings of ``m`` more than SCALE_FACTOR times off the median of their
// item's (``i``; none: every row one item) other readings: [{ row, item,
// value, typical, factor, inches }] (``inches``: the value × 25.4 is in line,
// a reading in inches among millimetres). An item needs 3 readings or more.
export function suspectReadings(text, { noHeader = false, i = "", m = "" } = {}) {
  const sheet = readSheet(text, noHeader);
  const seen = new Set();
  const duplicates = [];
  sheet.rows.forEach((r, k) => {
    const key = JSON.stringify(r.map((c) => String(c ?? "").trim()));
    if (seen.has(key)) duplicates.push(k + 1);
    else seen.add(key);
  });
  const scale = [];
  const ki = i ? sheet.header.indexOf(i) : -1;
  const repeated = ki < 0 ? [] : [...new Set(duplicates.map((k) => String(sheet.rows[k - 1][ki] ?? "").trim()).filter(Boolean))];
  const km = m ? sheet.header.indexOf(m) : -1;
  if (km >= 0) {
    const byItem = new Map();
    sheet.rows.forEach((r, k) => {
      const v = num(r[km]);
      if (v == null || v === 0) return;
      const item = ki >= 0 ? String(r[ki] ?? "").trim() : "";
      if (!byItem.has(item)) byItem.set(item, []);
      byItem.get(item).push({ row: k + 1, value: v });
    });
    for (const [item, list] of byItem) {
      if (list.length < 3) continue;
      for (const one of list) {
        const others = list.filter((o) => o !== one).map((o) => o.value);
        const typical = median(others);
        if (!typical || Math.sign(typical) !== Math.sign(one.value)) continue;
        const factor = Math.max(one.value / typical, typical / one.value);
        if (factor <= SCALE_FACTOR) continue;
        const inches = Math.abs((one.value * INCH) / typical - 1) < 0.25;
        scale.push({ row: one.row, item, value: one.value, typical, factor, inches });
      }
    }
  }
  return { duplicates, repeated, scale };
}

// Whether a life table's exact repeated rows are checked on upload (NEW-J14): life data (x, or a range
// xl) whose rows carry an item's id (i). Without an id, two units that failed at the same time are two
// identical rows and nothing's wrong, so they aren't flagged. The out-of-scale check stays with
// readings (m).
export function lifeRepeatsChecked(reading) {
  return !!(reading && !reading.m && (reading.x || reading.xl) && reading.i);
}

// Quoted only where a cell needs it (never the export's formula guard).
const cell = (v) => (/[",\n\r]/.test(v) ? `"${v.replaceAll('"', '""')}"` : v);
export const writeCsv = (header, rows) => [header, ...rows].map((r) => r.map((v) => cell(String(v ?? ""))).join(",")).join("\n");

// Values pasted as a table, as the CSV the upload form reads: a spreadsheet's copy comes in tabs. Text
// that has none is CSV already, or one column.
export function pastedAsCsv(text) {
  const lines = String(text || "").split(/\r?\n/).filter((l) => l.trim());
  if (!lines.some((l) => l.includes("\t"))) return lines.join("\n");
  const [header, ...rows] = lines.map((l) => l.split("\t").map((v) => v.trim()));
  return writeCsv(header, rows);
}

// A saved dataset's table (its columns and rows, as GET /api/datasets/:id/rows gives them) as CSV
// text without the rows that repeat an earlier row exactly: { text, left }. For the dataset page's
// "Save a copy without the repeated rows" (NEW-J14); the dataset itself never changes.
export function csvWithoutRepeats(columns, rows) {
  const seen = new Set();
  const kept = [];
  for (const r of rows || []) {
    const key = JSON.stringify(r.map((c) => String(c ?? "").trim()));
    if (seen.has(key)) continue;
    seen.add(key);
    kept.push(r);
  }
  return { text: writeCsv(columns, kept), left: (rows || []).length - kept.length };
}

// The text without the given data rows (counted from 1): { text, left }.
export function withoutRows(text, rows, noHeader = false) {
  const sheet = readSheet(text, noHeader);
  const drop = new Set(rows || []);
  const kept = sheet.rows.filter((_, k) => !drop.has(k + 1));
  return { text: writeCsv(sheet.header, kept), left: sheet.rows.length - kept.length };
}

// The text with column ``m`` of the given data rows multiplied by 25.4 (inches to millimetres):
// { text, changed }.
export function inchesToMm(text, rows, m, noHeader = false) {
  const sheet = readSheet(text, noHeader);
  const km = sheet.header.indexOf(m);
  const fix = new Set(rows || []);
  let changed = 0;
  const out = sheet.rows.map((r, k) => {
    const v = num(r[km]);
    if (km < 0 || !fix.has(k + 1) || v == null) return r;
    changed += 1;
    const next = [...r];
    next[km] = String(roundSig(v * INCH, 12));
    return next;
  });
  return { text: writeCsv(sheet.header, out), changed };
}

// A readings table with no reading yet (a dataset's measurements part: the unit's id, its age, the value
// read, as its hint says): the roles to check, { i, m }: the first column as the unit, the last column of
// numbers after the age as the value. Empty when it has fewer than three columns.
export function partRoles(text, noHeader = false) {
  const sheet = readSheet(text, noHeader);
  const cols = sheet.header;
  if (cols.length < 3) return { i: "", m: "" };
  const numeric = (k) => {
    const vals = sheet.rows.map((r) => String(r[k] ?? "").trim()).filter(Boolean);
    return vals.length > 0 && vals.every((v) => Number.isFinite(Number(v)));
  };
  const m = [...cols.keys()].slice(2).reverse().find(numeric);
  return { i: cols[0], m: m == null ? "" : cols[m] };
}
