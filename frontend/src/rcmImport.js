// A position's RCM in and out as a spreadsheet: the words for an import's
// preview (what an FMEA / RCM worksheet adds to the position, and what's
// there already), and the CSV a position's RCM downloads as. The CSV's
// columns are named as the import reads them, so the file can be edited and
// imported again; importing it onto the same position adds nothing.

import { sheetCsv } from "./csv.js";
import { OUTCOME_LABEL, checkLabel, consequenceText, onEventOnly, triggerText } from "./rcmWorksheet.js";
import { AP_LABEL, CLASS_LABEL, SOURCE_LABEL, cmOf, rpnOf, statusText } from "./fmea.js";
import { formatCount, roundSig } from "./format.js";
import { CHECK_HEADER, COST_HEADER, NEEDS_HEADER, checkCells, costCells, needsCells } from "./taskNeedsCells.js";

// The files the import takes: an Excel workbook or a CSV file.
export const WORKSHEET_ACCEPT = ".xlsx,.xlsm,.csv,application/vnd.openxmlformats-officedocument.spreadsheetml.sheet,text/csv";

// CSV has one table and no sheets to pick: the import goes straight to the columns.
export function isCsvFile(file) {
  return /\.(csv|txt)$/i.test(file?.name || "") || file?.type === "text/csv";
}

const n = (count, one, many = `${one}s`) => `${formatCount(count)} ${count === 1 ? one : many}`;

// What the import adds and what it leaves, from the preview's counts:
// { adds: [...], there: [...], nothing } — `nothing` when it would add nothing.
export function importSummary(counts) {
  const c = counts || {};
  const adds = [
    c.functions ? n(c.functions, "function") : null,
    c.failures ? n(c.failures, "functional failure") : null,
    // A plain plan (tasks with no failure mode): "6 tasks · 0 failure modes".
    c.modes || c.plain_tasks ? n(c.modes || 0, "failure mode") : null,
    // A failure mode already there with nothing decided takes the sheet's decision.
    c.modes_decided ? n(c.modes_decided, "decision on a failure mode already there", "decisions on failure modes already there") : null,
    // One there under nothing yet (from the failure history) goes under the failure its row names.
    c.modes_placed ? `${n(c.modes_placed, "failure mode")} already there put under ${c.modes_placed === 1 ? "its" : "their"} functional failure` : null,
    c.tasks || c.plain_tasks ? n((c.tasks || 0) + (c.plain_tasks || 0), "task") : null,
    c.combinations ? n(c.combinations, "combination of tasks", "combinations of tasks") : null,
    c.links ? n(c.links, "link between functional failures", "links between functional failures") : null,
  ].filter(Boolean);
  const there = [
    c.functions_existing ? n(c.functions_existing, "function") : null,
    c.failures_existing ? n(c.failures_existing, "functional failure") : null,
    (c.modes_existing || 0) - (c.modes_decided || 0) ? n(c.modes_existing - (c.modes_decided || 0), "failure mode") : null,
    c.plain_tasks_existing ? n(c.plain_tasks_existing, "task") : null,
    c.links_existing ? n(c.links_existing, "link between functional failures", "links between functional failures") : null,
  ].filter(Boolean);
  return { adds, there, nothing: !c.functions && !c.failures && !c.modes && !c.modes_decided && !c.modes_placed && !c.links && !c.plain_tasks };
}

// The RCM and FME(C)A tabs' way in, in a position's menus (its row's and its heading's).
export const IMPORT_SHEET = { id: "import-sheet", label: "Import worksheet…", note: "A sheet you have, or a like position's export" };

// The Maintenance tab's Import maintenance plan…: the same import, reading only a
// task's own columns (each row a task on the position, no failure modes). The
// columns the plain-task path reads, in the order the mapper shows them: Task
// and Interval required, the rest optional; the decision column is the task's type.
export const PLAN_FIELDS = ["task", "interval", "interval_unit", "counts_from", "outcome", "task_ref", "trade", "labour_hours",
  "tools", "spares", "consumables", "permits", "downtime_hours", "cost_each"];
const PLAN_REQUIRED = new Set(["task", "interval"]);
const PLAN_LABEL = { outcome: "Task type", task: "Task" };
const PLAN_HELP = {
  task: "What's done (“Grease the bearings”): one task per row.",
  outcome: "Optional: replace at age (fixed interval), on condition or failure finding. Left out, it's read from the task's words.",
};

