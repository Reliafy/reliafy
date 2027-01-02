// Run with: node --test src/
import { test } from "node:test";
import assert from "node:assert/strict";
import {
  PLAN_SUPPORTS, costText, parsePercent, percentText, dutyText, dutyWords, intervalBasis, parseCost, parseDuty, parseNumber, planColumns,
  planCounts, sharedTest, testEvery, planRows, rowProblems, setDuty, setGroup, setInterval, setIntervalBasis, setScheduleField, setTask,
  taskOf, taskSummary, toCalendar, toOperating, withTaskBasis, calendarNote, onCalendar,
} from "./rbdMaintenancePlan.js";

const block = (id, data = {}) => ({ id, type: "component", data: { label: id, ...data } });

test("the plan lists component blocks, not repeats, gates or standby groups", () => {
  const rows = planRows([
    block("a", { preventive: { policy: "block", interval: 100 } }),
    block("b", { repeat_of: "a" }),
    { id: "k", type: "knode", data: {} },
    { id: "s", type: "standby", data: {} },
    block("c", { inspection: { interval: 50 } }),
    block("d"),
  ]);
  assert.deepEqual(rows.map((r) => [r.id, r.task]), [["a", "block"], ["c", "test"], ["d", "none"]]);
});

test("a Series or Parallel (n identical) block gets a plan row: its task is every unit's (DES-J11)", () => {
  const rows = planRows([
    { id: "s", type: "series", data: { label: "Pumps", n: 3, preventive: { policy: "age", interval: 900 } } },
    { id: "p", type: "parallel", data: { label: "Fans" } },
    block("c"),
  ]);
  assert.deepEqual(rows.map((r) => [r.id, r.task, r.units]), [["s", "age", 3], ["p", "none", 2], ["c", "none", undefined]]);
});

test("the crew column shows only with limited crews; nothing the library can't do yet is offered", () => {
  assert.ok(!planColumns().includes("crew"));
  assert.ok(planColumns({ crews: true }).includes("crew"));
  assert.ok(planColumns().includes("restores"));
  assert.deepEqual(PLAN_SUPPORTS.restoration, ["as_new"]);
  assert.equal(PLAN_SUPPORTS.shutdowns, false);
});

test("duty is typed as a percentage and stored as a fraction", () => {
  assert.deepEqual(parseDuty("25"), { value: 0.25, error: null });
  assert.deepEqual(parseDuty(" 12.5 % "), { value: 0.125, error: null });
  assert.deepEqual(parseDuty(""), { value: null, error: null });
  assert.ok(parseDuty("0").error);
  assert.ok(parseDuty("120").error);
  assert.ok(parseDuty("half").error);
  assert.equal(dutyText(0.25), "25");
  assert.equal(dutyText(null), "");
});

test("duty in plain words, with hours a day on a calendar clock", () => {
  assert.equal(dutyWords(0.25, "Hours"), "Runs 25% of the time · about 6 h a day");
  assert.equal(dutyWords(0.5, "Cycles"), "Runs 50% of the time");
  assert.equal(dutyWords(null, "Hours"), "Runs all the time");
  assert.equal(dutyWords(1, "Hours"), "Runs all the time");
});

test("running time converts to calendar time through the duty, and back", () => {
  assert.equal(toCalendar(500, 0.25), 2000);
  assert.equal(toOperating(2000, 0.25), 500);
  assert.equal(toCalendar(500, null), null);
});

test("a task in running hours is stored as entered; Runs moves only its calendar time (#365)", () => {
  let d = setTask({ label: "Pump" }, "age");
  d = setDuty(d, 0.5);
  d = setInterval(d, 500, "operating");
  assert.equal(intervalBasis(d), "operating");
  assert.deepEqual(d.preventive, { policy: "age", interval: 500, basis: "operating" });
  assert.equal(onCalendar(500, d), 1000);
  // Change the duty: the running interval stays, its calendar time moves.
  d = setDuty(d, 0.25);
  assert.equal(d.preventive.interval, 500);
  assert.equal(calendarNote(500, d, "h"), "= 2,000 h on the calendar at Runs 25%");
  assert.match(taskSummary(d, "Hours"), /every 500 running h \(2,000 h on the calendar at Runs 25%\)/);
  // Back to the calendar keeps the same schedule.
  const cal = setIntervalBasis(d, "calendar");
  assert.deepEqual(cal.preventive, { policy: "age", interval: 2000 });
  // And to running time again converts through the duty.
  assert.deepEqual(setIntervalBasis(cal, "operating").preventive, { policy: "age", interval: 500, basis: "operating" });
});

