import test from "node:test";
import assert from "node:assert/strict";
import { formFromTask } from "./howOften.js";
import { initialForm } from "./packagePage.js";
import {
  PACKAGE_STATES, approvedBy,
  beforeAfterRows, changeWords, changedYearRows, compareRows, conflictRows, draftMeta, draftStatus, hasHiddenWording, jobLines, listedDrafts,
  packageEditOps, planChangeNotes, planChoices, planDraftPath, planGaps, planMeta, planMoney, planPath, shownPlans, shownTasks, taskAddOps, taskEditOps,
  taskPackageOps, taskRetireOps, valueText, wordsNotKept, yearTiles,
} from "./maintenancePlans.js";

const year = (over = {}) => ({ tasks: 30, visits: 12, jobs: 16, labour_hours: 42.5, cost: 12345.4, materials_cost: 900, visit_cost: 0,
  no_cost: 0, no_hours: 0, ...over });

test("a plan's address, with the draft its changes go into", () => {
  assert.equal(planPath("p 1"), "/maintenance/plans/p%201");
  assert.equal(planPath("p1", "d2"), "/maintenance/plans/p1?draft=d2");
  assert.equal(planDraftPath("d2"), "/maintenance/plans/drafts/d2");
});

test("the year's tiles: whole money, and what a total leaves out", () => {
  const tiles = yearTiles(year({ no_hours: 3 }));
  assert.deepEqual(tiles.map((t) => [t.label, t.value]),
    [["Package visits", "12"], ["Work orders", "16"], ["Labour", "42.5 h"], ["Cost", "$12,345"]]);
  assert.equal(tiles[2].hint, "Leaves out 3 tasks with no hours entered");
  assert.equal(tiles[3].hint, "$900 of it parts");
});

test("nothing entered isn't shown as nothing", () => {
  const tiles = yearTiles(year({ labour_hours: 0, no_hours: 4, cost: 0, no_cost: 4, materials_cost: 0 }));
  assert.deepEqual(tiles.slice(2).map((t) => t.value), ["Not entered", "Not entered"]);
  // A plan that takes no time, all of it entered, is 0.
  assert.equal(yearTiles(year({ labour_hours: 0 }))[2].value, "0 h");
  assert.deepEqual(yearTiles(null), []);
  assert.equal(planMoney(12.5), "$12.50");
});

test("with work management off, no work orders are counted", () => {
  assert.deepEqual(yearTiles(year(), { workOrders: false }).map((t) => t.label), ["Package visits", "Labour", "Cost"]);
  assert.ok(!beforeAfterRows({ before: year(), after: year() }, { workOrders: false }).some((r) => r.label === "Work orders"));
});

test("before and after, with the difference", () => {
  const rows = beforeAfterRows({ before: year(), after: year({ visits: 6, tasks: 30, cost: 12600.4, labour_hours: 0, no_hours: 2 }) });
  const by = Object.fromEntries(rows.map((r) => [r.label, r]));
  assert.deepEqual([by["Package visits"].before, by["Package visits"].after, by["Package visits"].change], ["12", "6", "−6"]);
  assert.equal(by["Times a task is done"].change, "No change");
  assert.equal(by.Cost.change, "+$255");
  // A side with nothing entered has no difference to give.
  assert.deepEqual([by.Labour.after, by.Labour.change], ["Not entered", "—"]);
  assert.deepEqual([by.Labour.notes.after, by.Cost.notes.before, by["Package visits"].notes], ["", "", { before: "", after: "", change: "" }]);
});

test("a task with no cost entered isn't shown as a saving", () => {
  const rows = (change, after) => Object.fromEntries(beforeAfterRows({ before: year({ no_cost: 1 }), after: year(after), change }).map((r) => [r.label, r]));
  // Fewer visits, and a new task nobody has costed: the totals say what they leave out, and the difference isn't known.
  const mixed = rows({ no_cost: 1, no_hours: 1 }, { cost: 12241, no_cost: 2, labour_hours: 41, no_hours: 1 });
  assert.deepEqual([mixed.Cost.after, mixed.Cost.notes.after, mixed.Cost.change, mixed.Cost.notes.change],
    ["$12,241", "2 tasks with no cost", "Not known", "1 changed task with no cost"]);
  assert.deepEqual([mixed.Cost.notes.before, mixed.Labour.change, mixed.Labour.notes.change], ["1 task with no cost", "Not known", "1 changed task with no hours"]);
  assert.equal(mixed["Times a task is done"].change, "No change");
  // One with no cost that stays as it is takes nothing from the difference.
  assert.deepEqual([rows({ no_cost: 0, no_hours: 0 }, { cost: 12241, no_cost: 1 }).Cost.change], ["−$104"]);
});

