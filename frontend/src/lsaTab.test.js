import { test } from "node:test";
import assert from "node:assert/strict";
import {
  TASK_COLUMNS, lsaColumns, cadenceFor, cadenceWords, cantJoin, cellText, daysLate, freeTasks, kindText, lateText, nextSort, nextVisit, ordinal, packageScope, parseSort, searchTasks, sortParam, sortTasks, tickAll, tickState, proposalBatch, proposalProblem, proposalRows, renameRow, toggleRow, visitRuleText, nthVisitsText, annualLsa, annualText, cleanSection, labourYear, labourYearText, countTitle, lsaCsv, lsaRollup, rollupLines, sectionDraft, partLabel, partStart,
} from "./lsaTab.js";

const pkg = (over) => ({ id: "x", name: "X", status: "active", parent: null, task_count: 0, cadence: { text: "every Saturday" }, ...over });

test("scope, cadence and visit rules in words", () => {
  assert.deepEqual(packageScope({ type: "pos", key: "p1" }), { position_id: "p1" });
  assert.deepEqual(packageScope({ type: "loc", key: "l1" }), { location_id: "l1" });
  assert.equal(packageScope({ type: "item", key: "i" }), null);
  assert.equal(cadenceWords(pkg()), "Every Saturday");
  assert.equal(ordinal(1), "1st");
  assert.equal(ordinal(12), "12th");
  assert.equal(ordinal(22), "22nd");
  // PLN-SCH-02: it says which visits count (from the first: every 4th is 1, 5, 9).
  assert.equal(visitRuleText({ visit_rule: "nth", every_nth: 4 }), "every 4th visit (1, 5, 9…)");
  assert.equal(nthVisitsText(3), "Visits 1, 4, 7 and so on: the first visit, then every 3rd.");
  assert.equal(nthVisitsText(""), "");
  assert.equal(visitRuleText({ visit_rule: "every" }), "every visit");
});

test("late: the open work order says, or the visit still to do; with neither, a visit past its tolerance", () => {
  assert.equal(daysLate(pkg({ open_work_order: { late: true, days_late: 3 } }), "2026-11-20"), 3);
  assert.equal(daysLate(pkg({ open_work_order: { late: false } }), "2026-11-20"), 0);
  const due = pkg({ next_visit: "2026-11-14", tolerance: { amount: 1, enforced: true } });
  assert.equal(daysLate(due, "2026-11-15"), 0);
  assert.equal(daysLate(due, "2026-11-18"), 3);
  assert.equal(daysLate({ ...due, pause: { until: null } }, "2026-11-18"), 0);
  // Deferred to 20 Nov: on time to then, or to the end of its own window when that's later.
  const moved = { ...due, next_visit: "2026-11-20", visit: { original_due: due.next_visit, due: "2026-11-20" } };
  assert.equal(daysLate(moved, "2026-11-20"), 0);
  assert.equal(daysLate(moved, "2026-11-22"), 2);
  assert.equal(daysLate({ ...moved, tolerance: { amount: 14, enforced: true } }, "2026-11-22"), 0);
  assert.equal(lateText(due, "2026-11-16"), "1 day late");
  assert.equal(lateText(due, "2026-11-15"), "");
  // Its visit of 14 Nov passed with no work order raised for it.
  const owed = pkg({ next_visit: "2026-11-14", owed_visit: { visit_on: "2026-11-14", late: true, days_late: 6, visits_missed: 1 } });
  assert.equal(lateText(owed, "2026-11-20"), "6 days late");
  assert.equal(daysLate({ ...owed, owed_visit: { ...owed.owed_visit, late: false, days_late: 0 } }, "2026-11-20"), 0);
});

