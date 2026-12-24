import { test } from "node:test";
import assert from "node:assert/strict";
import { EXPORT_HEADER, FMEA_HEADER, PLAN_FIELDS, causedBy, columnsAllMatched, exportFilename, fmeaCells, importSummary, isCsvFile, planFields, planImportedText, planMapping, planSummary, positionRcmCsv, positionRcmRows } from "./rcmImport.js";
import { CHECK_HEADER, COST_HEADER, NEEDS_HEADER, needsCells } from "./taskNeedsCells.js";

const F = FMEA_HEADER.length;
// A row's cells by column name.
const cells = (row, ...names) => names.map((h) => row[EXPORT_HEADER.indexOf(h)]);
const HEAD = ["Position", "Function", "Performance standard", "Standard working", "Functional failure", "Caused by (below)", "Failure mode", "Effects", "Consequence"];
const TAIL = ["Decision", "Run-to-failure basis", "Task", "Interval", "Interval unit", "On found", "Next one counts from", "Evidence check", "Failure mode notes", "Evidence", "What the evidence shows"];

test("the preview's counts in words: what it adds, and what's there already", () => {
  assert.deepEqual(importSummary({ functions: 2, failures: 3, modes: 4, tasks: 1, functions_existing: 0 }), {
    adds: ["2 functions", "3 functional failures", "4 failure modes", "1 task"], there: [], nothing: false,
  });
  const again = importSummary({ functions: 0, failures: 0, modes: 0, tasks: 0, functions_existing: 2,
    failures_existing: 3, modes_existing: 1 });
  assert.deepEqual(again, { adds: [], there: ["2 functions", "3 functional failures", "1 failure mode"], nothing: true });
  assert.equal(importSummary(null).nothing, true);
  // One already there with nothing decided takes the file's decision: said as added, not as left.
  assert.deepEqual(importSummary({ modes: 1, modes_existing: 2, modes_decided: 1, tasks: 2 }), {
    adds: ["1 failure mode", "1 decision on a failure mode already there", "2 tasks"], there: ["1 failure mode"], nothing: false });
  assert.equal(importSummary({ modes: 0, modes_existing: 1, modes_decided: 1 }).nothing, false);
  assert.deepEqual(importSummary({ modes_existing: 1, modes_placed: 1 }), {
    adds: ["1 failure mode already there put under its functional failure"], there: ["1 failure mode"], nothing: false });
  // A plain plan: tasks with no failure mode.
  const plain = importSummary({ functions: 0, modes: 0, tasks: 0, plain_tasks: 6 });
  assert.deepEqual(plain.adds, ["0 failure modes", "6 tasks"]);
  assert.equal(plain.nothing, false);
  assert.deepEqual(importSummary({ plain_tasks: 0, plain_tasks_existing: 6 }).there, ["6 tasks"]);
  assert.equal(importSummary({ modes: 1200 }).adds[0], "1,200 failure modes");
});

test("CSV files skip the sheet step", () => {
  assert.equal(isCsvFile({ name: "fmea.CSV" }), true);
  assert.equal(isCsvFile({ name: "fmea", type: "text/csv" }), true);
  assert.equal(isCsvFile({ name: "fmea.xlsx" }), false);
  assert.equal(isCsvFile(null), false);
});

const WS = {
  positions: [
    {
      id: "plant", name: "Plant", depth: 0, unassigned: [], functions: [],
    },
    {
      id: "c2", name: "Conveyor C-2", depth: 1,
      unassigned: [{ id: "u", text: "Motor hums", consequence: null, decision: null }],
      functions: [
        {
          id: "f1", text: "Move grain", standard: "40 t/h", standard_basis: "## Rate\n\n40 t/h = 10 t over 15 min",
          failures: [
            {
              id: "x1", text: "Moves no grain",
              causes: [
                { id: "c1", text: "No torque", position: { id: "d", name: "Conveyor drive" }, inside: true },
                { id: "c2", text: "Gone", position: { id: "g", name: "Elsewhere" }, inside: false },
              ],
              modes: [
                { id: "m1", text: "Belt torn", effects: "Line stops", consequence: "operational", notes: "Severity 7",
                  decision: { outcome: "on_condition", task: "Walk the belt", interval: 1, interval_unit: "weeks",
                              status: "unevidenced" } },
                { id: "m2", text: "=Bearing seizes", consequence: "non_operational",
                  decision: { outcome: "rtf", rtf_basis: "random", task: "Replace when it fails", status: "contradicted",
                              artifact_name: "Bearing life", summary: "Wear-out, not random." } },
              ],
            },
            { id: "x2", text: "Moves too little", modes: [] },
          ],
        },
        { id: "f2", text: "Stop on the lanyard", standard: "", failures: [] },
      ],
    },
  ],
};

