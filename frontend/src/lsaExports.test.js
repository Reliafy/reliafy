import { test } from "node:test";
import assert from "node:assert/strict";
import { needColumns, needsCsv, NEED_COLUMNS, needsRows, partsCsv, PART_COLUMNS, supportSheets, timesAYear, toolRows, toolsCsv, TOOL_COLUMNS } from "./lsaExports.js";
import { cellText, lsaCsv, tradeText } from "./lsaTab.js";

// A skid with two alike pump sets, five tasks each.
const set = (name) => [
  { name: "Leak check", interval: 1, unit: "weeks", kind: "on_condition", modes: [{ text: "Seal leaks", function: "Pump water", failure: "No flow" }],
    resources: { labour: [{ trade: "Operator", people: 1, hours: 0.1 }] } },
  { name: "Vibration check", interval: 1, unit: "months", kind: "on_condition",
    resources: { labour: [{ trade: "Technician", people: 1, hours: 0.25 }], tools: [{ name: "Vibration meter" }] } },
  { name: "Flow test", interval: 3, unit: "months", kind: "on_condition",
    resources: { labour: [{ trade: "Technician", people: 1, hours: 0.5 }], tools: [{ name: "Clamp-on flowmeter" }] } },
  { name: "Replace coupling", interval: 12, unit: "months", kind: "fixed_interval",
    resources: { labour: [{ trade: "Fitter", people: 2, hours: 1.5 }], tools: [{ name: "Alignment kit" }, { name: "Torque wrench", qty: 2 }],
                 spares: [{ part_id: "p1", part_number: "CE-42", name: "Coupling element", qty: 2, unit_cost: 65 }] } },
  { name: "Oil change", interval: 6, unit: "months", kind: "fixed_interval",
    resources: { labour: [{ trade: "Fitter", people: 1, hours: 0.5 }], consumables: [{ name: "ISO VG 68 oil", qty: 0.5, unit: "L", cost: 4.5 }] } },
].map((t) => ({ ...t, id: `${name}-${t.name}`, subject: { id: name, name, within: "Skid" } }));
const skid = [...set("Pump set 1"), ...set("Pump set 2")];
const table = (csv) => csv.split("\n").map((l) => l.split(","));

test("needsCsv: one row for each thing each task needs, quantity and unit in their own columns", () => {
  const rows = table(needsCsv(skid));
  assert.deepEqual(rows[0], needColumns());
  assert.deepEqual(rows[0].slice(0, NEED_COLUMNS.length), NEED_COLUMNS); // what was there keeps its place
  const at = (row, col) => row[NEED_COLUMNS.indexOf(col)];
  const of = (need) => rows.slice(1).filter((r) => at(r, "Need") === need);
  // Each set: five labour lines, four tools, a spare and a consumable.
  assert.deepEqual([of("Labour").length, of("Tool").length, of("Spare").length, of("Consumable").length, rows.length - 1], [10, 8, 2, 2, 22]);
  const spare = of("Spare")[0];
  assert.deepEqual(["Position", "In", "Part number", "Name", "Quantity", "Unit", "Quantity a year", "Cost each time"].map((c) => at(spare, c)),
    ["Pump set 1", "Skid", "CE-42", "Coupling element", "2", "each", "2", "130"]);
  const labour = of("Labour").find((r) => at(r, "Task") === "Replace coupling");
  assert.deepEqual(["Name", "Quantity", "Unit", "People", "Hours each"].map((c) => at(labour, c)), ["Fitter", "3", "h", "2", "1.5"]);
  const oil = of("Consumable")[0];
  assert.deepEqual(["Name", "Quantity", "Unit", "Times a year", "Quantity a year", "Cost each time"].map((c) => at(oil, c)),
    ["ISO VG 68 oil", "0.5", "L", "2", "1", "4.5"]);
});

test("needsCsv: a task with nothing recorded keeps a row, and one by use or on an event has no yearly quantity", () => {
  const bare = { name: "Look over", interval: 1, unit: "weeks", subject: { name: "Skid" } };
  const byUse = { name: "Grease", interval: 500, unit: "hours", subject: { name: "Skid" }, resources: { tools: [{ name: "Grease gun" }], consumables: [{ name: "Grease", qty: 0.1, unit: "kg" }] } };
  const rows = table(needsCsv([bare, byUse])).slice(1);
  assert.equal(rows.length, 3);
  assert.equal(rows[0][NEED_COLUMNS.indexOf("Need")], "Nothing recorded");
  assert.ok(rows.every((r) => r.length === needColumns().length));
  assert.equal(rows[2][NEED_COLUMNS.indexOf("Quantity a year")], "");
  assert.equal(timesAYear(byUse), "by use");
  assert.equal(timesAYear({ on_event: true }), "on event");
});

