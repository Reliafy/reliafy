// What the tasks need, as tables to hand over (the Maintenance tab's "…" on any row):
//   needsCsv   one row for each thing each task needs (a trade, a tool, a spare, a consumable), with the
//              quantity and its unit in columns of their own: the layout a logistics database reads.
//   toolsCsv   the support equipment list: each tool once, with the tasks that use it and how often a year.
//   partsCsv   the parts list a provisioning list starts from: every part with how many go into one, its
//              price, and what the planned tasks use of it in a year.
// Each is its rows (needsRows, toolsRows, partsRows) as CSV; the rows go in one workbook too (supportSheets).
// The table itself, a row a task with what it needs named in one cell, is lsaTab.js's lsaRows.
import { csvNumber, sheetCsv } from "./csv.js";
import { PATH_COLUMN, SOURCE_WORDS, cellText, fromRcm, lsaRows, modeLine, pathOf, yearlyCount } from "./lsaTab.js";
import { costLabel, workspaceCurrency } from "./money.js";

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
// After those, on each of a task's rows: what ties the row back to its task (its id, why it's done) and
// what else doing it takes. Added at the end, so a file read by its columns' places still reads.
export const needColumns = (currency = workspaceCurrency()) => [...NEED_COLUMNS,
  costLabel("Labour cost each time", currency), "Task ID", "Reason", "Reference", "Permits", "Downtime (h)", PATH_COLUMN];

// Why a task is done: an RCM decision, or the reason given when it was added directly.
export function reasonText(t) {
  const why = fromRcm(t) ? "RCM decision" : SOURCE_WORDS[t.source] || "";
  return why[0] ? why[0].toUpperCase() + why.slice(1) : "";
}
// Rates are matched by the trade's name, its capitals and spacing aside (backend task_costs.py trade_key).
const tradeKey = (v) => String(v || "").trim().replace(/\s+/g, " ").toLowerCase();

// rates: every trade's hourly rate ([{trade, rate}], GET /api/maintenance/trade-rates), which prices the
// labour; a trade with none leaves its cost blank. where: each position's path from the row exported (exportWhere.js).
export function needsRows(tasks, rates = [], where = null) {
  const perHour = new Map((rates || []).filter((r) => r.rate != null).map((r) => [tradeKey(r.trade), r.rate]));
  const num = (v) => (typeof v === "number" ? csvNumber(v) : v ?? "");
  const rows = tasks.flatMap((t) => {
    const a = yearlyCount(t);
    const task = [t.subject?.name || "", t.subject?.within || "", (t.modes || []).map((m) => m.text).filter(Boolean).join("; "),
      modeLine(t.modes?.[0]), t.name || "", cellText(t, "kind"), cellText(t, "interval"), timesAYear(t)];
    const of = [t.id || "", reasonText(t), t.reference || "", (t.resources?.access?.permits || []).join("; "),
      num(t.resources?.access?.downtime_hours), pathOf(t, where)];
    const lines = KINDS.flatMap(([kind, word]) => (t.resources?.[kind] || []).map((x) => {
      const l = needLine(kind, x, t);
      // A tool is used again next time: what a year asks of it is how often it's used (the tools list).
      const year = a == null || kind === "tools" ? "" : num(l.quantity * a);
      const rate = kind === "labour" && l.quantity > 0 ? perHour.get(tradeKey(l.name)) : null;
      return [...task, word, l.number || "", l.name, num(l.quantity), l.unit, l.people ?? "", num(l.hours), year, num(l.cost),
        rate == null ? "" : num(l.quantity * rate), ...of];
    }));
    // A task with nothing recorded yet keeps a row, so it isn't lost from the hand-over.
    return lines.length ? lines : [[...task, "Nothing recorded", ...Array(9).fill(""), ...of]];
  });
  return [needColumns(), ...rows];
}
export const needsCsv = (tasks, rates, where) => sheetCsv(needsRows(tasks, rates, where));

// Each tool once, whatever its capitals: {name, qty (the most any one task needs), a year's uses, the
// tasks with no yearly count, the tasks, the positions' names and their paths}.
export function toolRows(tasks, where = null) {
  const by = new Map();
  for (const t of tasks) {
    for (const x of t.resources?.tools || []) {
      const key = x.name.trim().toLowerCase();
      const row = by.get(key) || { name: x.name, qty: 0, uses: 0, uncounted: 0, tasks: [], positions: new Set(), paths: new Set() };
      row.qty = Math.max(row.qty, x.qty ?? 1);
      const a = yearlyCount(t);
      if (a == null) row.uncounted += 1; else row.uses += a;
      row.tasks.push(t.name);
      if (t.subject?.name) { row.positions.add(t.subject.name); row.paths.add(pathOf(t, where)); }
      by.set(key, row);
    }
  }
  return [...by.values()].sort((a, b) => a.name.localeCompare(b.name, "en", { sensitivity: "base", numeric: true }));
}

// The last two: what the uses a year are of ("one FT-90 fuel skid", an asset's name), and where each is.
export const TOOL_COLUMNS = ["Tool", "Needed at once", "Uses a year", "Tasks with no yearly count", "Used by", "On", "Uses a year are for", PATH_COLUMN];

export function toolsRows(tasks, where = null) {
  return [TOOL_COLUMNS, ...toolRows(tasks, where).map((r) => [
    r.name, csvNumber(r.qty), r.uses ? csvNumber(r.uses) : r.uncounted ? "" : 0, r.uncounted || "",
    [...new Set(r.tasks)].join("; "), [...r.positions].join("; "), where?.of || "", [...r.paths].join("; ")])];
}
export const toolsCsv = (tasks, _rates = null, where = null) => sheetCsv(toolsRows(tasks, where));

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
export const partsCsv = (structure, tasks = null) => sheetCsv(partsRows(structure, tasks));

// Everything the tabs export of a position and what's inside it, a sheet each: the tasks, what they need,
// the support equipment, the failure modes (the RCM's columns and the FME(C)A's, as either tab's file has
// them) and, on a product, its parts list. `modes`: the worksheet's rows (rcmImport.js worksheetRows). `rates`: each trade's. `where`:
// each position's path and what the figures are for (exportWhere.js).
export function supportSheets({ tasks, modes, structure = null, rates = [], where = null }) {
  return [
    { name: "Tasks", rows: lsaRows(tasks, where) },
    { name: "Needs", rows: needsRows(tasks, rates, where) },
    { name: "Support equipment", rows: toolsRows(tasks, where) },
    { name: "RCM and FMECA", rows: modes },
    structure && { name: "Parts list", rows: partsRows(structure, tasks) },
  ].filter(Boolean);
}