test("late by its hour meter, it's said in hours", () => {
  const by_meter = { due_at: 500, late_after: 550, over: 10, known: true };
  assert.equal(lateText(pkg({ open_work_order: { late: true, days_late: 1, by_meter } }), "2026-11-20"), "10 h late");
  assert.equal(lateText(pkg({ owed_visit: { late: true, days_late: 0, by_meter: { ...by_meter, over: 1250.5 } } }), "2026-11-20"), "1,250.5 h late");
  assert.equal(lateText(pkg({ open_work_order: { late: false, by_meter: { ...by_meter, over: 0 } } }), "2026-11-20"), "");
});

test("the Interval cell has both limits, as the task reads", () => {
  assert.equal(cellText({ interval: 1000, unit: "hours", also_interval: 6, also_unit: "months" }, "interval"), "1,000 hours or 6 months");
  assert.equal(cellText({ interval: 1, unit: "months", rule_text: "the first Saturday of every month" }, "interval"), "the first Saturday of every month");
});

test("the proposal table: tick, rename, batch", () => {
  const drafts = [
    { ref: "p1", name: "Pool weekly check", layer_of: null, create: { name: "Pool weekly check", position_id: "s", weekday: "saturday", tasks: ["t1"] }, tasks: [{ id: "t1", name: "Skim" }] },
    { ref: "p2", name: "Pool monthly check", layer_of: "p1", create: { name: "Pool monthly check", parent_id: "@p1", tasks: ["t2"] }, tasks: [{ id: "t2", name: "Clean cell" }, { id: "t1", name: "Skim" }] },
  ];
  let rows = proposalRows(drafts);
  rows = toggleRow(rows, "p1", false);
  assert.deepEqual(rows.map((r) => r.ticked), [false, false]);
  assert.equal(proposalProblem(rows), "Tick at least one package to make.");
  rows = toggleRow(rows, "p2", true);
  assert.deepEqual(rows.map((r) => r.ticked), [true, true]);
  rows = renameRow(rows, "p1", "Saturday walk");
  const batch = proposalBatch(rows, { tolerance: "1" });
  assert.deepEqual(batch[0], { ref: "p1", name: "Saturday walk", position_id: "s", weekday: "saturday", tasks: ["t1"], tolerance: 1, tolerance_unit: "days" });
  assert.equal(batch[1].parent_id, "@p1");
  assert.equal(batch[1].tolerance, undefined);
  assert.equal(proposalProblem(renameRow(rows, "p2", " ")), "Give every ticked package a name.");
  assert.deepEqual(freeTasks({ drafts }).map((t) => t.name), ["Clean cell", "Skim"]);
  // Adding to one package: only its kind, by operating hours or by the calendar.
  const both = [{ tasks: [{ id: "o", name: "Oil", unit: "hours" }, { id: "s", name: "Skim", unit: "weeks" }] }];
  assert.deepEqual(freeTasks({ drafts: both }, pkg()).map((t) => t.name), ["Skim"]);
  assert.deepEqual(freeTasks({ drafts: both }, pkg({ cadence: { unit: "hours" } })).map((t) => t.name), ["Oil"]);
});

test("the Summary's next visit", () => {
  assert.equal(nextVisit([{ due_by: "interval", next_due: "2026-11-01" }]), null);
  assert.deepEqual(nextVisit([
    { due_by: "package", package: { id: "a", name: "Weekly" }, next_due: "2026-11-14" },
    { due_by: "package", package: { id: "a", name: "Weekly" }, next_due: "2026-11-21" },
  ]), { id: "a", name: "Weekly", on: "2026-11-14" });
});

const task = (over) => ({
  id: "t", name: "Task", subject: { id: "p", name: "Pump" }, modes: [], kind: "fixed_interval", interval: 1, unit: "months",
  trigger: null, on_event: false, trade: "", next_due: null, package: null, why_not: null, ...over,
});
const tasks = [
  task({ id: "a", name: "Grease bearings", subject: { name: "Pump 2" }, interval: 3, unit: "months", next_due: "2026-12-01", trade: "Fitter",
         modes: [{ id: "m", text: "Bearing worn", function: "Pump water", failure: "No flow" }] }),
  task({ id: "b", name: "Check pH", subject: { name: "Pool" }, kind: "on_condition", interval: 1, unit: "weeks", next_due: "2026-11-14",
         package: { id: "k", name: "Pool weekly" } }),
  task({ id: "c", name: "Test alarm", subject: { name: "Pool" }, kind: "failure_finding", interval: 6, unit: "months" }),
  task({ id: "d", name: "Clear drain", subject: { name: "Pump 2" }, on_event: true, trigger: { text: "120 mm rain" }, interval: null }),
];