test("a position's RCM as rows named as the import reads them", () => {
  const rows = positionRcmRows(WS);
  assert.deepEqual(rows[0], EXPORT_HEADER);
  assert.equal(rows.length, 6);
  assert.deepEqual(cells(rows[1], ...HEAD.slice(0, 7)), ["Plant › Conveyor C-2", "", "", "", "", "", "Motor hums"]);
  // The FME(C)A's columns sit between Consequence and Decision (blank here).
  assert.deepEqual(cells(rows[2], ...HEAD), ["Plant › Conveyor C-2", "Move grain", "40 t/h", "", "Moves no grain", "Conveyor drive › No torque", "Belt torn", "Line stops",
    "Operational"]);
  assert.deepEqual(cells(rows[2], ...TAIL), ["On condition", "", "Walk the belt", 1, "weeks", "", "", "", "Severity 7", "", ""]);
  assert.deepEqual(cells(rows[2], ...FMEA_HEADER), FMEA_HEADER.map(() => ""));
  assert.equal(EXPORT_HEADER.indexOf("Decision"), EXPORT_HEADER.indexOf("Consequence") + F + 1);
  assert.deepEqual(cells(rows[3], "Consequence", ...TAIL.slice(0, 8)), ["Non-operational", "Run to failure", "random", "Replace when it fails", "", "",
    "", "", "Contradicted"]);
  // What's linked to a decision, and what it shows, go with it.
  assert.deepEqual(cells(rows[3], "Evidence", "What the evidence shows"), ["Bearing life", "Wear-out, not random."]);
  assert.deepEqual(cells(rows[4], ...HEAD.slice(1, 7)), ["Move grain", "40 t/h", "", "Moves too little", "", ""]); // a failure with no modes
  assert.deepEqual(cells(rows[5], ...HEAD.slice(1, 7)), ["Stop on the lanyard", "", "", "", "", ""]); // a function with no failures
  assert.deepEqual(positionRcmRows(null), [EXPORT_HEADER]);
});

test("the causes below go in one cell, on every row of the failure, and a failure with only causes has its own row", () => {
  assert.equal(causedBy(null), "");
  assert.equal(causedBy({ causes: [
    { text: "No output", position: { name: "Salt chlorinator" }, inside: true },
    { text: "Cell worn", position: { name: "Chlorinator cell" }, inside: true },
    { text: "Moved out", position: { name: "Elsewhere" }, inside: false },
  ] }), "Salt chlorinator › No output; Chlorinator cell › Cell worn");
  const rows = positionRcmRows({ positions: [{ id: "p", name: "Pool", depth: 0, unassigned: [], functions: [
    { id: "f", text: "Sanitise", failures: [{ id: "x", text: "Low chlorine", modes: [],
      causes: [{ text: "No output", position: { name: "Salt chlorinator" }, inside: true }] }] }] }] });
  assert.equal(rows.length, 2);
  assert.equal(rows[1][EXPORT_HEADER.indexOf("Caused by (below)")], "Salt chlorinator › No output");
  assert.equal(EXPORT_HEADER.indexOf("Caused by (below)"), EXPORT_HEADER.indexOf("Functional failure notes") + 1);
});

test("links count in the import's words", () => {
  assert.deepEqual(importSummary({ links: 2 }).adds, ["2 links between functional failures"]);
  assert.equal(importSummary({ links: 1 }).nothing, false);
  assert.deepEqual(importSummary({ links_existing: 1 }).there, ["1 link between functional failures"]);
});