test("a version says who approved it", () => {
  const v = (approval, draft = { id: "d", number: 3 }) => approvedBy({ draft, approval });
  assert.deepEqual(v({ id: "r", status: "approved", said: [{ by: "Bea", for: null, on: "2027-01-03", text: "Watch the drive end" }, { by: "Fay", for: "Eli", on: "2027-01-05", text: "" }] }),
    { people: [{ who: "Bea", on: "3 Jan 2027", said: "Watch the drive end" }, { who: "Fay for Eli", on: "5 Jan 2027", said: "" }], note: "" });
  assert.deepEqual([v(null).note, v(null, null).note], ["Not needed", "—"]);
  assert.deepEqual([v({ status: "waiting", said: [] }).note, v({ status: "rejected", said: [] }).note], ["Made, waiting for approval", "Made, not approved"]);
});

test("the tasks whose year changes: new, taken out, or moved", () => {
  const [a, b] = changedYearRows([
    { id: "1", name: "Grease", position: { name: "Pump" }, before: { next: "2027-01-10", count: 12, hours: 6, cost: null },
      after: { next: "2027-01-10", count: 6, hours: 3, cost: null } },
    { id: "2", name: "Inspect", position: { name: "Pump" }, before: null, after: { next: "2027-02-01", count: 4, hours: null, cost: 200 } },
  ]);
  assert.deepEqual(a.times, { was: "12", now: "6", same: false });
  assert.ok(a.next.same && a.cost.same && a.cost.now === "—");
  assert.equal(b.state, "New");
  // One that stops falling on dates is still in the plan; it may be owed on a work order already raised.
  const [c] = changedYearRows([{ id: "3", name: "Trip test", before: { next: "2027-01-10", count: 12, hours: 6, cost: 90 }, after: { next: "2027-01-10", count: null, hours: null, cost: null } }]);
  assert.deepEqual([c.state, c.next.same, c.times.now, c.cost.now], ["", true, "—", "—"]);
  assert.deepEqual([b.times.was, b.next.now, b.cost.now], ["—", "1 Feb 2027", "$200"]);
  // The next visit's job is raised, so its date stays: the row says what moves. Nothing to add where a figure shows it.
  const same = { next: "2027-01-10", count: 1, hours: 8, cost: 185 };
  const later = (before, after) => changedYearRows([{ id: "4", name: "Seal", before, after, dates_move: true }])[0].later;
  assert.deepEqual([later(same, { ...same }), later(same, { ...same, next: "2027-02-10" }), a.later, b.later], ["later dates move", "", "", ""]);
  assert.equal(changedYearRows([{ id: "k", name: "Monthly", before: { next: "2027-01-10", count: 12 }, after: null }], PACKAGE_STATES)[0].state, "Out of this plan");
});

test("the plans and drafts a list shows, and what can be opened", () => {
  const plans = [{ id: "a", name: "Pump A", owner: "Priya", subject: { name: "Feed pump A" } }, { id: "b", name: "North plant", subject: { name: "North" } }];
  const drafts = [{ id: "1", number: 1, title: "Longer greasing", status: "open", plan_id: "a" }, { id: "2", number: 2, title: "Old", status: "issued", plan_id: "a" }];
  assert.deepEqual(shownPlans(plans, drafts).map((p) => [p.id, p.drafts]), [["a", 1], ["b", 0]]);
  assert.deepEqual(shownPlans(plans, drafts, "priya feed").map((p) => p.id), ["a"]);
  assert.deepEqual([listedDrafts(drafts), listedDrafts(drafts, "issued"), listedDrafts(drafts, "all", "greas")].map((r) => r.map((d) => d.id)), [["1"], ["2"], ["1"]]);
  assert.deepEqual(planChoices([{ id: "p", name: "Pump B" }, { id: "q", name: "Pump A" }], [{ id: "l", name: "Bay", display: "North › Bay" }]).map((o) => o.heading || o.label),
    ["Assets", "Pump A", "Pump B", "Places", "North › Bay"]);
});

const task = (over = {}) => ({ id: "t", name: "Grease bearings", subject: { id: "p", name: "Pump A" }, modes: [], package: null, reference: "", ...over });