test("the table's cells in words", () => {
  assert.equal(kindText(tasks[1]), "On condition");
  assert.equal(kindText(tasks[3]), "on event: 120 mm rain");
  assert.equal(cellText(tasks[0], "interval"), "3 months");
  assert.equal(cellText(tasks[1], "interval"), "1 week");
  assert.equal(cellText(tasks[3], "interval"), "");
  assert.equal(cellText(tasks[0], "mode"), "Bearing worn");
  assert.equal(cellText(tasks[1], "package"), "Pool weekly");
});

test("search: every word somewhere in the row, the failure mode's function and failure too", () => {
  assert.deepEqual(searchTasks(tasks, "").map((t) => t.id), ["a", "b", "c", "d"]);
  assert.deepEqual(searchTasks(tasks, "pool").map((t) => t.id), ["b", "c"]);
  assert.deepEqual(searchTasks(tasks, "no flow fitter").map((t) => t.id), ["a"]);
  assert.deepEqual(searchTasks(tasks, "POOL weekly").map((t) => t.id), ["b"]);
  assert.deepEqual(searchTasks(tasks, "rain").map((t) => t.id), ["d"]);
});

test("sort: a click sorts by one column, again reverses, again clears; shift adds a key", () => {
  let keys = nextSort([], "due");
  assert.deepEqual(keys, [{ col: "due", dir: 1 }]);
  assert.deepEqual(nextSort(keys, "due"), [{ col: "due", dir: -1 }]);
  assert.deepEqual(nextSort([{ col: "due", dir: -1 }], "due"), []);
  assert.deepEqual(nextSort(keys, "task"), [{ col: "task", dir: 1 }]);
  keys = nextSort([{ col: "position", dir: 1 }], "interval", true);
  assert.equal(sortParam(keys), "position,interval");
  assert.equal(sortParam(nextSort(keys, "interval", true)), "position,-interval");
  assert.equal(sortParam(nextSort(nextSort(keys, "interval", true), "interval", true)), "position");
  assert.deepEqual(parseSort("position,-interval,bogus"), [{ col: "position", dir: 1 }, { col: "interval", dir: -1 }]);
  assert.deepEqual(parseSort(null), []);
  // Blank values last either way; intervals by length.
  assert.deepEqual(sortTasks(tasks, parseSort("due")).map((t) => t.id), ["b", "a", "c", "d"]);
  assert.deepEqual(sortTasks(tasks, parseSort("-due")).map((t) => t.id), ["a", "b", "c", "d"]);
  assert.deepEqual(sortTasks(tasks, parseSort("interval")).map((t) => t.id), ["b", "a", "c", "d"]);
  assert.deepEqual(sortTasks(tasks, parseSort("position,-interval")).map((t) => t.id), ["c", "b", "a", "d"]);
  // No keys: position, then task.
  assert.deepEqual(sortTasks(tasks, []).map((t) => t.id), ["b", "c", "d", "a"]);
});