test("a proof test takes running hours too: interval, first test and full test move together", () => {
  let d = setDuty(setTask({}, "test"), 0.25);
  d = setInterval(d, 8000);
  d = setScheduleField(setScheduleField(setScheduleField(d, "offset", 4000), "coverage", 0.9), "full_test", 40000);
  const run = setIntervalBasis(d, "operating");
  assert.deepEqual(run.inspection, { interval: 2000, offset: 1000, coverage: 0.9, full_test: 10000, basis: "operating" });
  assert.equal(taskOf(run), "test");
  assert.deepEqual(rowProblems(run, "Hours"), []);
  // Switching to a replacement keeps the unit with the interval.
  assert.deepEqual(setTask(run, "age").preventive, { policy: "age", interval: 2000, basis: "operating" });
});

test("a block saved with operating_interval reads as a running-hours task, same numbers", () => {
  const old = { duty: 0.5, maintenance_group: "g",
    preventive: { policy: "age", operating_interval: 500, interval: 1000, opportunity: 600 } };
  const d = withTaskBasis(old);
  assert.deepEqual(d.preventive, { policy: "age", interval: 500, basis: "operating", opportunity: 300 });
  assert.equal(onCalendar(d.preventive.interval, d), 1000);
  assert.equal(intervalBasis(old), "operating");
  // Editing writes the new shape.
  assert.equal(setScheduleField(old, "cost", 10).preventive.operating_interval, undefined);
  assert.equal(withTaskBasis({ preventive: { policy: "age", interval: 9 } }).preventive.interval, 9);
});

test("a threshold and a coverage are typed as percentages and kept as fractions", () => {
  assert.deepEqual(parsePercent("5"), { value: 0.05, error: null });
  assert.deepEqual(parsePercent("12.5 %"), { value: 0.125, error: null });
  assert.deepEqual(parsePercent(""), { value: null, error: null });
  assert.match(parsePercent("120").error, /0 to 100/);
  // c1207 FSE-J09: 120% is kept as typed (1.2) for the diagram's check to refuse, not dropped for the
  // last good value (blank = every failure found), which let the diagram calculate as "Valid".
  assert.equal(parsePercent("120").invalid, 1.2);
  assert.equal(parsePercent("-5").invalid, -0.05);
  assert.equal(parsePercent("abc").invalid, undefined);
  assert.deepEqual(setScheduleField(setTask({}, "test"), "coverage", parsePercent("120").invalid).inspection.coverage, 1.2);
  assert.equal(percentText(0.05), "5");
  assert.equal(percentText(null), "");
  assert.match(rowProblems(setInterval(setTask({}, "condition"), 100)).join(), /as a %/);
});

test("switching task keeps what was typed and drops what doesn't apply", () => {
  let d = setTask({ maintenance_group: "North" }, "age");
  d = setInterval(d, 500);
  d = setScheduleField(d, "duration", 8);
  d = setScheduleField(d, "cost", { min: 300, max: 700 });
  d = setScheduleField(d, "opportunity", 400);
  assert.equal(taskOf(d), "age");
  const cbm = setTask(d, "condition");
  assert.deepEqual(cbm.preventive, { policy: "condition", interval: 500, duration: 8, cost: { min: 300, max: 700 } });
  const test_ = setTask(d, "test");
  assert.deepEqual(test_.inspection, { interval: 500, duration: 8, cost: { min: 300, max: 700 } });
  assert.equal(test_.preventive, undefined);
  assert.equal(test_.maintenance_group, undefined, "a proof-tested block can't be in a group");
  const none = setTask(d, "none");
  assert.equal(none.preventive, undefined);
  assert.equal(none.maintenance_group, "North");
});

