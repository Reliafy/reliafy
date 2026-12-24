import { saveBlob } from "./download.js";
import { roundSig } from "./format.js";

// CSV export helpers shared by the pages that download a table.

// Text a spreadsheet would read as a formula: a leading = + - @, or a tab /
// carriage return before one. Such cells are prefixed with ' so the
// spreadsheet shows them as text. Numbers are left as they are.
const FORMULA_START = /^[=+\-@\t\r]/;

export function csvCell(v) {
  let s = String(v ?? "");
  if (typeof v === "string" && FORMULA_START.test(s)) s = `'${s}`;
  return /[",\n\r]/.test(s) ? `"${s.replaceAll('"', '""')}"` : s;
}

export function toCsv(rows) {
  return rows.map((r) => r.map(csvCell).join(",")).join("\n");
}

// The cells and the text of a Maintenance export, which can be imported again: as the server writes
// its own (excel.py's download_cell), so text that's only a number ("-5", a tag) goes in as it is
// too. The import takes the ' off again where this puts one, and every name comes back as entered.
const ONLY_A_NUMBER = /^[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?$/;
export const sheetCell = (v) => (typeof v === "string" && ONLY_A_NUMBER.test(v) ? v : csvCell(v));
export const sheetCsv = (rows) => rows.map((r) => r.map(sheetCell).join(",")).join("\n");

// A number for an export: 4 significant figures, like the screen, so a
// spreadsheet gets 1 rather than 0.9999999999999997 (floating-point noise
// read as precision). Kept a plain number (no thousands separators) so it
// stays a number in the spreadsheet; anything else is passed through.
// Just under 1 the figures count from what's left of it: a reliability of
// 0.99998123 isn't 1, and someone may take it from 1.
export function csvNumber(v, sig = 4) {
  const left = typeof v === "number" ? 1 - v : 1;
  if (left < 0.01 && left > 1e-12) {
    const scale = 10 ** (sig - 1 - Math.floor(Math.log10(left)));
    return Math.round(v * scale) / scale;
  }
  return roundSig(v, sig);
}

// A file name for a download: the thing's name, with characters a file name
// can't hold removed, then what's in it ("reliability curve", not said twice
// when the name ends with it), then .csv. Every downloaded file is named this
// way; ``ext`` for one that isn't a CSV. A long dash becomes a plain one: a browser on a system that isn't
// set to UTF-8 drops the whole name for one ("Pumps — seals forecast.csv" was saved as "download").
export function csvFileName(name, what = "", ext = "csv") {
  // eslint-disable-next-line no-control-regex
  const clean = (v) => String(v ?? "").replace(/[\\/:*?"<>|\u0000-\u001f]+/g, "").replace(/[\u2010-\u2015\u2212]/g, "-").replace(/\s+/g, " ").trim();
  const stem = clean(name).replace(/\.+$/, "");
  const holds = clean(what);
  const said = ` ${stem}`.toLowerCase().endsWith(` ${holds}`.toLowerCase());
  return `${[stem, said ? "" : holds].filter(Boolean).join(" ") || "download"}.${ext}`;
}

// The one way the app saves a table it already has as a CSV file ("Download
// CSV"). ``rows`` is [[header…], [cell…], …]; numbers go in as they are, at
// full precision (String(n) gives the shortest text that reads back to the
// same number), so a spreadsheet gets what the page computed, not the
// rounded figures on screen. A UTF-8 byte-order mark goes first so Excel
// reads units such as "°C" and "λ" correctly.
// text: how the rows are written (sheetCsv for a Maintenance export).
export function downloadCsv(rows, filename, text = toCsv) {
  if (typeof document === "undefined") return filename;
  const blob = new Blob(["﻿" + text(rows) + "\n"], { type: "text/csv;charset=utf-8" });
  saveBlob(blob, filename, { append: true, revokeAfterMs: 1000 });
  return filename;
}