// The import's fields (the server's, for an RCM worksheet) cut to a plan's.
export function planFields(fields) {
  const byId = new Map((fields || []).map((f) => [f.id, f]));
  return PLAN_FIELDS.filter((id) => byId.has(id)).map((id) => ({
    ...byId.get(id), required: PLAN_REQUIRED.has(id),
    ...(PLAN_LABEL[id] ? { label: PLAN_LABEL[id] } : {}), ...(PLAN_HELP[id] ? { help: PLAN_HELP[id] } : {}),
  }));
}

// The server's guessed mapping, with only a plan's columns kept (a Failure mode or
// Function column in the file is left out: each row becomes a task).
export function planMapping(guess) {
  return Object.fromEntries(Object.entries(guess || {}).filter(([id]) => PLAN_FIELDS.includes(id)));
}

// What a plan adds and leaves, from the preview's counts: tasks only.
export function planSummary(counts) {
  const c = counts || {};
  return {
    adds: c.plain_tasks ? [n(c.plain_tasks, "task")] : [],
    there: c.plain_tasks_existing ? [n(c.plain_tasks_existing, "task")] : [],
    nothing: !c.plain_tasks,
  };
}

// The words once a plan is imported onto a position.
export function planImportedText(counts, name) {
  const added = counts?.plain_tasks || 0;
  return added ? `Added ${n(added, "task")} to “${name}”.` : `Nothing new to add to “${name}”.`;
}

// The FME(C)A's columns come after Consequence, named as the import reads
// them (Owner and Due date are its synonyms for the action's owner and due
// date); RPN, Action priority and Mode criticality are worked out, never
// read back.
export const FMEA_HEADER = [
  "Cause", "Local effect", "Next higher effect", "Detection method", "Severity", "Occurrence", "Detection", "RPN", "Action priority",
  "Recommended action", "Owner", "Due date", "Action status", "Failure rate", "Time unit", "Rate source", "Mode ratio", "Loss probability",
  "Operating time", "Mode criticality", "Severity class",
];
// Every row kind's notes and rationale has its own column: Function notes and
// Functional failure notes on the first row of each (as the working is),
// Standard notes on each standard's own row, Failure mode notes on the mode's.
export const EXPORT_HEADER = [
  "Position", "Function", "Function notes", "Performance standard", "Standard notes", "Standard working",
  "Functional failure", "Functional failure notes", "Caused by (below)", "Failure mode", "Effects", "Consequence",
  ...FMEA_HEADER,
  "Decision", "Run-to-failure basis", "Task", "Interval", "Interval unit", "On found", "Next one counts from",
  "Evidence check", "Failure mode notes", "Evidence", "What the evidence shows",
  // How the row's task is done, so a like position given the file gets that too.
  ...NEEDS_HEADER,
  // What a check reads and what its interval was worked out from.
  ...CHECK_HEADER,
  // Its cost where none is typed (Cost each time is blank then: read back, it would come back as typed).
  ...COST_HEADER,
];
const taskCells = (task, from) => [...needsCells(task), ...checkCells(task, from), ...costCells(task)];
const BLANK_FMEA = FMEA_HEADER.map(() => "");

// The "Next one counts from" cell: said when it's the plan's dates (blank: the day it was done).
const countsCell = (task) => (task?.counts_from === "plan" ? "The plan's dates" : "");

// The export's columns the import never reads: worked out, what the evidence says, or a task's timing in words
// (the Excel file's How often: its interval and unit are read).
const WORKED_OUT = new Set(["action priority", "mode criticality", "evidence check", "evidence", "what the evidence shows", "how often",
  ...COST_HEADER.map((h) => h.toLowerCase())]);
// How many of a file's columns the import reads, when that's every one it could (the app's own
// export, say), so the mapping needs no looking over; else 0.
export function columnsAllMatched(columns, mapping) {
  const used = new Set(Object.values(mapping || {}).filter(Boolean));
  const read = (columns || []).filter((c) => used.has(c));
  const rest = (columns || []).filter((c) => !used.has(c));
  return rest.every((c) => WORKED_OUT.has(String(c).trim().toLowerCase())) && read.length === Object.values(mapping || {}).filter(Boolean).length
    ? read.length : 0;
}

