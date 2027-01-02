import { test } from "node:test";
import assert from "node:assert/strict";
import { shutdownWords,
  editBody, everyText, formProblem, initialForm, outcomeText, packageSentence, taskLabel, visitDay, visitTasksText,
} from "./packagePage.js";

const TODAY = "2026-11-10";
const PKG = {
  id: "p1", name: "Saturday round", status: "active", timing: "fixed", trade: "", notes: "",
  cadence: { every: 1, unit: "weeks", weekday: "saturday", text: "every Saturday" },
  tolerance: { amount: 1, unit: "days", enforced: true }, next_visit: "2026-11-14", open_work_order: null,
  tasks: [
    { task_id: "t1", name: "Check seal", visit_rule: "every", suppresses: [] },
    { task_id: "t2", name: "Grease", visit_rule: "nth", every_nth: 4, suppresses: [{ id: "t1", name: "Check seal" }] },
  ],
};

test("visitDay: a short day and date, the year only when it differs", () => {
  assert.equal(visitDay("2026-11-14", TODAY), "Sat 14 Nov");
  assert.equal(visitDay("2027-01-02", TODAY), "Sat 2 Jan 2027");
  assert.equal(visitDay(null), "");
});

test("packageSentence: the answer first", () => {
  assert.equal(packageSentence(PKG, TODAY), "Every Saturday, next visit Sat 14 Nov.");
  const moved = { ...PKG, open_work_order: { number: 7, visit_on: "2026-11-07", moved_to: "2026-11-09", late: false } };
  assert.match(packageSentence(moved, "2026-11-09"), /visit of Mon 9 Nov open \(#7\)/);
  const late = { ...PKG, open_work_order: { number: 7, visit_on: "2026-11-07", late: true, days_late: 2, visits_missed: 1 } };
  assert.equal(packageSentence(late, TODAY), "Every Saturday, visit of Sat 7 Nov open (#7); 1 visit late, by 2 days.");
  const paused = { ...PKG, status: "paused", pause: { text: "paused until 1 Dec 2026" } };
  assert.equal(packageSentence(paused, TODAY), "Every Saturday; paused until 1 Dec 2026.");
  assert.equal(packageSentence({ ...PKG, status: "retired", retired_reason: "Sold" }, TODAY), "Retired: Sold. It visited every Saturday.");
  const layer = { ...PKG, parent: { id: "p0", name: "Weekly" }, cadence: { text: "every 4 weeks" } };
  assert.match(packageSentence(layer, TODAY), /^Every 4 weeks, on Weekly's visits, next visit Sat 14 Nov\.$/);
});

test("packageSentence: a visit that has passed with no work order is still to do", () => {
  const owed = { visit_on: "2026-09-12", late: true, days_late: 58, visits_missed: 9, on_time_until: "2026-09-13", by_meter: null };
  assert.equal(packageSentence({ ...PKG, next_visit: "2026-09-12", owed_visit: owed }, TODAY),
    "Every Saturday, visit of Sat 12 Sep still to do; 9 visits late, by 58 days.");
  assert.equal(packageSentence({ ...PKG, next_visit: "2026-11-09", owed_visit: { ...owed, visit_on: "2026-11-09", late: false, days_late: 0, on_time_until: "2026-11-12" } }, TODAY),
    "Every Saturday, visit of Mon 9 Nov still to do, on time until Thu 12 Nov.");
});

test("packageSentence: late by its hour meter, in hours", () => {
  const wo = { number: 7, visit_on: "2026-11-07", late: true, days_late: 1, visits_missed: 1, by_meter: { over: 10 } };
  assert.equal(packageSentence({ ...PKG, cadence: { text: "every 500 hours" }, open_work_order: wo }, TODAY),
    "Every 500 hours, visit of Sat 7 Nov open (#7); 1 visit late, by 10 h.");
});

test("everyText: both of a task's limits, with the thousands comma", () => {
  assert.equal(everyText({ interval: 500, unit: "hours", also_interval: 6, also_unit: "months" }), "every 500 hours or 6 months");
  assert.equal(everyText({ interval: 1000, unit: "hours", also_interval: null }), "every 1,000 hours");
  assert.equal(everyText({ interval: 1, unit: "months" }), "every month");
  assert.equal(everyText({ interval: 1, unit: "months", rule_text: "the first Saturday of every month" }), "the first Saturday of every month");
});

test("the form starts from the package and sends only what changed", () => {
  const form = initialForm(PKG);
  assert.equal(form.how.pattern, "weekday");
  assert.deepEqual(form.rules, { t1: { rule: "every", nth: "" }, t2: { rule: "nth", nth: "4" } });
  assert.deepEqual(editBody(PKG, form), {});
  assert.deepEqual(editBody(PKG, { ...form, name: " New name ", trade: "Fitter", notes: "Bring rags" }),
    { name: "New name", trade: "Fitter", notes: "Bring rags" });
  assert.deepEqual(editBody(PKG, { ...form, tolerance: "0" }), { tolerance: 0, tolerance_unit: "days" });
});

test("timing goes as a whole, its pattern replaced or cleared", () => {
  const form = initialForm(PKG);
  assert.equal(form.how.type, "rule");
  const how = (patch) => ({ ...form, how: { ...form.how, ...patch } });
  assert.deepEqual(editBody(PKG, how({ weekday: "Monday" })),
    { timing: "fixed", every: 1, unit: "weeks", weekday: "monday" });
  assert.deepEqual(editBody(PKG, how({ step: "months:1", pattern: "nth", nth: "-1" })),
    { timing: "fixed", every: 1, unit: "months", weekday: "saturday", nth: -1 });
  assert.deepEqual(editBody(PKG, how({ step: "months:1", pattern: "day", day: "15" })),
    { timing: "fixed", every: 1, unit: "months", day: 15 });
  assert.deepEqual(editBody(PKG, how({ step: "years:1", pattern: "nth", nth: "1", weekday: "Tuesday", month: "11" })),
    { timing: "fixed", every: 1, unit: "years", weekday: "tuesday", nth: 1, month: 11 });
  // The last day of each quarter, from March: its anchor says which months.
  const quarter = editBody(PKG, how({ step: "months:3", pattern: "lastday", startMonth: "3" }));
  assert.deepEqual({ ...quarter, anchor: quarter.anchor.slice(4) }, { timing: "fixed", every: 3, unit: "months", day: 31, anchor: "-03-01" });
  assert.deepEqual(editBody(PKG, { ...how({ step: "weeks:2" }), timing: "from_last_visit" }),
    { timing: "from_last_visit", every: 2, unit: "weeks", clear_pattern: true });
  assert.deepEqual(editBody(PKG, how({ type: "interval", every: "3", unit: "weeks" })),
    { timing: "fixed", every: 3, unit: "weeks", clear_pattern: true });
});

test("visit rules: each changed task, its covers kept", () => {
  const form = initialForm(PKG);
  const body = editBody(PKG, { ...form, rules: { t1: { rule: "nth", nth: "2" }, t2: { rule: "every", nth: "" } } });
  assert.deepEqual(body.tasks, [
    { task_id: "t1", visit_rule: "nth", every_nth: 2, suppresses: [] },
    { task_id: "t2", visit_rule: "every", suppresses: ["t1"] },
  ]);
  assert.equal(editBody(PKG, { ...form, rules: { ...form.rules, t2: { rule: "nth", nth: "4" } } }).tasks, undefined);
});

test("a layer keeps fixed dates and has no tolerance of its own", () => {
  const layer = { ...PKG, parent: { id: "p0", name: "Weekly" } };
  const form = initialForm(layer);
  assert.deepEqual(editBody(layer, { ...form, how: { ...form.how, step: "weeks:4" }, tolerance: "3" }),
    { timing: "fixed", every: 4, unit: "weeks", weekday: "saturday" });
});

test("formProblem says what to fix", () => {
  const form = initialForm(PKG);
  assert.equal(formProblem(form, PKG), null);
  assert.match(formProblem({ ...form, name: " " }, PKG), /name/);
  assert.match(formProblem({ ...form, how: { ...form.how, type: "interval", every: "1.5" } }, PKG), /whole number/);
  assert.match(formProblem({ ...form, tolerance: "-1" }, PKG), /On time within/);
  assert.match(formProblem({ ...form, rules: { ...form.rules, t2: { rule: "nth", nth: "1" } } }, PKG), /^Grease:/);
});

test("outcomeText", () => {
  assert.equal(outcomeText({ status: "open" }), "Open");
  assert.equal(outcomeText({ status: "in_progress", overdue: true }), "Open, late");
  assert.equal(outcomeText({ status: "closed", done: [{ kind: "inspect", finding: "ok" }] }), "Checked, nothing done");
  assert.equal(outcomeText({ status: "cancelled" }), "Cancelled");
});

test("the weekday the server capitalises starts the form unchanged", () => {
  const pkg = { ...PKG, cadence: { ...PKG.cadence, weekday: "Saturday" } };
  assert.equal(initialForm(pkg).how.weekday, "Saturday");
  assert.deepEqual(editBody(pkg, initialForm(pkg)), {});
});

test("taskLabel and visitTasksText tell like tasks apart, and count them", () => {
  const tasks = [
    { task_id: "a", name: "Check seal", subject: { name: "Pump 1" } },
    { task_id: "b", name: "Check seal", subject: { name: "Pump 2" } },
    { task_id: "c", name: "Grease", subject: { name: "Pump 1" } },
  ];
  assert.equal(taskLabel(tasks[0], tasks), "Check seal · Pump 1");
  assert.equal(taskLabel(tasks[2], tasks), "Grease");
  assert.equal(visitTasksText(["a", "b", "c"], tasks), "Check seal ×2, Grease");
  assert.equal(visitTasksText(["x"], tasks), "");
});

test("a package becomes a shutdown, and back", () => {
  const form = initialForm(PKG);
  assert.equal(form.shutdown, false);
  const on = { ...form, shutdown: true, shutHours: "72", shutCost: "15000" };
  assert.equal(formProblem(on, PKG), null);
  assert.deepEqual(editBody(PKG, on).shutdown, { duration_hours: 72, cost: 15000, idle_ageing: true });
  assert.match(formProblem({ ...on, shutHours: "" }, PKG), /how long/);
  const shut = { ...PKG, shutdown: { duration_hours: 72, idle_ageing: true, scope: [{ id: "p2", name: "Crusher" }] } };
  const f2 = initialForm(shut);
  assert.deepEqual(editBody(shut, f2), {});
  assert.deepEqual(editBody(shut, { ...f2, shutHours: "48" }).shutdown, { duration_hours: 48, idle_ageing: true, scope: ["p2"] });
  assert.deepEqual(editBody(shut, { ...f2, shutdown: false }), { shutdown: null });
});

test("a package by operating hours stays on hours in its edit", async () => {
  const { unitsFor, PACKAGE_UNITS } = await import("./packagePage.js");
  const { previewFor, formFromPackage } = await import("./howOften.js");
  assert.deepEqual(unitsFor({ cadence: { unit: "hours" } }), ["hours"]);
  assert.deepEqual(unitsFor({ cadence: { unit: "weeks" } }), PACKAGE_UNITS);
  // By hours: nothing to ask the server for (the meter dates it), said in words.
  assert.equal(previewFor(formFromPackage({ cadence: { every: 50, unit: "hours" } }), { from: "2026-11-22" }).request, null);
});

test("a visit's call-out and setup: sent when changed, cleared when emptied", () => {
  const pkg = { name: "50 h service", timing: "fixed", visit_cost: 165, tasks: [] };
  const form = initialForm(pkg);
  assert.equal(form.visitCost, "165");
  assert.deepEqual(editBody(pkg, { ...form, visitCost: "200" }).visit_cost, 200);
  assert.equal(editBody(pkg, { ...form, visitCost: "" }).visit_cost, null);
  assert.equal(editBody(pkg, form).visit_cost, undefined);
  assert.equal(formProblem({ ...form, visitCost: "-5" }, pkg), "A visit's cost is 0 or more.");
});

test("a shutdown's words say its cost in the workspace's money", () => {
  assert.equal(shutdownWords({ duration_hours: 72, cost: 18000 }), "Off-line 72 h each time · costs $18,000");
  assert.equal(shutdownWords({ duration_hours: 7.5, cost: null, idle_ageing: false }), "Off-line 7.5 h each time · idle items don't age");
});