test("which tasks a filter shows", () => {
  const tasks = [task({ overdue: true, modes: [{ id: "m", text: "Bearing seized" }] }), task({ id: "u", name: "Inspect coupling", package: { name: "Monthly" } }),
    task({ id: "v", name: "After a trip", on_event: true })];
  assert.deepEqual(shownTasks(tasks, "overdue").map((t) => t.id), ["t"]);
  assert.deepEqual(shownTasks(tasks, "no-mode").map((t) => t.id), ["u", "v"]);
  assert.deepEqual(shownTasks(tasks, "no-package").map((t) => t.id), ["t"], "one raised by an event has no visits to go on");
  assert.deepEqual(shownTasks(tasks, "", "bearing seized").map((t) => t.id), ["t"]);
});

test("the gaps, with what was decided for a failure mode with no task", () => {
  const gaps = planGaps({ tasks: [task()], modes_without_task: [{ id: "m", text: "Shaft breaks", outcome: "rtf" }, { id: "n", text: "Seal leaks", outcome: null }] });
  assert.deepEqual(gaps.modes.map((m) => m.decided), ["Run to failure", ""]);
  assert.equal(gaps.noMode.length, 1);
});

test("the line under the title", () => {
  const covers = { positions: 3, places: 0 };
  assert.equal(planMeta({ subject: { name: "Pump A" }, plan: null, covers }), "Covers 3 positions");
  assert.equal(planMeta({ subject: { name: "Pump A" }, covers, plan: { name: "Pump A", owner: "Priya Nair", review_every: 12, review_unit: "months", next_review: "2027-12-01" } }),
    "Owner Priya Nair · reviewed every 12 months · next review 1 Dec 2027 · covers 3 positions");
});

test("a draft's status and line", () => {
  assert.deepEqual(draftStatus({ status: "sent" }), { text: "Waiting for approval", tone: "accent" });
  assert.equal(draftMeta({ number: 4, plan: { name: "Pump A" }, by_name: "Priya Nair", on: "2026-12-10", issued_on: "2026-12-12", issued_by_name: "Sam Lee" }),
    "Draft 4 · for Pump A · started by Priya Nair 10 Dec 2026 · issued by Sam Lee 12 Dec 2026");
});

test("a draft's changes in words", () => {
  const names = { t: "Grease bearings", k: "Monthly service", p: "Pump A" };
  const said = (op, changes) => { const w = changeWords(op, names, changes); return [w.what, w.subject, w.detail]; };
  // One made on a screen and held for approval, as that screen sent it.
  const form = { do: "app.update_task", args: { task_id: "t", _ids: "k", body: { name: names.t, interval: 6, unit: "weeks" } } };
  assert.deepEqual(said(form), ["Change a task", names.t, "every 6 weeks"]);
  assert.equal(changeWords(form, names, [], "every 6 weeks, was every month").detail, "every 6 weeks, was every month");
  // What came from another screen, or as an action, is said the same way.
  for (const task of [{ do: "app.settle_task", args: { task_id: "t", body: { take_off: ["w"] } } }, { do: "tasks.settle", args: { task_id: "t" } }]) {
    assert.deepEqual(said(task), ["Change what goes with a task", names.t, ""]);
  }
  assert.deepEqual(said({ do: "app.import_sheet", args: { file: { file: "plan.csv", zlib: "eJ" }, kind: "plan" } }), ["Import a sheet", "plan.csv", ""]);
  assert.deepEqual(said({ do: "app.make_plan_change", args: { report_id: "r", action_id: "a", body: {} } }), ["Make a failure report's change", "", ""]);
  assert.deepEqual(said({ do: "app.link_task_failure_mode", args: { task_id: "t", mode_id: "x" } }), ["Link task failure mode", names.t, ""]);
  assert.deepEqual(said({ do: "tasks.update", args: { task_id: "t", interval: 6, unit: "weeks", trade: "Fitter" } }),
    ["Change a task", "Grease bearings", "every 6 weeks; who may do it: Fitter"]);
  assert.deepEqual(said({ do: "tasks.update", args: { task_id: "t", interval: 2000, unit: "hours", also_interval: 1, also_unit: "years", rule: {} } })[2],
    "every 2,000 operating hours or every year, whichever comes first");
  assert.deepEqual(said({ do: "tasks.retire", args: { task_id: "t", reason: "Not needed" } }), ["Take a task off the plan", "Grease bearings", "Not needed"]);
  assert.deepEqual(said({ do: "tasks.create", args: { position_id: "p", name: "Inspect coupling", interval: 1, unit: "months" } }),
    ["Add a task", "Inspect coupling", "on Pump A, every month"]);
  const made = [{ do: "tasks.create", ref: "task1", args: { name: "Inspect coupling" } }];
  assert.deepEqual(said({ do: "packages.add_task", args: { package_id: "k", task_id: "@task1" } }, made),
    ["Put in a package", "Inspect coupling", "into Monthly service"]);
  assert.deepEqual(said({ do: "packages.pause", args: { package_id: "k" } }), ["Packages: pause", "Monthly service", ""]);
  assert.equal(said({ do: "tasks.update", args: { task_id: "t", counts_from: "plan" } })[2], "the next one counts from the plan's dates");
  assert.equal(said({ do: "packages.update", args: { package_id: "k", timing: "from_last_visit", every: 2, unit: "weeks" } })[2],
    "every 2 weeks; the next one counts from the day it was done");
});