// A failure mode's FME(C)A cells, in FMEA_HEADER's order (blank for none). An action nobody has given a
// status reads Open, as on the tab and the print.
export function fmeaCells(m) {
  if (!m) return BLANK_FMEA;
  const v = (x) => (x == null ? "" : x);
  const rpn = m.rpn ?? rpnOf(m.severity, m.occurrence, m.detection);
  const cm = m.cm ?? cmOf(m);
  return [
    v(m.cause), v(m.effect_local), v(m.effect_next), v(m.detection_method), v(m.severity), v(m.occurrence), v(m.detection),
    rpn ?? "", AP_LABEL[m.ap] || "", v(m.action), v(m.action_owner), v(m.action_due), statusText(m),
    v(m.failure_rate), m.failure_rate != null ? m.time_unit || "hours" : v(m.time_unit), SOURCE_LABEL[m.rate_source] || "",
    v(m.mode_ratio), v(m.loss_probability), v(m.operating_time), cm == null ? "" : roundSig(cm, 6), CLASS_LABEL[m.severity_class] ? m.severity_class : "",
  ];
}

// The "Caused by (below)" cell: the lower failures that cause it (the links that
// count), each as "Position › failure", separated by "; ", in tree order.
export function causedBy(fail) {
  return (fail?.causes || []).filter((c) => c.inside !== false)
    .map((c) => `${c.position?.name || ""} › ${c.text}`).join("; ");
}

// A position's RCM (GET /api/maintenance/positions/{id}/rcm) as rows: the
// header, then a row per failure mode with its position's path, function and
// functional failure written out on every row (a function or functional
// failure with no failure modes gets a row of its own). Failure modes under
// no functional failure come first in their position's rows, with those cells
// blank. A failure mode with several tasks gets one row per task: the first
// carries everything, the others repeat the mode with that task and its
// interval (the import reads a repeated mode's row as another task for it,
// or, with another outcome, as the next member of a combination of tasks).
// A function with a list of standards gets a row per standard first (the
// function and the standard alone), and each failure's rows carry the
// standard it breaches, if any; a function with its one text (no list) is
// written as before, the text on every row (the import reads either back).
export function positionRcmRows(worksheet) {
  const rows = [EXPORT_HEADER];
  const path = [];
  for (const p of worksheet?.positions || []) {
    path.length = p.depth || 0;
    path.push(p.name);
    const where = path.join(" › ");
    // The working is long: written on a function's first row only, and read
    // back down its other rows (the import carries a function's cells down).
    const written = new Set();
    const firstRow = (fn) => {
      if (!fn || written.has(fn.id)) return false;
      written.add(fn.id);
      return true;
    };
    // A function's standard cell: its one text, or, with a list (of any
    // length), the standard the failure breaches (blank: the whole function),
    // so a sheet reads back with each failure under its standard, as the
    // Explorer's tree shows it.
    const listed = (fn) => (fn?.standards || []).length > 0;
    const standardCell = (fn, fail) => (listed(fn) ? fail?.standard?.text || "" : fn?.standard || "");
    // A function's notes hold the working behind its standards (Nov 2026), so the Standard
    // working column stays blank: kept so older sheets and this one line up.
    // A failure mode's task, as the read lists it.
    const taskOf = (m, id) => (id ? (m?.decision?.tasks || []).find((t) => t.id === id) : null);
    const modeRow = (fn, fail, m) => {
      const first = firstRow(fn);
      const firstFail = firstRow(fail);
      const d = m?.decision || {};
      return [
        where, fn?.text || "", (first && fn.notes) || "", standardCell(fn, fail), "", "",
        fail?.text || "", (firstFail && fail.notes) || "", causedBy(fail), m?.text || "", m?.effects || "",
        (m ? consequenceText(m) : ""), ...fmeaCells(m), OUTCOME_LABEL[d.outcome] || "", d.rtf_basis || "", d.task || "",
        // A task raised only by an event: the interval cell says so, in words.
        onEventOnly(d) ? triggerText(d.trigger) : d.interval ?? "", d.interval && !onEventOnly(d) ? d.interval_unit || "" : "",
        // What's done when the check finds it: a combination's is its first member's (this row's task).
        (Array.isArray(d.outcomes) && d.outcomes.length ? d.outcomes[0].on_found : d.on_found) || "",
        countsCell(d.tasks?.[0]),
        checkLabel(d), m?.notes || "",
        // What's linked to the decision and what it shows, as the RCM tab's columns say them.
        d.artifact_name || "", d.summary || d.reason || "",
        ...taskCells(taskOf(m, d.task_id), (d.outcomes?.[0] || d).check_from),
      ];
    };
    const standardRows = (fn) => {
      if (!listed(fn)) return;
      const first = firstRow(fn);
      for (const [i, st] of fn.standards.entries()) {
        rows.push([where, fn.text || "", (first && i === 0 && fn.notes) || "", st.text || "", st.notes || "",
          "", "", "", "", "", "", "", ...BLANK_FMEA, "", "", "", "", "", "", "", "", "", "", "", ...taskCells(null)]);
      }
    };
    const taskRow = (fn, fail, m, t) => [
      where, fn?.text || "", "", standardCell(fn, fail), "", "", fail?.text || "", "", causedBy(fail), m.text || "", "",
      "", ...BLANK_FMEA, OUTCOME_LABEL[t.outcome] || OUTCOME_LABEL[m.decision?.outcome] || "", "", t.text || t.name || "",
      onEventOnly(t) ? triggerText(t.trigger) : t.interval ?? "", t.interval && !onEventOnly(t) ? t.unit || "" : "",
      t.on_found || "", countsCell(taskOf(m, t.id || t.task_id)), "", "", "", "", ...taskCells(t.id ? t : taskOf(m, t.task_id), t.check_from),
    ];
    // A combination of tasks: a row per further member, in its order (a redesign
    // with no task too), so the import builds the same combination; then any
    // task outside the decision.
    const modeRows = (fn, fail, m) => {
      rows.push(modeRow(fn, fail, m));
      const members = m?.decision?.outcomes || [];
      for (const o of members.slice(1)) {
        rows.push(taskRow(fn, fail, m, { outcome: o.outcome, text: o.task || "", interval: o.interval, unit: o.interval_unit,
          on_found: o.on_found, task_id: o.task_id, check_from: o.check_from }));
      }
      const inMembers = new Set(members.map((o) => o.task_id).filter(Boolean));
      for (const t of (m?.decision?.tasks || []).slice(1)) if (!inMembers.has(t.id)) rows.push(taskRow(fn, fail, m, t));
    };
    for (const m of p.unassigned || []) modeRows(null, null, m);
    for (const fn of p.functions || []) {
      standardRows(fn);
      // A function's failure modes placed directly under it (the FME(C)A
      // tab): rows with the functional failure cell blank, before its
      // functional failures' rows (the import reads them back the same way).
      const direct = fn.modes || [];
      if (!(fn.failures || []).length && !listed(fn) && !direct.length) rows.push(modeRow(fn, null, null));
      for (const m of direct) modeRows(fn, null, m);
      for (const fail of fn.failures || []) {
        if (!(fail.modes || []).length) rows.push(modeRow(fn, fail, null));
        for (const m of fail.modes || []) modeRows(fn, fail, m);
      }
    }
  }
  return rows;
}