test("ticking, and a new package's cadence from the tasks ticked", () => {
  const shown = tasks.slice(0, 2);
  let picked = new Set(["c"]);
  assert.equal(tickState(shown, picked), "none");
  picked = tickAll(shown, picked, true);
  assert.deepEqual([...picked].sort(), ["a", "b", "c"]);
  assert.equal(tickState(shown, picked), "all");
  assert.equal(tickState(shown, new Set(["a"])), "some");
  assert.deepEqual([...tickAll(shown, picked, false)], ["c"]);
  assert.deepEqual(cadenceFor([tasks[1], task({ interval: 1, unit: "weeks" }), tasks[0]]), { every: 1, unit: "weeks", mixed: true });
  assert.deepEqual(cadenceFor([task({ interval: 14, unit: "days" })]), { every: 2, unit: "weeks", mixed: false });
  assert.deepEqual(cadenceFor([task({ interval: 1, unit: "years" })]), { every: 12, unit: "months", mixed: false });
  assert.deepEqual(cadenceFor([tasks[3]]), { every: 1, unit: "weeks", mixed: false });
  assert.deepEqual(cantJoin([tasks[0], task({ id: "z", why_not: "by use" })]).map((t) => t.id), ["z"]);
});

// ---- the LSA ------------------------------------------------------------------------------

const res = (r) => ({ labour: [], tools: [], spares: [], consumables: [], access: {}, method: "", labour_hours: 0, people: 0, ...r });
const test1 = {
  id: "t1", name: "Test the water", trade: "Pool technician", interval: 1, unit: "weeks",
  resources: res({ labour: [{ trade: "", people: 1, hours: 0.5 }], labour_hours: 0.5, people: 1,
    tools: [{ name: "photometer", qty: 1 }], consumables: [{ name: "DPD tablets", qty: 2, unit: "each", cost: 1 }],
    access: { permits: ["chemical handling"] }, method: "Home kit" }),
};
const clean1 = {
  id: "t2", name: "Clean the cell", trade: "", interval: 3, unit: "months",
  resources: res({ labour: [{ trade: "Pool technician", people: 2, hours: 1 }], labour_hours: 2, people: 2,
    tools: [{ name: "Photometer", qty: 2 }, { name: "Brush" }],
    spares: [{ part_id: "p1", part_number: "CELL-1", name: "Chlorinator cell", qty: 1 }, { name: "O-ring", qty: 2 }],
    consumables: [{ name: "DPD tablets", qty: 3, unit: "each" }, { name: "Acid", qty: 1, unit: "L" }],
    access: { permits: ["Chemical handling", "Isolation"] } }),
};

test("the LSA columns name what's needed, labour by trade with its unit, and sort hours as numbers", () => {
  assert.deepEqual(["hours", "people", "tools", "spares", "consumables", "method"].map((c) => cellText(clean1, c)),
    ["Pool technician 2 h", "2", "Photometer, Brush", "Chlorinator cell, O-ring", "DPD tablets, Acid", ""]);
  // A line with no trade takes the task's; past two names, how many more.
  assert.equal(cellText(test1, "hours"), "Pool technician 0.5 h");
  const many = { ...clean1, resources: res({ labour_hours: 1.5, labour: [{ trade: "", people: 1, hours: 1.5 }],
    tools: [{ name: "Torque wrench" }, { name: "Multimeter" }, { name: "Torch" }], spares: [{ part_number: "CELL-1", qty: 1 }] }) };
  assert.equal(cellText(many, "hours"), "1.5 h");
  assert.equal(cellText(many, "tools"), "Torque wrench, Multimeter +1");
  assert.equal(cellText(many, "spares"), "CELL-1");
  assert.equal(countTitle(clean1, "hours"), "2 × Pool technician for 1 h");
  assert.equal(cellText(test1, "method"), "Home kit");
  assert.equal(cellText({ id: "x" }, "hours"), "");
  assert.equal(countTitle(clean1, "tools"), "2 × Photometer\nBrush");
  const bare = { id: "t3", name: "Look", subject: { name: "A" } };
  assert.deepEqual(sortTasks([clean1, bare, test1], [{ col: "hours", dir: 1 }]).map((t) => t.id), ["t1", "t2", "t3"]);
  assert.deepEqual(sortTasks([test1, clean1, bare], [{ col: "hours", dir: -1 }]).map((t) => t.id), ["t2", "t1", "t3"]);
  assert.deepEqual(parseSort("-hours,tools"), [{ col: "hours", dir: -1 }, { col: "tools", dir: 1 }]);
});