test("the CSV keeps a formula-looking cell as text, and the file is named after the position", () => {
  const csv = positionRcmCsv(WS);
  assert.ok(csv.startsWith("Position,Function,Function notes,Performance standard,Standard notes,Standard working,Functional failure,"
    + "Functional failure notes,Caused by (below),Failure mode,"));
  assert.ok(csv.includes(",'=Bearing seizes,"));
  const low = positionRcmCsv({ positions: [{ id: "p", name: "-5", depth: 0, functions: [], unassigned: [{ id: "m", text: "Alarm stuck" }] }] });
  assert.ok(low.split("\n")[1].startsWith("-5,")); // only a number: the import reads it as it is
  assert.equal(exportFilename("Conveyor C-2"), "Conveyor C-2 RCM.csv");
  assert.equal(exportFilename('Pump "A" / B'), "Pump A B RCM.csv");
  assert.equal(exportFilename(""), "Position RCM.csv");
  assert.equal(exportFilename("FT-90", { what: "Maintenance", rev: "B/2" }), "FT-90 rev B 2 Maintenance.csv");
});

test("the Standard working column stays blank: a function's notes hold the working, quoted with their line breaks", () => {
  const ws = { ...WS, positions: WS.positions.map((p) => ({ ...p, functions: p.functions.map((f) => ({ ...f, notes: f.standard_basis || "" })) })) };
  const rows = positionRcmRows(ws);
  const col = EXPORT_HEADER.indexOf("Standard working");
  assert.equal(col, EXPORT_HEADER.indexOf("Standard notes") + 1);
  assert.deepEqual(rows.map((r) => r[col]), ["Standard working", "", "", "", "", ""]);
  const notes = EXPORT_HEADER.indexOf("Function notes");
  assert.deepEqual(rows.map((r) => r[notes]), ["Function notes", "", "## Rate\n\n40 t/h = 10 t over 15 min", "", "", ""]);
  assert.ok(positionRcmCsv(ws).includes('"## Rate\n\n40 t/h = 10 t over 15 min"'));
});


test("a failure mode with several tasks is one row per task, the first carrying everything", () => {
  const rows = positionRcmRows({ positions: [{ id: "p", name: "Pool", depth: 0, unassigned: [], functions: [
    { id: "f", text: "Keep the water balanced", standard: "pH 7.2-7.8", failures: [
      { id: "x", text: "pH above 7.8", modes: [
        { id: "m", text: "Acid under-dosed", effects: "pH climbs", consequence: "operational", notes: "",
          decision: { outcome: "on_condition", task: "Weekly pH check", interval: 1, interval_unit: "weeks", status: "unevidenced", task_id: "t1",
            tasks: [{ id: "t1", name: "Weekly pH check", text: "Weekly pH check", interval: 1, unit: "weeks", outcome: "on_condition", shared_with: 0 },
              { id: "t2", name: "Replace the acid pump", text: "Replace the acid pump", interval: 24, unit: "months", outcome: "fixed_interval", shared_with: 0, counts_from: "plan" }] } },
      ] },
    ] },
  ] }] });
  assert.equal(rows.length, 3);
  assert.deepEqual(cells(rows[1], ...HEAD.slice(6), ...TAIL.slice(0, 5)), ["Acid under-dosed", "pH climbs", "Operational", "On condition", "", "Weekly pH check", 1, "weeks"]);
  assert.deepEqual(cells(rows[2], ...HEAD, ...TAIL), ["Pool", "Keep the water balanced", "pH 7.2-7.8", "", "pH above 7.8", "", "Acid under-dosed", "",
    "", "Replace at age", "", "Replace the acid pump", 24, "months", "", "The plan's dates", "", "", "", ""]);
  assert.equal(rows[2].length, EXPORT_HEADER.length);
});