// The rows as this account may see them (a CSV file, or a sheet of the one workbook).
export function worksheetRows(worksheet) {
  const rows = positionRcmRows(worksheet);
  if (!worksheet?.fmea_only) return rows;
  // An account with the FME(C)A alone: without the RCM's columns, as its Excel file is.
  const kept = EXPORT_HEADER.map((h, i) => [h, i]).filter(([h]) => !RCM_HEADER.has(h)).map(([, i]) => i);
  return rows.map((row) => kept.map((i) => row[i]));
}
export const positionRcmCsv = (worksheet) => sheetCsv(worksheetRows(worksheet));
// The export's columns that are the RCM's (backend fmea_sheet.py RCM_COLUMNS).
const RCM_HEADER = new Set(["Function notes", "Performance standard", "Standard notes", "Standard working", "Functional failure notes",
  "Caused by (below)", "Consequence", "Decision", "Run-to-failure basis", "Task", "Interval", "Interval unit", "On found",
  "Next one counts from", "Evidence check", "Failure mode notes", "Evidence", "What the evidence shows", ...NEEDS_HEADER, ...CHECK_HEADER, ...COST_HEADER]);

// "Conveyor C-2 RCM.csv": the position's name, without characters a file name
// can't have; the FME(C)A tab's file is "… FMECA.csv" (or .xlsx). rev: a product's revision, said in
// the name ("FT-90 rev B Maintenance.csv") so two issues of one file can be told apart.
export function exportFilename(name, { what = "RCM", ext = "csv", rev = "" } = {}) {
  const clean = (text) => String(text).replace(/[\\/:*?"<>|\u0000-\u001f]+/g, " ").replace(/\s+/g, " ").trim();
  const issue = clean(rev || "").slice(0, 20);
  return `${clean(name || "Position").slice(0, 80) || "Position"} ${issue ? `rev ${issue} ` : ""}${what}.${ext}`;
}