test("the rollup of the ticked tasks adds up what the visit needs, as the server does", () => {
  const r = lsaRollup([clean1, test1]);
  assert.equal(r.tasks, 2);
  assert.equal(r.labour_hours, 2.5);
  assert.deepEqual(r.labour, [{ trade: "Pool technician", hours: 2.5, people: 2 }]);
  assert.deepEqual(r.tools, [{ name: "Brush", qty: null }, { name: "Photometer", qty: 2 }]);
  assert.deepEqual(r.spares.map((x) => [x.name, x.qty]), [["Chlorinator cell", 1], ["O-ring", 2]]);
  assert.deepEqual(r.consumables, [{ name: "Acid", unit: "L", qty: 1, cost: null }, { name: "DPD tablets", unit: "each", qty: 5, cost: 1 }]);
  assert.deepEqual(r.permits, ["Chemical handling", "Isolation"]);
  assert.deepEqual(rollupLines(r).map((l) => l.label), ["Labour", "Tools", "Spares to stage", "Consumables", "Permits"]);
  assert.equal(rollupLines(r)[0].text, "2.5 h (Pool technician 2.5 h)");
  assert.equal(rollupLines(r)[2].text, "1 × CELL-1 Chlorinator cell, 2 × O-ring");
  assert.deepEqual(rollupLines(lsaRollup([])), []);
});

test("annual labour counts calendar tasks by their interval and leaves out the rest, saying so", () => {
  // 0.5 h weekly = 26.1 h; 2 h every 3 months = 8 h.
  const a = annualLsa([test1, clean1]);
  assert.equal(a.hours, 34.1);
  assert.equal(a.spareLines, 2);
  assert.equal(annualText(a), "Annual labour: 34.1 h; spares: 2 lines");
  const ev = { ...test1, on_event: true };
  const use = { ...clean1, unit: "hours", interval: 500 };
  const b = annualLsa([ev, use]);
  assert.deepEqual([b.hours, b.onEvent, b.byUse], [0, 1, 1]);
  assert.equal(annualText(b), "Annual labour: 0 h; spares: 2 lines (left out: 1 raised by an event, 1 counted by use)");
  assert.equal(annualText(annualLsa([{ id: "x", unit: "weeks", interval: 1 }])), "");
});

test("a section is saved cleaned: empty rows dropped, numbers as numbers, nothing left is null", () => {
  assert.deepEqual(cleanSection("labour", [{ trade: " Fitter ", people: "2", hours: "1.5" }, { trade: "", people: "", hours: "" }]),
    [{ trade: "Fitter", people: 2, hours: 1.5 }]);
  assert.equal(cleanSection("labour", [{ trade: "", people: "1", hours: "" }]), null);
  assert.deepEqual(cleanSection("tools", [{ name: "Photometer", qty: "", note: "", point_id: "pt1" }, { name: " " }]), [{ name: "Photometer", point_id: "pt1" }]);
  assert.deepEqual(cleanSection("spares", [{ part_id: "p1", name: "", qty: "" }]), [{ part_id: "p1", qty: 1 }]);
  assert.deepEqual(cleanSection("consumables", [{ name: "Grease", qty: "0.2", unit: "kg", cost: "" }]), [{ name: "Grease", qty: 0.2, unit: "kg" }]);
  assert.deepEqual(cleanSection("access", { downtime_hours: "2", permits: "Hot work, , Confined space", isolation: "", access_equipment: "" }),
    { downtime_hours: 2, permits: ["Hot work", "Confined space"] });
  assert.equal(cleanSection("access", { downtime_hours: "", permits: "", isolation: "", access_equipment: "" }), null);
  assert.equal(cleanSection("method", "  "), null);
  assert.equal(cleanSection("duration_hours", "3"), 3);
  // And back: what the inputs hold.
  assert.deepEqual(sectionDraft("labour", clean1.resources), [{ trade: "Pool technician", people: "2", hours: "1" }]);
  assert.deepEqual(sectionDraft("access", test1.resources), { downtime_hours: "", permits: "chemical handling", isolation: "", access_equipment: "" });
  assert.deepEqual(cleanSection("labour", sectionDraft("labour", clean1.resources)), clean1.resources.labour);
});