test("a combination of tasks is one row per member in its order, a redesign too, then tasks outside the decision", () => {
  const t = (id, name, interval, unit, outcome) => ({ id, name, text: name, interval, unit, outcome, shared_with: 0 });
  const rows = positionRcmRows({ positions: [{ id: "p", name: "Pump", depth: 0, unassigned: [], functions: [
    { id: "f", text: "Pump water", failures: [{ id: "x", text: "No flow", modes: [
      { id: "m", text: "Bearing worn", consequence: "safety", notes: "",
        decision: { outcome: "on_condition", task: "Vibration check", interval: 1, interval_unit: "months", task_id: "t1", status: "partly",
          // The read lists tasks own first, then others in no member order: the export follows the members.
          tasks: [t("t1", "Vibration check", 1, "months", "on_condition"), t("t3", "Oil sample", 3, "months", "on_condition"),
            t("t2", "Replace the bearing", 24, "months", "fixed_interval")],
          outcomes: [
            { outcome: "on_condition", task: "Vibration check", interval: 1, interval_unit: "months", task_id: "t1" },
            { outcome: "fixed_interval", task: "Replace the bearing", interval: 24, interval_unit: "months", task_id: "t2" },
            { outcome: "redesign", task_id: null },
          ] } },
    ] }] },
  ] }] });
  // These rows are what backend/tests/test_maintenance_rcm_combination.py imports back.
  assert.deepEqual(rows.slice(1).map((r) => cells(r, "Failure mode", "Consequence", "Decision", "Task", "Interval", "Interval unit")), [
    ["Bearing worn", "Safety", "On condition", "Vibration check", 1, "months"],
    ["Bearing worn", "", "Replace at age", "Replace the bearing", 24, "months"],
    ["Bearing worn", "", "Redesign", "", "", ""],
    ["Bearing worn", "", "On condition", "Oil sample", 3, "months"],
  ]);
  assert.deepEqual(cells(rows[1], "Evidence check"), ["Partly evidenced"]);
  assert.deepEqual(importSummary({ modes: 1, tasks: 3, combinations: 1 }).adds,
    ["1 failure mode", "3 tasks", "1 combination of tasks"]);
});

test("the FME(C)A's columns: scores, effects, the action, the criticality figures; a mode directly under a function has no functional failure", () => {
  const m = { id: "m", text: "Bearing seizes", effects: "Motor stops", consequence: "operational", cause: "Dust", effect_local: "Shaft locks",
    effect_next: "Thrust lost", detection_method: "Vibration", severity: 9, occurrence: 4, detection: 6, rpn: 216, ap: "H",
    action: "Seal the bearing", action_owner: "Design", action_due: "2026-12-01", action_status: "in_progress",
    failure_rate: 8e-5, time_unit: "hours", rate_source: "data", mode_ratio: 0.5, loss_probability: 1, operating_time: 100, cm: 0.004, severity_class: "I" };
  const rows = positionRcmRows({ positions: [{ id: "p", name: "UAV", depth: 0, unassigned: [], functions: [
    { id: "f", text: "Provide thrust", modes: [m], failures: [{ id: "x", text: "No thrust", modes: [{ ...m, id: "m2", text: "Prop breaks", rpn: null, ap: null, cm: null, severity: null, mode_ratio: null }] }] },
  ] }] });
  assert.equal(rows.length, 3);
  const at = (row, h) => row[EXPORT_HEADER.indexOf(h)];
  assert.equal(EXPORT_HEADER.indexOf("Cause"), EXPORT_HEADER.indexOf("Consequence") + 1);
  assert.equal(EXPORT_HEADER.indexOf("Decision"), EXPORT_HEADER.indexOf("Severity class") + 1);
  // The direct mode first, its Functional failure cell blank; the other under its failure.
  assert.deepEqual([at(rows[1], "Function"), at(rows[1], "Functional failure"), at(rows[1], "Failure mode")], ["Provide thrust", "", "Bearing seizes"]);
  assert.deepEqual([at(rows[2], "Functional failure"), at(rows[2], "Failure mode")], ["No thrust", "Prop breaks"]);
  assert.deepEqual(FMEA_HEADER.map((h) => at(rows[1], h)), ["Dust", "Shaft locks", "Thrust lost", "Vibration", 9, 4, 6, 216, "High", "Seal the bearing", "Design",
    "2026-12-01", "In progress", 8e-5, "hours", "From own data", 0.5, 1, 100, 0.004, "I"]);
  // A product of four figures, without floating point's tail: 0.012, not 0.012000000000000002.
  const long = positionRcmRows({ positions: [{ id: "p", name: "UAV", depth: 0, unassigned: [], functions: [
    { id: "f", text: "Provide thrust", failures: [], modes: [{ ...m, cm: 0.012000000000000002 }] }] }] });
  assert.equal(at(long[1], "Mode criticality"), 0.012);
  // An action nobody has given a status reads Open, as the tab and the print have it; no action, no status.
  const status = (over) => fmeaCells({ ...m, ...over })[FMEA_HEADER.indexOf("Action status")];
  assert.deepEqual([status({ action_status: null }), status({ action_status: null, action: "" }), status({ action_status: "done" })], ["Open", "", "Done"]);
  // Not scored: RPN, AP and Cm blank, never 0 or NaN.
  assert.deepEqual(["Severity", "RPN", "Action priority", "Mode criticality"].map((h) => at(rows[2], h)), ["", "", "", ""]);
  assert.equal(exportFilename("UAV", { what: "FMECA", ext: "xlsx" }), "UAV FMECA.xlsx");
});