test("what somebody else changed: what it was, is, and would be", () => {
  const rows = conflictRows([
    { id: "t", name: "Grease", fields: [{ field: "interval", then: 3, now: 4, draft: 6 }, { field: "instructions", then: null, now: "Use EP2" }] },
    { id: "u", name: "Old", gone: true, fields: [] },
    { id: "k", name: "Inspect", fields: [{ field: "links", then: false, now: true, to: { name: "Monthly" } }] },
  ]);
  assert.deepEqual(rows[0], { id: "t", name: "Grease", field: "How often", then: "3", now: "4", draft: "6" });
  assert.equal(rows[1].draft, "");
  assert.equal(rows[2].now, "Deleted");
  assert.deepEqual([rows[3].field, rows[3].then, rows[3].now], ["Linked to Monthly", "No", "Yes"]);
  assert.equal(valueText(["a", "b"]), "a, b");
  // How often it's done is one row in words, with the unit; anything else beside it keeps its own.
  assert.deepEqual(conflictRows([{ id: "t", name: "Check", fields: [{ field: "interval", then: 2, now: 3, draft: 1 }, { field: "trade", then: "Fitter", now: "Operator", draft: "Fitter" }],
    often: { fields: ["interval"], then: "every 2 weeks", now: "every 3 weeks", draft: "every month" } }]).map((r) => [r.field, r.then, r.now, r.draft]),
  [["How often", "every 2 weeks", "every 3 weeks", "every month"], ["Who may do it", "Fitter", "Operator", "Fitter"]]);
});

test("what a change does to an open work order", () => {
  assert.deepEqual(jobLines({ added: [{ name: "Check belt" }], removed: [{ name: "Grease", reason: "Taken out of Monthly" }], changed: [{ name: "Inspect", what: ["steps"] }] }),
    ["Adds Check belt", "Takes off Grease (taken out of Monthly)", "Inspect: new steps"]);
  assert.deepEqual(jobLines({ cancel: true, added: [], removed: [{ name: "Grease", reason: "No longer in the plan" }], changed: [] }),
    ["Cancelled, as nothing is left on it: Grease"]);
  assert.deepEqual(jobLines({ added: [], removed: [{ name: "Grease", reason: "No longer in the plan: Sealed for life" }], changed: [] }), ["Takes off Grease (Sealed for life)"]);
});

test("the note on the work order itself, newest first", () => {
  const [last, first] = planChangeNotes({ plan_changes: [
    { on: "2026-12-01", by_name: "Priya Nair", draft: { id: "d", number: 1, title: "A" }, added: ["Check belt"], removed: [], changed: [] },
    { on: "2026-12-05", left: true, added: [], removed: [{ name: "Grease", reason: "No longer in the plan: Sealed for life" }], changed: [] }] });
  assert.equal(first.when, "1 Dec 2026 by Priya Nair");
  assert.deepEqual(first.lines, ["Added: Check belt"]);
  assert.equal(last.tone, "warning");
  assert.deepEqual(last.lines, ["No longer in the plan: Grease (Sealed for life)"]);
  assert.deepEqual(planChangeNotes({}), []);
});

test("changing a task sends only what changed, and clears what was cleared", () => {
  const how = formFromTask({ interval: 3, unit: "months" });
  const was = { name: "Grease", trade: "Fitter", instructions: "", how, counts: "done" };
  assert.deepEqual(taskEditOps("t", was, { ...was }), []);
  assert.deepEqual(taskEditOps("t", was, { ...was, counts: "plan" }), [{ do: "tasks.update", args: { task_id: "t", counts_from: "plan" } }]);
  assert.deepEqual(taskEditOps("t", was, { ...was, trade: "" }), [{ do: "tasks.update", args: { task_id: "t", trade: "" } }]);
  const [op] = taskEditOps("t", was, { ...was, how: { ...how, every: "6" } });
  assert.deepEqual(op.args, { task_id: "t", interval: 6, unit: "months", also_interval: 0, rule: {} });
  // A first due date goes when it's set or taken off, not when there was none.
  const dated = { ...was, how: { ...how, firstDue: "2027-01-04" } };
  assert.equal(taskEditOps("t", was, dated)[0].args.start, "2027-01-04");
  assert.equal(taskEditOps("t", dated, was)[0].args.start, "");
});