test("the CSV names the tools, spares and consumables and gives the labour in full", () => {
  const csv = lsaCsv([{ ...clean1, subject: { name: "Chlorinator" }, modes: [] }]).split("\n");
  assert.match(csv[0], /^Position,Failure mode,Task,From,Kind,Interval,Trade,Next due,Package,Cost each time,Labour \(h\),People,Method,Labour,Tools,Spares,Consumables,/);
  assert.match(csv[1], /^Chlorinator,,Clean the cell,RCM,/);
  assert.match(csv[1], /,2,2,,2 × Pool technician for 1 h,2 × Photometer; Brush,1 × CELL-1 Chlorinator cell; 2 × O-ring,/);
});

test("the CSV's Instructions column carries each task's instructions (the task-table rows have them)", () => {
  const csv = lsaCsv([{ ...clean1, subject: { name: "Chlorinator" }, modes: [], instructions: "Isolate, then lift the cell out." }]).split("\n");
  assert.match(csv[0], /,Instructions,Position path$/);
  assert.match(csv[1], /,"Isolate, then lift the cell out\.",Chlorinator$/);
});

test("a design's LSA table leaves out Next due and Package: they belong to the built items", () => {
  assert.deepEqual(lsaColumns(), TASK_COLUMNS);
  const design = lsaColumns({ design: true }).map((c) => c.id);
  assert.ok(!design.includes("due") && !design.includes("package"));
  assert.deepEqual(design, TASK_COLUMNS.map((c) => c.id).filter((id) => id !== "due" && id !== "package"));
});

test("taskOnText: a task named with the position it's on and what that sits in", async () => {
  const { taskOnText } = await import("./lsaTab.js");
  assert.equal(taskOnText({ name: "Check", subject: { name: "Drive motor", within: "Pump 3" } }), "Check (Pump 3 › Drive motor)");
  assert.equal(taskOnText({ name: "Check", subject: { name: "Pump 3" } }), "Check (Pump 3)");
  assert.equal(taskOnText({ name: "Check" }), "Check");
});

test("labourYear: hours a year by trade, from each task's labour and interval, priced at trade rates", () => {
  // One pump set's five tasks (two identical pump sets on the skid), per visit:
  // flow test every 3 months 0.5 h technician, leak check weekly 0.1 h operator,
  // oil change every 6 months 0.5 h fitter, coupling every 12 months 1.5 h fitter,
  // vibration check monthly 0.25 h technician.
  const set = (n) => [
    { name: `Flow test ${n}`, interval: 3, unit: "months", resources: { labour: [{ trade: "Technician", people: 1, hours: 0.5 }] } },
    { name: `Leak check ${n}`, interval: 1, unit: "weeks", resources: { labour: [{ trade: "Operator", people: 1, hours: 0.1 }] } },
    { name: `Oil change ${n}`, interval: 6, unit: "months", resources: { labour: [{ trade: "Fitter", people: 1, hours: 0.5 }] } },
    { name: `Coupling ${n}`, interval: 12, unit: "months", resources: { labour: [{ trade: "Fitter", people: 1, hours: 1.5 }] } },
    { name: `Vibration ${n}`, interval: 1, unit: "months", resources: { labour: [{ trade: "Technician", people: 1, hours: 0.25 }] } },
  ];
  const rates = [{ trade: "Fitter", rate: 110 }, { trade: "operator", rate: 60 }, { trade: "Technician", rate: 95 }, { trade: "Pool owner", rate: null }];
  const y = labourYear([...set(1), ...set(2)], rates);
  // By hand: technician 2 × (0.5 × 4 + 0.25 × 12) = 10 h; fitter 2 × (0.5 × 2 + 1.5 × 1) = 5 h;
  // operator 2 × 0.1 × 52.18 (365.25 / 7 visits a year) = 10.44 h. 25.44 h in all.
  const h = Object.fromEntries(y.rows.map((x) => [x.trade, x.hours]));
  assert.equal(h.Technician, 10);
  assert.equal(h.Fitter, 5);
  assert.equal(h.Operator, 10.44);
  assert.equal(y.hours, 25.44);
  assert.equal(y.counted, 10);
  // Cost a year: 10 × 95 + 5 × 110 + 10.4357 × 60 = 950 + 550 + 626.14 = 2,126.14.
  assert.equal(y.cost, 2126.14);
  assert.match(labourYearText(y), /^25\.4 h \(Operator 10\.4 h, Technician 10 h, Fitter 5 h\), about \$2,126 at trade rates\.$/);
});