test("costs: a number or a range", () => {
  assert.deepEqual(parseCost("1,500"), { value: 1500, error: null });
  assert.deepEqual(parseCost("300-700"), { value: { min: 300, max: 700 }, error: null });
  assert.deepEqual(parseCost("300 – 700"), { value: { min: 300, max: 700 }, error: null });
  assert.deepEqual(parseCost("500-500"), { value: 500, error: null });
  assert.ok(parseCost("700-300").error);
  assert.ok(parseCost("-5").error);
  assert.equal(costText({ min: 300, max: 700 }), "300–700");
  assert.equal(costText(250), "250");
  assert.equal(costText(null), "");
  assert.ok(parseNumber("0", { positive: true }).error);
  assert.ok(parseNumber("1.2", { max: 1 }).error);
  assert.equal(parseNumber("0.05", { max: 1 }).value, 0.05);
});

test("a row says what's missing", () => {
  assert.match(rowProblems(setTask({}, "age"))[0], /how often it's replaced/);
  assert.match(rowProblems(setInterval(setTask({}, "condition"), 100)).join(), /threshold/);
  let t = setInterval(setTask({}, "test"), 100);
  t = setScheduleField(t, "coverage", 0.9);
  assert.match(rowProblems(t).join(), /full-test interval/);
  t = setScheduleField(t, "full_test", 250);
  assert.match(rowProblems(t).join(), /whole multiple/);
  t = setScheduleField(t, "full_test", 300);
  assert.deepEqual(rowProblems(t), []);
  const early = setScheduleField(setInterval(setTask({}, "age"), 100), "opportunity", 50);
  assert.match(rowProblems(early).join(), /needs a maintenance group/);
  assert.deepEqual(rowProblems(setGroup(early, "North")), []);
  assert.deepEqual(rowProblems({ duty: 1.5 }).length, 1);
});

test("the summary reads as a sentence", () => {
  let d = setInterval(setTask({}, "age"), 4380);
  d = setScheduleField(d, "duration", 8);
  assert.equal(taskSummary(d, "Hours"), "Replace at age every 4,380 h, takes 8 h, as new");
  d = setInterval(setDuty(d, 0.5), 2190, "operating");
  assert.equal(taskSummary(d, "Hours"), "Replace at age every 2,190 running h (4,380 h on the calendar at Runs 50%), takes 8 h, as new");
  assert.equal(taskSummary(setInterval(setTask({}, "test"), 8760), "Hours"), "Proof test every 8,760 h, no downtime");
  assert.equal(taskSummary({}, "Hours"), "Run to failure");
});

test("the plan's counts", () => {
  const rows = planRows([
    block("a", { preventive: { policy: "age", interval: 100 }, duty: 0.5 }),
    block("b", { preventive: { policy: "age" } }),
    block("c"),
  ]);
  assert.deepEqual(planCounts(rows), { blocks: 3, planned: 2, withDuty: 1, problems: 1 });
});

test("one proof-test interval for every block of a safety function", () => {
  const nodes = [{ id: "in", type: "input", data: {} },
    { id: "a", type: "component", data: { label: "Scanner", inspection: { interval: 4380, coverage: 0.9 } } },
    { id: "b", type: "component", data: { label: "Valve" } }, { id: "c", type: "component", data: { label: "Pump", preventive: { policy: "age", interval: 100 } } }];
  assert.equal(sharedTest(nodes), null);
  const set = testEvery(nodes, 8760, ["c"]);
  assert.deepEqual(set[1].data.inspection, { interval: 8760, coverage: 0.9 }); // its cover is kept
  assert.deepEqual(set[2].data.inspection, { interval: 8760 });
  assert.equal(set[3], nodes[3]); // read from the tree: left
  assert.equal(set[0], nodes[0]);
  assert.equal(sharedTest(set, ["c"]), 8760);
  assert.equal(sharedTest(set), null);
});
