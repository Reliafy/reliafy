// The FME(C)A print view's table (views/FmeaPrint.jsx), from the rows the CSV export writes
// (rcmImport.js): which columns and rows go on the page, and in which order. No React, so it's tested.

import { EXPORT_HEADER, FMEA_HEADER, positionRcmRows } from "./rcmImport.js";

// Where the failure mode sits, then the FME(C)A's own columns.
const PLACE = ["Position", "Function", "Functional failure", "Failure mode"];
// Always on the page, filled in or not: a gap in them is the worksheet's to show. The others go on
// it when any failure mode has them, so the page's width isn't spent on empty columns.
const ALWAYS = new Set(["Position", "Function", "Failure mode", "Severity", "Occurrence", "Detection", "RPN", "Action priority"]);
const PRIORITY = { High: 3, Medium: 2, Low: 1 };

export const ORDERS = [{ value: "tree", label: "As in the tree" }, { value: "first", label: "Highest first" }];

// The export's "Effects" is the end effect: beside the local and next higher ones it says so.
export const printLabel = (h) => (h === "Effects" ? "End effect" : h);

const cell = (row, h) => row[EXPORT_HEADER.indexOf(h)];
const filled = (v) => v != null && v !== "";

// { columns, rows: [{ mode, cells }], left } for a worksheet (GET /positions/{id}/rcm), `left` the
// columns nobody has filled in. Order "first": the scored modes by action priority, then RPN (as the
// tab's Highest first), then those not scored; the functions with no failure mode are left out.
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
  const columns = heads.filter((h) => ALWAYS.has(h) || rows.some((r) => filled(cell(r, h))));
  return {
    columns,
    left: heads.filter((h) => !columns.includes(h)),
    rows: rows.map((r) => ({ mode: Boolean(cell(r, "Failure mode")), cells: columns.map((h) => cell(r, h)) })),
  };
}

// The line under the heading: where the position sits, its tag and the design's revision, then the day.
export function printMeta(sheet, day) {
  const at = sheet?.position || {};
  return [at.inside?.length ? `In ${at.inside.join(" › ")}` : null, at.tag ? `Tag ${at.tag}` : null, at.rev ? `Revision ${at.rev}` : null, day || null]
    .filter(Boolean).join(" · ");
}