test("a new task, on a position or a place, in a package under a name of its own", () => {
  const f = { name: " Inspect coupling ", how: formFromTask({ interval: 1, unit: "months" }), source: "oem", reference: "7.2", mode: "m", trade: "", package: "k" };
  const [make, put] = taskAddOps({ id: "p", kind: "position" }, f, [{ do: "tasks.create", ref: "task1", args: {} }]);
  assert.deepEqual(make, { do: "tasks.create", ref: "task2", args: { position_id: "p", name: "Inspect coupling", interval: 1, unit: "months", source: "oem", reference: "7.2", failure_mode_id: "m" } });
  assert.deepEqual(put.args, { package_id: "k", task_id: "@task2" });
  assert.equal(taskAddOps({ id: "p", kind: "position" }, { ...f, package: "", counts: "plan" })[0].args.counts_from, "plan");
  assert.deepEqual(taskAddOps({ id: "l", kind: "location" }, { ...f, package: "", mode: "" }).map((o) => [o.do, o.args.location_id, o.ref]), [["tasks.create", "l", undefined]]);
});

test("taking off, moving between packages, and editing a package", () => {
  assert.deepEqual(taskRetireOps("t", " "), [{ do: "tasks.retire", args: { task_id: "t" } }]);
  assert.deepEqual(taskPackageOps("t", "a", "b").map((o) => [o.do, o.args.package_id]), [["packages.remove_task", "a"], ["packages.add_task", "b"]]);
  assert.deepEqual(taskPackageOps("t", "a", ""), [{ do: "packages.remove_task", args: { package_id: "a", task_id: "t" } }]);
  assert.deepEqual(taskPackageOps("t", null, ""), []);
  const pkg = { id: "k", name: "Monthly", timing: "from_last_visit", cadence: { every: 1, unit: "months" }, visit_cost: 50 };
  const form = initialForm(pkg);
  assert.deepEqual(packageEditOps(pkg, form), []);
  assert.deepEqual(packageEditOps(pkg, { ...form, visitCost: "", name: "Monthly service" }),
    [{ do: "packages.update", args: { package_id: "k", name: "Monthly service", visit_cost: -1 } }]);
  // What the next one counts from goes with it only when that's what changed.
  const moved = (change) => packageEditOps(pkg, { ...form, ...change })[0].args;
  assert.equal(moved({ timing: "fixed" }).timing, "fixed");
  assert.equal("timing" in moved({ how: { ...form.how, every: "2" } }), false);
});

test("two versions side by side", () => {
  const cmp = { tasks: { added: [{ id: "n", name: "Check belt", on: "Pump", every: "every month" }], removed: [], changed: [
    { id: "t", name: "Grease", on: "Pump", fields: [{ field: "every", was: "every 3 months", now: "every 6 months" }, { field: "cost", was: 120, now: null },
      { field: "counts_from", was: "The day it was done", now: "The plan's dates" }, { field: "source", was: "manual", now: "oem" },
      { field: "instructions", wording: true }] }] } };
  const rows = compareRows(cmp.tasks, { oem: "Maker", manual: "Own practice" });
  assert.deepEqual(rows.map((r) => [r.what, r.was, r.now]), [["Added", "", "every month"], ["How often", "every 3 months", "every 6 months"],
    ["Cost each time", "$120", "None"], ["The next one counts from", "The day it was done", "The plan's dates"], ["Where it comes from", "Own practice", "Maker"], ["Instructions", "", "Changed"]]);
  assert.ok(hasHiddenWording(cmp));
  // Asked for, and one of the versions hasn't got them.
  assert.equal(wordsNotKept({ ...cmp, no_words: [1, 2] }), "The wording wasn't kept with version 1 and version 2, so it can't be shown.");
  assert.equal(wordsNotKept({ ...cmp, no_words: [] }), "");
  assert.equal(wordsNotKept({ tasks: { changed: [] }, no_words: [1] }), "");
  const told = compareRows({ added: [], removed: [], changed: [{ id: "t", name: "G", fields: [{ field: "steps", wording: true, was: ["a"], now: ["a", "b"] }] }] });
  assert.deepEqual([told[0].was, told[0].now], ["a", "a\nb"]);
});
