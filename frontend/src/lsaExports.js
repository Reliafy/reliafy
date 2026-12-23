// What the tasks need, as tables to hand over (the Maintenance tab's "…" on any row):
//   needsCsv   one row for each thing each task needs (a trade, a tool, a spare, a consumable), with the
//              quantity and its unit in columns of their own: the layout a logistics database reads.
//   toolsCsv   the support equipment list: each tool once, with the tasks that use it and how often a year.
//   partsCsv   the parts list a provisioning list starts from: every part with how many go into one, its
//              price, and what the planned tasks use of it in a year.
// Each is its rows (needsRows, toolsRows, partsRows) as CSV; the rows go in one workbook too (supportSheets).
// The table itself, a row a task with what it needs named in one cell, is lsaTab.js's lsaRows.
import { csvNumber, toCsv } from "./csv.js";
import { cellText, lsaRows, modeLine, yearlyCount } from "./lsaTab.js";

// Why a task has no yearly count, in the column that would hold it.
export function timesAYear(t) {
  if (t.on_event) return "on event";
  const n = yearlyCount(t);
  return n == null ? "by use" : csvNumber(n);
}

const KINDS = [["labour", "Labour"], ["tools", "Tool"], ["spares", "Spare"], ["consumables", "Consumable"]];

// One thing a task needs, as {number, name, quantity, unit, people, hours, cost}. Labour's quantity is
// its person-hours; a tool with no quantity written is one.
function needLine(kind, x, t) {
  if (kind === "labour") {
    const people = x.people || 1;
    return { name: x.trade || t.trade || "", quantity: people * (x.hours || 0), unit: "h", people, hours: x.hours ?? "" };
  }
  const quantity = x.qty ?? 1;
  if (kind === "spares") {
    return { number: x.part_number || "", name: x.name || "", quantity, unit: "each",
             cost: x.unit_cost != null ? x.unit_cost * quantity : "" };
  }
  return { name: x.name || "", quantity, unit: x.unit || (kind === "tools" ? "each" : ""), cost: x.cost ?? "" };
}

export const NEED_COLUMNS = ["Position", "In", "Failure mode", "Function › failure", "Task", "Kind", "Interval", "Times a year",
  "Need", "Part number", "Name", "Quantity", "Unit", "People", "Hours each", "Quantity a year", "Cost each time"];

export function needsRows(tasks) {
  const num = (v) => (typeof v === "number" ? csvNumber(v) : v ?? "");
  const rows = tasks.flatMap((t) => {
    const a = yearlyCount(t);
    const task = [t.subject?.name || "", t.subject?.within || "", (t.modes || []).map((m) => m.text).filter(Boolean).join("; "),
      modeLine(t.modes?.[0]), t.name || "", cellText(t, "kind"), cellText(t, "interval"), timesAYear(t)];
    const lines = KINDS.flatMap(([kind, word]) => (t.resources?.[kind] || []).map((x) => {
      const l = needLine(kind, x, t);
      // A tool is used again next time: what a year asks of it is how often it's used (the tools list).
      const year = a == null || kind === "tools" ? "" : num(l.quantity * a);
      return [...task, word, l.number || "", l.name, num(l.quantity), l.unit, l.people ?? "", num(l.hours), year, num(l.cost)];
    }));
    // A task with nothing recorded yet keeps a row, so it isn't lost from the hand-over.
    return lines.length ? lines : [[...task, "Nothing recorded", ...Array(8).fill("")]];
  });
  return [NEED_COLUMNS, ...rows];
}
export const needsCsv = (tasks) => toCsv(needsRows(tasks));

// Each tool once, whatever its capitals: {name, qty (the most any one task needs), a year's uses, the
// tasks with no yearly count, the tasks}.
export function toolRows(tasks) {
  const by = new Map();
  for (const t of tasks) {
    for (const x of t.resources?.tools || []) {
      const key = x.name.trim().toLowerCase();
      const row = by.get(key) || { name: x.name, qty: 0, uses: 0, uncounted: 0, tasks: [], positions: new Set() };
      row.qty = Math.max(row.qty, x.qty ?? 1);
      const a = yearlyCount(t);
      if (a == null) row.uncounted += 1; else row.uses += a;
      row.tasks.push(t.name);
      if (t.subject?.name) row.positions.add(t.subject.name);
      by.set(key, row);
    }
  }
  return [...by.values()].sort((a, b) => a.name.localeCompare(b.name, "en", { sensitivity: "base", numeric: true }));
}

export const TOOL_COLUMNS = ["Tool", "Needed at once", "Uses a year", "Tasks with no yearly count", "Used by", "On"];

export function toolsRows(tasks) {
  return [TOOL_COLUMNS, ...toolRows(tasks).map((r) => [
    r.name, csvNumber(r.qty), r.uses ? csvNumber(r.uses) : r.uncounted ? "" : 0, r.uncounted || "",
    [...new Set(r.tasks)].join("; "), [...r.positions].join("; ")])];
}
export const toolsCsv = (tasks) => toCsv(toolsRows(tasks));

export const PART_COLUMNS = ["Level", "Part number", "Name", "Manufacturer", "Quantity in one", "Unit", "Cost each",
  "Planned use a year in one", "Tasks that use it"];

// structure: a part's (GET /api/maintenance/parts/{id}/structure). tasks: its design's (the task table),
// null where there's no design to read them from. Planned use is blank, never 0, then and for a part no planned
// task uses: a 0 read as "none needed", for a pump that is replaced when it fails. "No planned task" says which.
export function partsRows(structure, tasks = null) {
  const use = new Map();
  for (const t of tasks || []) {
    for (const x of t.resources?.spares || []) {
      if (!x.part_id) continue;
      const row = use.get(x.part_id) || { year: 0, uncounted: false, tasks: new Set() };
      const a = yearlyCount(t);
      if (a == null) row.uncounted = true; else row.year += a * (x.qty ?? 1);
      row.tasks.add(t.name);
      use.set(x.part_id, row);
    }
  }
  return [PART_COLUMNS, ...(structure?.rollup || []).map((p) => {
    const u = use.get(p.id);
    // Only by use, or on an event: used, with no yearly figure to give.
    const year = !tasks ? "" : u ? (u.year || !u.uncounted ? csvNumber(u.year) : "by use") : "";
    return [p.level || "", p.part_number, p.name || "", p.manufacturer || "", csvNumber(p.total), p.unit || "each",
      p.unit_cost ?? "", year, u ? [...u.tasks].join("; ") : tasks ? "No planned task" : ""];
  })];
}
export const partsCsv = (structure, tasks = null) => toCsv(partsRows(structure, tasks));

// Everything the tabs export of a position and what's inside it, a sheet each: the tasks, what they need,
// the support equipment, the failure modes (the RCM's columns and the FME(C)A's, as either tab's file has
// them) and, on a product, its parts list. `modes`: the worksheet's rows (rcmImport.js worksheetRows).
export function supportSheets({ tasks, modes, structure = null }) {
  return [
    { name: "Tasks", rows: lsaRows(tasks) },
    { name: "Needs", rows: needsRows(tasks) },
    { name: "Support equipment", rows: toolsRows(tasks) },
    { name: "RCM and FMECA", rows: modes },
    structure && { name: "Parts list", rows: partsRows(structure, tasks) },
  ].filter(Boolean);
}