test("every row kind's notes have a column: the function's and the failure's on their first row, a standard's on its own row", () => {
  const rows = positionRcmRows({ positions: [{ id: "p", name: "Pool", depth: 0, unassigned: [], functions: [
    { id: "f", text: "Keep the water balanced", notes: "Bathers' comfort\nand the plaster's life", standard: "pH 7.2-7.8",
      standards: [{ id: "s1", text: "pH 7.2-7.8", notes: "AS 3633 range" }, { id: "s2", text: "TA 80-120 ppm", notes: "" }],
      failures: [
        { id: "x", text: "pH above 7.8", standard: { id: "s1", text: "pH 7.2-7.8" }, notes: "Scale forms above 7.8", modes: [
          { id: "m1", text: "Acid under-dosed", notes: "Seen twice in summer", decision: null },
          { id: "m2", text: "Acid tank empty", notes: "", decision: null },
        ] },
      ] },
  ] }] });
  for (const row of rows) assert.equal(row.length, EXPORT_HEADER.length);
  const notes = ["Function notes", "Performance standard", "Standard notes", "Functional failure notes", "Failure mode notes"];
  assert.deepEqual(rows.slice(1).map((r) => cells(r, ...notes)), [
    ["Bathers' comfort\nand the plaster's life", "pH 7.2-7.8", "AS 3633 range", "", ""],
    ["", "TA 80-120 ppm", "", "", ""],
    ["", "pH 7.2-7.8", "", "Scale forms above 7.8", "Seen twice in summer"],
    ["", "pH 7.2-7.8", "", "", ""],
  ]);
  assert.ok(positionRcmCsv({ positions: [{ id: "p", name: "Pool", depth: 0, unassigned: [], functions: [
    { id: "f", text: "Dose", notes: "Line one\nLine two", failures: [] }] }] }).includes('"Line one\nLine two"'));
});

// The Maintenance tab's Import maintenance plan…: the same import, a task's columns only.
const SERVER_FIELDS = [
  { id: "function", label: "Function" }, { id: "mode", label: "Failure mode", required: true },
  { id: "consequence", label: "Consequence" }, { id: "outcome", label: "Decision / task type", help: "x" },
  { id: "task", label: "Task", help: "The proposed RCM task" }, { id: "interval", label: "Interval" },
  { id: "interval_unit", label: "Interval unit" }, { id: "counts_from", label: "Next one counts from" }, { id: "task_ref", label: "Task ID" },
  { id: "labour_hours", label: "Labour hours" }, { id: "trade", label: "Trade" }, { id: "tools", label: "Tools" }, { id: "spares", label: "Spares" },
  { id: "consumables", label: "Consumables" }, { id: "permits", label: "Permits" }, { id: "downtime_hours", label: "Downtime hours" },
  { id: "cost_each", label: "Cost each time" }, { id: "notes", label: "Notes" },
];