test("labourYear: tasks with no fixed interval are left out and named; trades with no rate are listed", () => {
  const y = labourYear([
    { name: "Weekly check", interval: 1, unit: "weeks", resources: { labour: [{ trade: "Fitter", people: 2, hours: 1 }] } },
    { name: "After a trip", on_event: true, resources: { labour: [{ trade: "Fitter", hours: 3 }] } },
    { name: "Every 500 run hours", interval: 500, unit: "hours", resources: { labour: [{ trade: "Fitter", hours: 2 }] } },
    { name: "No labour", interval: 1, unit: "weeks", resources: {} },
  ], [{ trade: "Electrician", rate: 120 }]);
  assert.equal(y.counted, 1);
  assert.deepEqual(y.leftOut, ["After a trip", "Every 500 run hours"]);
  assert.equal(y.hours, 104.36); // 2 people × 1 h × 52.18 visits
  assert.equal(y.cost, null);
  assert.equal(labourYearText(y), "104.4 h (Fitter 104.4 h). Left out, no fixed interval: After a trip, Every 500 run hours.");
  assert.equal(labourYearText(labourYear([])), "");
});

test("rollupLines names the labour line as asked (per visit)", () => {
  const r = lsaRollup([{ trade: "Fitter", resources: { labour: [{ hours: 2 }] } }]);
  assert.equal(rollupLines(r, "Labour per visit")[0].label, "Labour per visit");
});

test("cleanSection: an emptied downtime or elapsed time clears (null), not the old value", () => {
  assert.equal(cleanSection("access", { downtime_hours: "", permits: "", isolation: "", access_equipment: "" }), null);
  assert.deepEqual(cleanSection("access", { downtime_hours: "", permits: "", isolation: "Lock out", access_equipment: "" }), { isolation: "Lock out" });
  assert.equal(cleanSection("duration_hours", ""), null);
  assert.equal(cleanSection("duration_hours", "0"), 0);
});

test("tasks by operating hours make a package by hours, longer ones on every Nth visit", async () => {
  const { hoursCadenceFor } = await import("./lsaTab.js");
  const air = { id: "a", unit: "hours", interval: 50 };
  const oil = { id: "o", unit: "hours", interval: 100 };
  const odd = { id: "x", unit: "hours", interval: 75 };
  assert.deepEqual(hoursCadenceFor([oil, air]), {
    every: 50, unit: "hours", members: [{ task_id: "o", visit_rule: "nth", every_nth: 2 }, "a"], mixed: false });
  assert.equal(hoursCadenceFor([air, odd]).mixed, true);
  assert.deepEqual(hoursCadenceFor([air, odd]).members, ["a", "x"]);
  assert.equal(hoursCadenceFor([air, { id: "w", unit: "weeks", interval: 1 }]), null);
  assert.equal(hoursCadenceFor([]), null);
});