test("needsCsv: each row carries its task's id, why it's done, its permits and downtime, and labour its cost at the trade's rate", () => {
  const calibrate = { id: "t9", name: "Calibrate the flowmeter", interval: 12, unit: "months", source: "statutory", reference: "NMI R 117",
    subject: { name: "Flowmeter" }, trade: "Technician",
    resources: { labour: [{ people: 2, hours: 1.5 }, { trade: "Rigger", people: 1, hours: 1 }], tools: [{ name: "Prover" }],
      access: { permits: ["Isolation permit", "Hot work"], downtime_hours: 2 } } };
  const heads = needColumns("£");
  assert.deepEqual(heads.slice(-6), ["Labour cost each time (£)", "Task ID", "Reason", "Reference", "Permits", "Downtime (h)"]);
  const rows = needsRows([calibrate, { ...skid[0], source: "rcm" }], [{ trade: "technician ", rate: 95 }, { trade: "Rigger", rate: null }]);
  const tail = (r) => r.slice(-6);
  // Two people for 1.5 h at 95 an hour; the task's own trade where the line names none.
  assert.deepEqual(tail(rows[1]), [285, "t9", "Law, regulation or standard", "NMI R 117", "Isolation permit; Hot work", 2]);
  assert.equal(tail(rows[2])[0], ""); // a trade with no rate: not priced, never 0
  assert.equal(tail(rows[3])[0], ""); // a tool isn't labour
  assert.deepEqual(tail(rows[4]).slice(1), ["Pump set 1-Leak check", "RCM decision", "", "", ""]);
});

test("toolsCsv: each tool once, the tasks that use it and how many times a year", () => {
  assert.deepEqual(toolRows(skid).map((r) => [r.name, r.qty, Math.round(r.uses), r.tasks.length]),
    [["Alignment kit", 1, 2, 2], ["Clamp-on flowmeter", 1, 8, 2], ["Torque wrench", 2, 2, 2], ["Vibration meter", 1, 24, 2]]);
  const rows = table(toolsCsv(skid));
  assert.deepEqual(rows[0], TOOL_COLUMNS);
  assert.deepEqual(rows[4], ["Vibration meter", "1", "24", "", "Vibration check", "Pump set 1; Pump set 2"]);
  // The same tool typed with other capitals is one tool; a task by use is counted apart.
  const one = toolRows([...skid, { name: "Check", interval: 500, unit: "hours", resources: { tools: [{ name: "torque Wrench " }] } }]);
  assert.equal(one.length, 4);
  assert.equal(one.find((r) => r.name === "Torque wrench").uncounted, 1);
});

test("a task's trade is the one typed on it, or those its labour names", () => {
  assert.equal(tradeText({ trade: "Electrician", resources: { labour: [{ trade: "Fitter", hours: 1 }] } }), "Electrician");
  assert.equal(tradeText({ resources: { labour: [{ trade: "Fitter", hours: 1 }, { trade: "fitter", hours: 2 }, { trade: "Rigger", hours: 1 }] } }), "Fitter, Rigger");
  assert.equal(tradeText({}), "");
  assert.equal(cellText(skid[1], "trade"), "Technician");
  assert.match(lsaCsv([skid[1]]).split("\n")[1], /,1 month,Technician,/);
});

test("partsCsv: every part with how many go into one, and what the planned tasks use of it in a year", () => {
  const structure = { rollup: [
    { id: "p0", level: "LRU", part_number: "CPL", name: "Coupling", total: 2, unit: "each", unit_cost: null },
    { id: "p1", level: "SRU", part_number: "CE-42", name: "Coupling element", total: 2, unit: "each", unit_cost: 65 }] };
  const rows = table(partsCsv(structure, skid));
  assert.deepEqual(rows[0], PART_COLUMNS);
  assert.deepEqual(rows[1], ["LRU", "CPL", "Coupling", "", "2", "each", "", "", "No planned task"]);
  // Two sets, two elements each, once a year.
  assert.deepEqual(rows[2], ["SRU", "CE-42", "Coupling element", "", "2", "each", "65", "4", "Replace coupling"]);
  // With no design to read tasks from the planned use is blank; a task by use has no yearly figure.
  assert.deepEqual(table(partsCsv(structure))[2].slice(6), ["65", "", ""]);
  const byUse = [{ name: "Swap", interval: 4000, unit: "hours", resources: { spares: [{ part_id: "p1", qty: 1 }] } }];
  assert.deepEqual(table(partsCsv(structure, byUse))[2].slice(7), ["by use", "Swap"]);
});

test("one workbook: a sheet for each file the tabs export, the parts list only where there is one", () => {
  const modes = [["Failure mode"], ["Seal leaks"]];
  const structure = { part: { part_number: "FT" }, rollup: [] };
  const names = (o) => supportSheets(o).map((s) => s.name);
  assert.deepEqual(names({ tasks: [], modes }), ["Tasks", "Needs", "Support equipment", "RCM and FMECA"]);
  assert.deepEqual(names({ tasks: [], modes, structure }), ["Tasks", "Needs", "Support equipment", "RCM and FMECA", "Parts list"]);
  const sheets = supportSheets({ tasks: skid, modes, structure });
  // The same rows as the separate files.
  assert.equal(sheets[1].rows.length, table(needsCsv(skid)).length);
  assert.deepEqual(sheets[3].rows, modes);
});