test("a plan maps a task's own columns only: Task and Interval required, the decision column is the task type", () => {
  const f = planFields(SERVER_FIELDS);
  assert.deepEqual(f.map((x) => x.id), ["task", "interval", "interval_unit", "counts_from", "outcome", "task_ref", "trade", "labour_hours",
    "tools", "spares", "consumables", "permits", "downtime_hours", "cost_each"]);
  assert.deepEqual(f.filter((x) => x.required).map((x) => x.id), ["task", "interval"]);
  assert.equal(f.find((x) => x.id === "outcome").label, "Task type");
  assert.ok(!f.some((x) => ["mode", "function", "consequence", "notes"].includes(x.id)));
  assert.deepEqual(planFields(null), []);
  assert.deepEqual(PLAN_FIELDS.length, 14);
});

test("a plan keeps only the guessed task columns (a Failure mode column in the file is left out)", () => {
  assert.deepEqual(planMapping({ mode: "Failure mode", function: "Function", task: "Task", interval: "Every", trade: "Craft", spares: "Parts needed" }),
    { task: "Task", interval: "Every", trade: "Craft", spares: "Parts needed" });
  assert.deepEqual(planMapping(null), {});
});

test("a plan's preview and result say tasks only", () => {
  assert.deepEqual(planSummary({ plain_tasks: 6, modes: 0, plain_tasks_existing: 2 }), { adds: ["6 tasks"], there: ["2 tasks"], nothing: false });
  assert.deepEqual(planSummary({ plain_tasks: 0, plain_tasks_existing: 6 }), { adds: [], there: ["6 tasks"], nothing: true });
  assert.equal(planImportedText({ plain_tasks: 1 }, "Pump 1"), "Added 1 task to “Pump 1”.");
  assert.equal(planImportedText({ plain_tasks: 1200 }, "Pump 1"), "Added 1,200 tasks to “Pump 1”.");
  assert.equal(planImportedText({ plain_tasks: 0 }, "Pump 1"), "Nothing new to add to “Pump 1”.");
});

test("how each task is done goes in the last columns, on its own row", () => {
  assert.deepEqual(EXPORT_HEADER.slice(-NEEDS_HEADER.length - CHECK_HEADER.length - COST_HEADER.length), [...NEEDS_HEADER, ...CHECK_HEADER, ...COST_HEADER]);
  const check = { id: "t1", name: "Seal check", text: "Seal check", interval: 2, unit: "weeks", outcome: "on_condition", trade: "Operator",
    cost: { amount: 6, source: "lsa", complete: false, unpriced_labour: [{ trade: "Operator", hours: 0.1 }], missing_prices: ["Wipes"] }, resources: { labour: [{ trade: "Operator", people: 1, hours: 0.1 }] } };
  const change = { id: "t2", name: "Change the seal", text: "Change the seal", interval: 24, unit: "months", outcome: "fixed_interval", cost: { amount: 1800, source: "typed" },
    resources: { labour: [{ trade: "Fitter", people: 2, hours: 1.5 }, { trade: "Electrician", people: 1, hours: 0.5 }],
      tools: [{ name: "Torque wrench" }, { name: "Feeler gauge", qty: 2 }], spares: [{ part_id: "p", name: "Seal kit SK-75", qty: 1 }],
      consumables: [{ name: "Oil; VG 68", qty: 0.5, unit: "L", cost: 4.5 }], access: { permits: ["Isolation", "Hot work"], downtime_hours: 4 } } };
  const rows = positionRcmRows({ positions: [{ id: "p", name: "Pump", depth: 0, functions: [], unassigned: [
    { id: "m", text: "Seal worn", decision: { outcome: "on_condition", task: "Seal check", interval: 2, interval_unit: "weeks", task_id: "t1", tasks: [check, change] } },
    { id: "n", text: "Cracks", decision: { outcome: "accept" } }] }] });
  assert.deepEqual(cells(rows[1], ...NEEDS_HEADER), [0.1, "Operator", "", "", "", "", "", ""]);
  // A cost that's worked out is said in columns of its own, with what it leaves out: never read back.
  assert.deepEqual(cells(rows[1], ...COST_HEADER), [6, "0.1 h Operator (no rate); Wipes (no price)"]);
  assert.deepEqual(cells(rows[2], ...COST_HEADER), ["", ""]);
  assert.equal(columnsAllMatched(["Task", "Interval", ...COST_HEADER], { task: "Task", interval: "Interval" }), 2);
  // Read back by backend/services/task_needs.py: test_task_needs.py has the same cells.
  assert.deepEqual(cells(rows[2], ...NEEDS_HEADER), ["2 × 1.5; 0.5", "Fitter; Electrician", "Torque wrench; Feeler gauge × 2",
    "Seal kit SK-75 × 1", "Oil, VG 68 × 0.5 L @ 4.5", "Isolation; Hot work", 4, 1800]);
  assert.deepEqual(cells(rows[3], ...NEEDS_HEADER), NEEDS_HEADER.map(() => ""));
  assert.equal(needsCells({ resources: { tools: [{ name: "Shim × 2" }] } })[2], "Shim × 2 × 1"); // its own quantity after it
  // An account with the FME(C)A alone has no tasks: none of these columns.
  assert.ok(!positionRcmCsv({ fmea_only: true, positions: [] }).includes("Labour hours"));
});

