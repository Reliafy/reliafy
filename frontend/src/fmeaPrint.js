// The FME(C)A print view's table (views/FmeaPrint.jsx), from the rows the CSV export writes
// (rcmImport.js): which columns and rows go on the page, and in which order. No React, so it's tested.

import { EXPORT_HEADER, FMEA_HEADER, positionRcmRows } from "./rcmImport.js";

// Where the failure mode sits, then the FME(C)A's own columns.
const PLACE = ["Position", "Function", "Functional failure", "Failure mode"];
// Always on the page, filled in or not: a gap in them is the worksheet's to show. The others go on
// it when any failure mode has them, so the page's width isn't spent on empty columns.
const ALWAYS = new Set(["Position", "Function", "Failure mode", "Severity", "Occurrence", "Detection", "RPN", "Action priority"]);
// The figures behind the criticality are often one rate and one operating time for the whole sheet: a
// column with the same figure on every row is said once over the table instead.
const SAID_ONCE = ["Failure rate", "Time unit", "Rate source", "Operating time"];
const PRIORITY = { High: 3, Medium: 2, Low: 1 };

export const ORDERS = [{ value: "tree", label: "As in the tree" }, { value: "first", label: "Highest first" }];

// The export's "Effects" is the end effect: beside the local and next higher ones it says so.
export const printLabel = (h) => (h === "Effects" ? "End effect" : h);
// The three scores are one figure each: their usual letters head them, spelled out under the table.
const LETTER = { Severity: "S", Occurrence: "O", Detection: "D" };
export const printHead = (h) => LETTER[h] || printLabel(h);
export const LETTERS_NOTE = "S severity, O occurrence, D detection, each 1 to 10. RPN = S × O × D.";

const cell = (row, h) => row[EXPORT_HEADER.indexOf(h)];
const filled = (v) => v != null && v !== "";

// A position's place inside the one the sheet is for: "Pump set 1", not the whole way down to it on every
// row (the sheet's title has the top).
const placeIn = (path, top) => (top && String(path).startsWith(`${top} › `) ? String(path).slice(top.length + 3) : path);

// { columns, rows: [{ place, fn } | { mode, cells }], left, same } for a worksheet (GET /positions/{id}/rcm):
// `left` the columns nobody has filled in, `same` ([{ label, value }]) those said once. In the tree's
// order each function is a heading row, with its position, over its failure modes; order "first" keeps both
// as columns, as its rows mix: the scored modes by action priority, then RPN (as the tab's Highest first), then those not scored,
// without the functions that have no failure mode. An action with no status reads Open, as the tab counts it.
export function printTable(sheet, order = "tree") {
  const all = positionRcmRows(sheet).slice(1).filter((r) => cell(r, "Failure mode") || cell(r, "Function"));
  // A mode with several tasks repeats, one row a task, and the tasks aren't on this page.
  const seen = new Set();
  let rows = all.filter((r) => {
    const key = PLACE.map((h) => cell(r, h)).join("|");
    const again = seen.has(key) && filled(cell(r, "Failure mode")) && !FMEA_HEADER.some((h) => filled(cell(r, h)));
    seen.add(key);
    return !again;
  });
  if (order === "first") {
    const rank = (r) => (PRIORITY[cell(r, "Action priority")] || 0) * 10_000 + (Number(cell(r, "RPN")) || 0);
    rows = rows.filter((r) => cell(r, "Failure mode")).sort((a, b) => rank(b) - rank(a));
  }
  // An account with the FME(C)A alone writes no functional failures (the RCM's level).
  const own = FMEA_HEADER.flatMap((h) => (h === "Next higher effect" ? [h, "Effects"] : [h]));
  const heads = [...PLACE, ...own].filter((h) => !(sheet?.fmea_only && h === "Functional failure"));
  const value = (r, h) => (h === "Action status" && !filled(cell(r, h)) && filled(cell(r, "Recommended action")) ? "Open" : cell(r, h));
  const modes = rows.filter((r) => cell(r, "Failure mode"));
  const once = modes.length < 2 ? [] : SAID_ONCE.filter((h) => filled(cell(modes[0], h)) && modes.every((r) => cell(r, h) === cell(modes[0], h)));
  const shown = heads.filter((h) => ALWAYS.has(h) || rows.some((r) => filled(value(r, h))));
  const top = sheet?.position?.name || sheet?.positions?.[0]?.name || "";
  const grouped = order !== "first";
  const several = new Set(rows.map((r) => cell(r, "Position"))).size > 1;
  const columns = shown.filter((h) => !once.includes(h) && !(grouped && (h === "Position" || h === "Function")));
  const out = [];
  let at = null;
  for (const r of rows) {
    const place = cell(r, "Position");
    const own = [place, cell(r, "Function")].join("|");
    if (grouped && own !== at) out.push({ place: several ? placeIn(place, top) : "", fn: cell(r, "Function") || "Under no function" });
    at = own;
    out.push({ mode: Boolean(cell(r, "Failure mode")), cells: columns.map((h) => (h === "Position" ? placeIn(place, top) : value(r, h))) });
  }
  return {
    columns,
    left: heads.filter((h) => !shown.includes(h)),
    same: once.map((h) => ({ label: h, value: cell(modes[0], h) })),
    rows: out,
  };
}

// The line under the heading: where the position sits, its tag and the design's revision, then the day.
export function printMeta(sheet, day) {
  const at = sheet?.position || {};
  return [at.inside?.length ? `In ${at.inside.join(" › ")}` : null, at.tag ? `Tag ${at.tag}` : null, at.rev ? `Revision ${at.rev}` : null, day || null]
    .filter(Boolean).join(" · ");
}