import { intervalsText, packageMembers, packageNameFor, visitPlanText } from "./lsaTab.js";

test("a new package's tasks: a whole multiple of its interval on every Nth visit, named from the interval", () => {
  const tasks = [
    { id: "a", name: "Blades", interval: 50, unit: "hours" },
    { id: "b", name: "Oil", interval: 100, unit: "hours" },
    { id: "c", name: "Belt", interval: 75, unit: "hours" },
  ];
  assert.deepEqual(packageMembers(tasks, 50, "hours"), ["a", { task_id: "b", visit_rule: "nth", every_nth: 2 }, "c"]);
  // The interval changed to 25 h: each comes on every 2nd, 4th or 3rd visit.
  assert.deepEqual(packageMembers(tasks, 25, "hours").map((m) => m.every_nth), [2, 4, 3]);
  assert.equal(visitPlanText(tasks, 50, "hours"), "On every visit: Blades, Belt. On every 2nd visit: Oil.");
  assert.equal(visitPlanText(tasks.slice(0, 1), 50, "hours"), "");
  assert.equal(intervalsText(tasks), "50 h (1 task), 100 h (1 task), 75 h (1 task)");
  assert.equal(intervalsText(tasks.slice(0, 1)), "");
  // Calendar: a yearly check on every 4th quarterly visit.
  assert.deepEqual(packageMembers([{ id: "y", interval: 1, unit: "years" }], 3, "months"), [{ task_id: "y", visit_rule: "nth", every_nth: 4 }]);
  assert.equal(packageNameFor(50, "hours"), "50 h service");
  assert.equal(packageNameFor(1, "months"), "Monthly service");
  assert.equal(packageNameFor(3, "months"), "3-monthly service");
});

// PLN-HND-01: labour typed on a new task is saved with it, as its LSA keeps labour.
import { needsUnfinished, typedLabour } from "./lsaTab.js";
test("labour typed on a new task becomes its LSA labour", () => {
  assert.deepEqual(typedLabour("3.5", " Fitter "), [{ trade: "Fitter", people: 1, hours: 3.5 }]);
  assert.deepEqual(typedLabour(3.5), [{ trade: "", people: 1, hours: 3.5 }]);
  assert.equal(typedLabour(""), null);
  assert.equal(typedLabour("0"), null);
});

test("a spare typed on a task starts a new part: its code as the part number, or its name", () => {
  assert.deepEqual(partStart(" Diaphragm kit DK-40 "), { part_number: "DK-40", name: "Diaphragm kit DK-40" });
  assert.deepEqual(partStart("O-ring 40 mm"), { part_number: "O-ring 40 mm", name: "O-ring 40 mm" });
  assert.deepEqual(partStart(""), { part_number: "", name: "" });
});

test("a trade with no hours yet waits for them, where a task's needs are kept as you go; a blank line, or 0 hours typed, doesn't", () => {
  assert.equal(needsUnfinished({ labour: [{ trade: "Fitter", people: "1", hours: "2" }, { trade: " Rigger ", people: "1", hours: "" }] }), "Give the hours for Rigger to save it.");
  assert.equal(needsUnfinished({ labour: [{ trade: "", people: "1", hours: "" }] }), null);
  assert.equal(needsUnfinished({ labour: [{ trade: "Fitter", people: "1", hours: "0" }] }), null);
  assert.equal(needsUnfinished(null), null);
});

test("a part's label has its number once", () => {
  assert.equal(partLabel({ part_number: "PK-7", name: "Probe kit" }), "PK-7 Probe kit");
  assert.equal(partLabel({ part_number: "PK-7", name: "PK-7" }), "PK-7"); // named by its number
  assert.equal(partLabel({ part_number: "PK-7", name: "Probe kit PK-7" }), "Probe kit PK-7");
  assert.equal(partLabel({ part_number: "", name: "Probe kit" }), "Probe kit");
});