test("a check's measuring point and what its interval was worked out from are the last columns", () => {
  const reads = { id: "p", name: "P-1-VIB", unit: "mm/s", alarm_above: 7.1 };
  const check = { id: "t1", name: "Vibration check", text: "Vibration check", interval: 4, unit: "weeks", outcome: "on_condition", reads,
    resources: { tools: [{ name: "Analyser", qty: 1 }, { name: "P-1-VIB", qty: 1, point_id: "p" }] } };
  const sample = { id: "t2", name: "Oil sample", text: "Oil sample", interval: 12, unit: "weeks", outcome: "on_condition", counts_from: "plan" };
  const one = { outcome: "on_condition", task: "Vibration check", interval: 4, interval_unit: "weeks", task_id: "t1", tasks: [check, sample] };
  const from = { pf_interval: 8, pf_unit: "weeks", act_time: 1 };
  const members = [{ outcome: "on_condition", task: "Vibration check", task_id: "t1", interval: 4, interval_unit: "weeks", check_from: from },
    { outcome: "on_condition", task: "Oil sample", task_id: "t2", interval: 12, interval_unit: "weeks", check_from: { pf_interval: 24, pf_unit: "weeks" } }];
  const rows = positionRcmRows({ positions: [{ id: "p", name: "Pump", depth: 0, functions: [], unassigned: [
    { id: "m", text: "Bearing wears", decision: { ...one, check_from: from } }, { id: "n", text: "Oil fouls", decision: { ...one, outcomes: members } }] }] });
  const point = ["P-1-VIB", "mm/s", 7.1, "", "8 weeks", "1 week"];
  // The same cells as the Excel file's: backend/tests/test_task_needs.py.
  assert.deepEqual(cells(rows[1], ...CHECK_HEADER), point);
  assert.deepEqual(cells(rows[1], "Tools"), ["Analyser × 1"]); // the point isn't a tool a like position would get
  assert.deepEqual(cells(rows[3], ...CHECK_HEADER), point);
  assert.deepEqual(cells(rows[4], ...CHECK_HEADER), ["", "", "", "", "24 weeks", ""]);
  // A combination's further task says what its next one counts from too.
  assert.deepEqual(cells(rows[4], "Task", "Next one counts from"), ["Oil sample", "The plan's dates"]);
  assert.ok(!positionRcmCsv({ fmea_only: true, positions: [] }).includes("P-F interval"));
});

test("a file whose columns all matched needs no looking over: the app's own export, or a plain one", () => {
  const columns = ["Function", "Failure mode", "Evidence check", "Action priority", "How often"]; // the last from the Excel file
  assert.equal(columnsAllMatched(columns, { function: "Function", mode: "Failure mode" }), 2);
  assert.equal(columnsAllMatched([...columns, "Notes from Sam"], { function: "Function", mode: "Failure mode" }), 0);
  assert.equal(columnsAllMatched(["Task", "Interval"], { task: "Task", interval: "Interval" }), 2);
  assert.equal(columnsAllMatched(["Task"], { task: "Task", action: "Task" }), 0); // one column used twice: worth a look
  assert.equal(columnsAllMatched([], {}), 0);
  assert.equal(columnsAllMatched(null, null), 0);
});
