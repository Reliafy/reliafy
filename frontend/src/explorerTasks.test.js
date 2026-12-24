import { test } from "node:test";
import assert from "node:assert/strict";
import { graftTasks, isTaskRow, openForTasks, rollupText, taskCell, taskKey } from "./explorerTasks.js";

// A small tree: Station › Pump 1 › Motor, Station › Pump 2 (by positions), and a place.
const row = (key, type, parent, kids, depth, name) => [key, { key, type, parent, kids, depth, ref: { name } }];
const display = {
  rows: new Map([
    row("st", "pos", null, ["p1", "p2"], 0, "Station"),
    row("p1", "pos", "st", ["m1"], 1, "Pump 1"),
    row("m1", "pos", "p1", [], 2, "Motor"),
    row("p2", "pos", "st", [], 1, "Pump 2"),
  ]),
};
const task = (id, on, extra = {}) => ({ id, name: `Task ${id}`, subject: { id: on, name: on }, interval: 1, unit: "months", ...extra });
// What the server says of a task's next due (backend/maintenance/next_due.py).
const known = (on, extra = {}) => ({ next: { on, at_reading: null, unit: null, basis: "1 months after it was last done", why: null, overdue: false, ...extra } });
const late = (on) => known(on, { overdue: true });

test("each position's tasks hang under it, and every level counts the tasks at and below it", () => {
  const out = graftTasks(display, [task("a", "st"), task("b", "m1", late("2026-11-01")), task("c", "m1"), task("x", "elsewhere")]);
  // Tasks first under their position, then the positions inside it.
  assert.deepEqual(out.rows.get("st").kids, [taskKey("a"), "p1", "p2"]);
  assert.deepEqual(out.rows.get("m1").kids, [taskKey("b"), taskKey("c")]);
  const b = out.rows.get(taskKey("b"));
  assert.ok(isTaskRow(b));
  assert.equal(b.parent, "m1");
  assert.equal(b.depth, 3);
  assert.equal(b.ref.position_id, "m1");
  // A task on a position not in the tree (another asset) isn't shown.
  assert.equal(out.rows.has(taskKey("x")), false);
  assert.deepEqual(out.rows.get("st").tall, { tasks: 3, overdue: 1, next: { on: "2026-11-01", overdue: true, name: "Task b" } });
  assert.deepEqual(out.rows.get("p1").tall, { tasks: 2, overdue: 1, next: { on: "2026-11-01", overdue: true, name: "Task b" } });
  assert.deepEqual(out.rows.get("p1").tsum, { tasks: 0, overdue: 0 });
  // The display given is left as it is.
  assert.deepEqual(display.rows.get("st").kids, ["p1", "p2"]);
});

test("a level's roll-up says what's at and below it, its own first when open", () => {
  const out = graftTasks(display, [task("a", "st"), task("b", "m1", late("2026-11-01")), task("c", "m1")]);
  assert.equal(rollupText(out.rows.get("st")), "3 tasks at and below · 1 overdue");
  assert.equal(rollupText(out.rows.get("st"), true), "1 here · 3 tasks at and below · 1 overdue");
  // A level with no tasks of its own still counts the ones below.
  assert.equal(rollupText(out.rows.get("p1"), true), "2 tasks at and below · 1 overdue");
  assert.equal(rollupText(out.rows.get("m1")), "2 tasks here · 1 overdue");
  assert.equal(rollupText(out.rows.get("p2")), "No tasks here or below");
});

test("cells and the way down", () => {
  assert.equal(taskCell({ cost: { amount: 45, source: "typed" } }, "cost").text, "$45");
  assert.equal(taskCell({ cost: { amount: null } }, "cost").blank, "Not set");
  assert.deepEqual(taskCell(late("2026-12-01"), "due").overdue, true);
  assert.equal(taskCell({ package: { id: "k", name: "Weekly" } }, "package").text, "Weekly");
  assert.deepEqual(openForTasks(display, "m1"), ["m1", "p1", "st"]);
});

test("a position shown above a place's positions (a via row) counts the tasks under it", () => {
  const d = { rows: new Map([
    ["h", { key: "h", type: "group", parent: null, kids: ["p"], depth: 0, ref: { name: "House", via: true } }],
    ["p", { key: "p", type: "pos", parent: "h", kids: [], depth: 1, ref: { name: "Pool" } }],
  ]) };
  const out = graftTasks(d, [task("a", "p")]);
  assert.equal(rollupText(out.rows.get("h")), "1 task at and below");
});

// ---- column filters, selection and packaging (Derryn, 22 Nov 2026) ----

import {
  TASK_ADD_TO, TASK_CLEAR, TASK_PACKAGE, TASK_COLUMNS, anyFilter, commonHolder, facetValues, filterTasks, filterWords, keepShown,
  packageMisfit, pickTasks, rankPackages, shownTasks, taskRowActions, visitFor, TASK_FACETS, NO_MODE_FILTER, tasksWithoutMode,
} from "./explorerTasks.js";
import { flatten } from "./outlineTree.js";

const withRoots = { ...display, roots: ["st"] };
const mower = [
  task("oil", "st", { unit: "hours", interval: 100, trade: "Fitter", kind: "fixed_interval" }),
  task("blade", "p1", { unit: "hours", interval: 50, trade: "Fitter", kind: "fixed_interval" }),
  task("belt", "m1", { unit: "hours", interval: 50, trade: "Electrician", package: { id: "k1", name: "50 h service" }, kind: "on_condition" }),
  task("guard", "p2", { unit: "months", interval: 12, cost: { amount: 60 }, source: "statutory", ...late("2026-01-01") }),
];

test("a column filter keeps the matching tasks, the way down to them, and the roll-ups follow it", () => {
  const f = { trade: ["Fitter"] };
  assert.equal(anyFilter(f), true);
  assert.equal(anyFilter({ trade: [] }), false);
  const kept = filterTasks(mower, f);
  assert.deepEqual(kept.map((t) => t.id), ["oil", "blade"]);
  const out = graftTasks(withRoots, kept, { prune: true });
  // Pump 2 (no fitter's task at or below it) and the motor leave the tree; the rows stay readable.
  assert.deepEqual(out.rows.get("st").kids, [taskKey("oil"), "p1"]);
  assert.deepEqual(out.rows.get("p1").kids, [taskKey("blade")]);
  assert.equal(rollupText(out.rows.get("st")), "2 tasks at and below");
  // Left out, not deleted: the row picked keeps its place for when the filter goes.
  assert.ok(out.rows.has("p2"));
  // No filter: nothing pruned.
  assert.deepEqual(graftTasks(withRoots, mower).rows.get("st").kids, [taskKey("oil"), "p1", "p2"]);
  assert.equal(filterWords(f), "Filtered by Trade");
  assert.equal(filterWords({ unit: ["hours"], interval: ["x"], package: [""] }), "Filtered by Interval, Packaged");
});

test("a filter's values come from the tasks on show in the open tree, counted against the other filters", () => {
  const out = graftTasks(withRoots, mower);
  // Only the station open: its own task and nothing under the closed positions.
  const open = new Set(["st"]);
  const shown = shownTasks(out, flatten(out, open).list);
  assert.deepEqual(shown.map((t) => t.id), ["oil"]);
  const all = shownTasks(out, flatten(out, new Set(["st", "p1", "m1", "p2"])).list);
  assert.equal(all.length, 4);
  const trades = facetValues("trade", all, {});
  assert.deepEqual(trades.map((v) => [v.label, v.count]), [["Electrician", 1], ["Fitter", 2], ["No trade", 1]]);
  // Another column's filter counts against these; a value ticked stays listed.
  const pk = facetValues("package", all, { trade: ["Fitter"], package: ["k1"] });
  assert.deepEqual(pk.map((v) => [v.label, v.count]), [["50 h service", 0], ["In no package", 2]]);
  const units = facetValues("unit", all, {});
  assert.deepEqual(units.map((v) => v.label), ["Operating hours", "Months"]);
  assert.deepEqual(facetValues("due", all, {}).map((v) => v.label), ["Overdue", "Not known"]);
  assert.deepEqual(facetValues("from", all, {}).map((v) => v.label), ["RCM", "Added directly: no failure mode"]);
});

test("tasks added directly split by whether they serve a failure mode; the gap counts those that don't, below a row", () => {
  const plan = [
    task("a", "p1", { source: "manual" }),
    task("b", "m1", { source: "oem", modes: [{ id: "fm1", text: "Belt worn" }] }),
    task("c", "m1", { source: "manual" }),
    task("d", "m1", { source: "manual", trigger: { kind: "failure", failure_mode: { text: "Belt snaps" } } }),
    task("e", "st", { modes: [{ id: "fm2", text: "Oil oxidised" }] }),
  ];
  const labels = plan.map((t) => TASK_FACETS.find((f) => f.id === "from").of(t).label);
  assert.deepEqual(labels, ["Added directly: no failure mode", "Added directly: linked to a failure mode",
    "Added directly: no failure mode", "Added directly: linked to a failure mode", "RCM"]);
  assert.deepEqual(filterTasks(plan, NO_MODE_FILTER).map((t) => t.id), ["a", "c"]);
  const out = graftTasks(withRoots, plan);
  assert.equal(tasksWithoutMode(out.rows, "st", plan), 2);
  assert.equal(tasksWithoutMode(out.rows, "m1", plan), 1);
  assert.equal(tasksWithoutMode(out.rows, "p2", plan), 0);
});

test("click picks one task, Shift-click a range of tasks as drawn, Ctrl-click one more; positions aren't picked", () => {
  const out = graftTasks(withRoots, mower);
  const { list, index } = flatten(out, new Set(["st", "p1", "m1", "p2"]));
  const one = pickTasks(new Set(), list, out, taskKey("oil"), {});
  assert.deepEqual([...one.picked], [taskKey("oil")]);
  const range = pickTasks(one.picked, list, out, taskKey("belt"), { shift: true, anchor: one.anchor });
  assert.deepEqual([...range.picked].sort(), [taskKey("belt"), taskKey("blade"), taskKey("oil")].sort());
  const more = pickTasks(range.picked, list, out, taskKey("guard"), { toggle: true });
  assert.equal(more.picked.size, 4);
  const less = pickTasks(more.picked, list, out, taskKey("oil"), { toggle: true });
  assert.equal(less.picked.has(taskKey("oil")), false);
  // A plain click on a position clears the picks.
  assert.equal(pickTasks(less.picked, list, out, "p1", {}).picked.size, 0);
  // A branch closed: its tasks leave the picks; nothing gone, the same set.
  const closed = flatten(out, new Set(["st"])).index;
  assert.deepEqual([...keepShown(less.picked, closed)], []);
  assert.equal(keepShown(less.picked, index), less.picked);
});

test("a task's menu: Open, Optimise…, Package… and Add to package… for the tasks picked (counted), greyed with the reason; Retire… last", () => {
  const r = { ref: { task: mower[0] } };
  const items = taskRowActions(r);
  assert.deepEqual(items.filter((i) => i.id).map((i) => i.label), ["Open", "Optimise…", "Package…", "Add to package…", "Retire…"]);
  assert.ok(!items.some((i) => i.label === "Select"));
  assert.equal(taskRowActions(r, { canSelect: true }).filter((i) => i.id).map((i) => i.label)[2], "Select");
  const two = taskRowActions(r, { tasks: [mower[0], mower[1]] }).map((i) => i.id).filter(Boolean);
  assert.deepEqual(two, ["mtask-open", "mtask-optimise", TASK_PACKAGE, TASK_ADD_TO, TASK_CLEAR, "mtask-retire"]);
  const twoItems = taskRowActions(r, { tasks: [mower[0], mower[1]] });
  assert.equal(twoItems.find((i) => i.id === TASK_PACKAGE).label, "Package 2 tasks…");
  assert.equal(twoItems.find((i) => i.id === TASK_ADD_TO).label, "Add 2 tasks to a package…");
  for (const id of ["mtask-open", "mtask-optimise", "mtask-retire"]) assert.ok(twoItems.find((i) => i.id === id).reason, id);
  const inOne = taskRowActions({ ref: { task: mower[2] } }).find((i) => i.id === TASK_PACKAGE);
  assert.equal(inOne.disabled, true);
  assert.match(inOne.reason, /in a package already/);
  const cant = taskRowActions({ ref: { task: { ...mower[0], why_not: "a round: it stays on its own" } } }).find((i) => i.id === TASK_ADD_TO);
  assert.match(cant.reason, /can't join a package: a round/);
  // A product's design (or view only): Open, Optimise… and Retire… alone.
  assert.deepEqual(taskRowActions(r, { canPackage: false }).map((i) => i.label), ["Open", "Optimise…", "Retire…"]);
});

test("Add to package…: the packages that fit first, the same interval before the rest; one that can't says why", () => {
  const out = graftTasks(withRoots, mower);
  const pk = (id, every, unit, on = "st", extra = {}) => ({ id, name: id, cadence: { every, unit }, subject: { id: on, name: on }, status: "active", ...extra });
  const blade = mower[1];
  assert.equal(packageMisfit(pk("cal", 1, "months"), blade, out), "cal goes by the calendar, and Task blade by operating hours: put it in a package by hours on its position.");
  // A package on a position takes any task on the same asset: on Pump 2, it still fits a task on Pump 1.
  assert.equal(packageMisfit(pk("h", 50, "hours", "p2"), blade, out), null);
  // One on a location takes only the tasks at it.
  assert.match(packageMisfit(pk("h", 50, "hours", "p2", { subject: { id: "p2", name: "p2", kind: "location" } }), blade, out), /isn't there or inside it/);
  // A task on another asset (another top row) can't join.
  const two = { ...out, rows: new Map([...out.rows, ["other", { key: "other", type: "pos", parent: null, kids: [], depth: 0, ref: { name: "Other" } }]]) };
  assert.match(packageMisfit(pk("h", 50, "hours", "other"), blade, two), /another asset/);
  assert.equal(packageMisfit(pk("h", 50, "hours"), blade, out), null);
  // A task done at planned shutdowns joins a shutdown package only.
  const atShut = { ...mower[0], unit: "months", rule_kind: "shutdowns" };
  assert.match(packageMisfit(pk("cal", 1, "years"), atShut, out), /joins a shutdown package only/);
  assert.equal(packageMisfit(pk("shut", 1, "years", "st", { shutdown: { duration_hours: 72 } }), atShut, out), null);
  assert.deepEqual(visitFor(pk("h", 50, "hours"), mower[0]), { visit_rule: "nth", every_nth: 2 });
  assert.deepEqual(visitFor(pk("h", 50, "hours"), blade), { visit_rule: "every" });
  const ranked = rankPackages([pk("cal", 1, "months"), pk("h100", 100, "hours"), pk("h50", 50, "hours"), pk("old", 50, "hours", "st", { status: "retired" })], [blade], out);
  assert.deepEqual(ranked.map((x) => [x.pkg.id, !!x.why]), [["h50", false], ["h100", false], ["cal", true]]);
});

test("a new package goes on the lowest position over all its tasks", () => {
  const out = graftTasks(withRoots, mower);
  assert.equal(commonHolder(out, [mower[1], mower[2]]).key, "p1");
  assert.equal(commonHolder(out, [mower[2]]).key, "m1");
  assert.equal(commonHolder(out, [mower[1], mower[3]]).key, "st");
  assert.equal(TASK_COLUMNS.find((c) => c.id === "package").label, "Packaged");
  // "29 Nov 2026 · overdue" (13 px, bold) and the cell's padding: the word is never cut, however narrow the table.
  assert.ok(TASK_COLUMNS.find((c) => c.id === "due").min >= 154);
  assert.equal(TASK_COLUMNS.find((c) => c.id === "cost").head, "Cost each");
});

// ---- where a package lives (Derryn, 22 Nov 2026) ----

import {
  PKG_REF_TYPE, PKG_TYPE, dueCell, dueOrder, levelDueCell, nextDueSort, packageCell,
  packageHomes, packageKey, packageWhere,
} from "./explorerTasks.js";

// A mower: Mower › Engine › Air cleaner, Mower › Deck.
const mowerTree = {
  roots: ["mw"],
  rows: new Map([
    row("mw", "pos", null, ["en", "dk"], 0, "Mower"),
    row("en", "pos", "mw", ["ac"], 1, "Engine"),
    row("ac", "pos", "en", [], 2, "Air cleaner"),
    row("dk", "pos", "mw", [], 1, "Deck"),
  ]),
};
const svc = { id: "s50", name: "50 h service", status: "active", cadence: { every: 50, unit: "hours", text: "every 50 h" }, subject: { id: "mw" }, task_count: 3, next_visit: "2026-12-10",
  next: { on: "2026-12-10", at_reading: 1250, unit: "hours", basis: "Its next visit", why: null, overdue: false } };
const eng = { id: "e", name: "Engine checks", status: "active", cadence: { every: 1, unit: "months", text: "every month" }, subject: { id: "mw" }, task_count: 2 };
const inPkg = (pkg) => ({ package: { id: pkg.id, name: pkg.name } });

test("a package lives at the lowest point all its tasks meet, worked out from where they are", () => {
  const tasks = [
    task("oil", "en", inPkg(svc)), task("filter", "ac", inPkg(svc)), task("blade", "dk", inPkg(svc)),
    task("plug", "en", inPkg(eng)), task("air", "ac", inPkg(eng)),
  ];
  const homes = packageHomes(mowerTree, tasks, [svc, eng]);
  // Engine and deck tasks meet at the mower; engine-only tasks at the engine (not where it was made).
  assert.equal(homes.get("s50").at, "mw");
  assert.equal(homes.get("e").at, "en");
  // A task taken out moves it down to the new meeting point; one added moves it up.
  assert.equal(packageHomes(mowerTree, tasks.filter((t) => t.id !== "blade"), [svc]).get("s50").at, "en");
  assert.equal(packageHomes(mowerTree, [task("air", "ac", inPkg(eng))], [eng]).get("e").at, "ac");
  assert.equal(packageHomes(mowerTree, [...tasks, task("deck2", "dk", inPkg(eng))], [eng]).get("e").at, "mw");
  // A package with none of its tasks here yet sits where it was made; one elsewhere isn't shown.
  assert.equal(packageHomes(mowerTree, [], [svc]).get("s50").at, "mw");
  assert.equal(packageHomes(mowerTree, [], [{ ...svc, subject: { id: "other-asset" } }]).size, 0);
  // Retired packages aren't shown.
  assert.equal(packageHomes(mowerTree, tasks, [{ ...svc, status: "retired" }]).size, 0);
  // Its tasks beyond this asset are counted, never shown.
  assert.equal(packageHomes(mowerTree, tasks, [{ ...svc, task_count: 5 }]).get("s50").outside, 2);
});

test("a package's row sits at the meeting point, one row with nothing under it; its tasks stay under their own positions only", () => {
  const tasks = [task("oil", "en", inPkg(svc)), task("blade", "dk", inPkg(svc)), task("plug", "en", inPkg(eng))];
  const out = graftTasks(mowerTree, tasks, { packages: [{ ...svc, task_count: 2 }, { ...eng, task_count: 1 }] });
  const p = out.rows.get(packageKey("s50"));
  assert.equal(p.type, PKG_TYPE);
  assert.equal(p.parent, "mw");
  // No double up (Derryn, 23 Nov 2026): the package is a leaf, and no task shows twice.
  assert.deepEqual(p.kids, []);
  assert.ok(![...out.rows.values()].some((r) => r.type === PKG_REF_TYPE));
  assert.deepEqual(p.ref.tasks.map((t) => t.id), ["oil", "blade"]);
  // The level's own tasks first, then its packages, then the positions inside it.
  assert.deepEqual(out.rows.get("en").kids, [taskKey("oil"), taskKey("plug"), packageKey("e"), "ac"]);
  assert.deepEqual(out.rows.get("mw").kids, [packageKey("s50"), "en", "dk"]);
  // Packages don't count as tasks; the roll-up names them.
  assert.equal(out.rows.get("mw").tall.tasks, 3);
  assert.equal(rollupText(out.rows.get("mw")), "3 tasks at and below · 2 packages");
  assert.equal(packageCell(p, "package").text, "2 tasks");
  // A visit costs its tasks, its call-out and its shutdown.
  const costing = (pkg, ...amounts) => packageCell({ ref: { pkg, tasks: amounts.map((amount) => ({ cost: { amount } })) } }, "cost");
  assert.equal(costing({}, 14, 14, 14).text, "$42");
  assert.equal(costing({}, 14).title, "$14 a visit if every task is on it: its tasks' costs each time added up");
  assert.equal(costing({ visit_cost: 240 }, 14, 14, 14).text, "$282");
  assert.equal(costing({ visit_cost: 240 }, 14, null).title, "$254 a visit if every task is on it: its tasks $14, its call-out $240 (1 of its 2 tasks priced)");
  assert.equal(costing({ shutdown: { cost: 18000 } }, null).text, "$18,000");
  assert.equal(costing({ shutdown: { cost: null } }, null).blank, "Not set");
  assert.equal(packageCell(p, "interval").text, "Every 50 h");
  assert.equal(packageCell(p, "due").words, "10 Dec 2026");
  assert.match(packageCell(p, "due").title, /Due at 1,250 h/);
  assert.equal(packageWhere(p, out), "Shown at Mower, where its 2 tasks meet.");
  assert.equal(packageWhere(out.rows.get(packageKey("e")), out), "Shown at Engine, where its task is.");
});

test("a filter never moves a package, and keeps only its tasks that match", () => {
  const tasks = [task("oil", "en", { ...inPkg(svc), trade: "Fitter" }), task("blade", "dk", { ...inPkg(svc), trade: "Operator" })];
  const out = graftTasks(mowerTree, tasks.filter((t) => t.trade === "Fitter"), { packages: [svc], all: tasks, prune: true });
  const p = out.rows.get(packageKey("s50"));
  assert.equal(p.parent, "mw");
  assert.deepEqual(p.kids, []);
  // Its matching task shows under its own position; the one that doesn't match isn't in the tree.
  assert.ok(out.rows.get("en").kids.includes(taskKey("oil")));
  assert.equal(out.rows.get("dk").kids.includes(taskKey("blade")), false);
  // No task of it matching: the package leaves the tree.
  const none = graftTasks(mowerTree, [], { packages: [svc], all: tasks, prune: true });
  assert.equal(none.rows.get("mw").kids.includes(packageKey("s50")), false);
});

// ---- Next due (Derryn, 23 Nov 2026: a column, blank when we don't know; no forecast rows) ----

test("no Forecast rows under tasks or packages", () => {
  const tasks = [task("oil", "en", inPkg(svc)), task("blade", "dk", inPkg(svc))];
  const out = graftTasks(mowerTree, tasks, { packages: [svc] });
  assert.deepEqual(out.rows.get(taskKey("oil")).kids, []);
  assert.deepEqual(out.rows.get(packageKey("s50")).kids, []);
  assert.ok(![...out.rows.values()].some((r) => r.type === "mfc" || r.type === "mfcl"));
});

test("a Next due cell: a date, the reading alone, or blank saying why; never a date from today", () => {
  assert.deepEqual(dueCell(known("2026-12-05").next).words, "5 Dec 2026");
  const hours = { on: null, at_reading: 1250, unit: "hours", basis: null, why: "No duty or measured readings on the position to put a date on it", overdue: false };
  assert.deepEqual([dueCell(hours).words, dueCell(hours).title], ["at 1,250 h", hours.why]);
  const dated = { ...hours, on: "2026-12-24", basis: "Hours from the operating plan", why: null };
  assert.equal(dueCell(dated).words, "24 Dec 2026");
  assert.equal(dueCell(dated).title, "Due at 1,250 h. Hours from the operating plan");
  const none = { on: null, at_reading: null, unit: null, basis: null, why: "No record of when this was last done", overdue: false };
  assert.deepEqual([dueCell(none).blank, dueCell(none).words, dueCell(none).title], [true, "", "No record of when this was last done"]);
  assert.equal(dueCell({ ...none, counted: "2027-01-06" }).title, "No record of when this was last done. Counted from the day it was added: 6 Jan 2027");
  // A task row from before the server said: blank, never its old next_due counted from today.
  assert.equal(taskCell({ next_due: "2027-11-23", overdue: false }, "due").blank, true);
  // A paused package listed without one.
  assert.equal(packageCell({ ref: { pkg: { status: "paused", cadence: {} }, tasks: [] } }, "due").title, "Paused");
});

test("a level shows the soonest next due beneath it, or blank", () => {
  const tasks = [task("oil", "en", known("2027-01-05")), task("plug", "ac", known("2026-12-20")), task("blade", "dk")];
  const out = graftTasks(mowerTree, tasks);
  assert.equal(levelDueCell(out.rows.get("mw")).words, "20 Dec 2026");
  assert.match(levelDueCell(out.rows.get("mw")).title, /Task plug/);
  assert.equal(levelDueCell(out.rows.get("en")).words, "20 Dec 2026");
  assert.equal(levelDueCell(out.rows.get("dk")).blank, true);
  // A package's next visit counts too.
  const withPkg = graftTasks(mowerTree, [task("oil", "en", { ...known("2027-01-05"), ...inPkg(svc) })], { packages: [svc] });
  assert.equal(levelDueCell(withPkg.rows.get("mw")).words, "10 Dec 2026");
});

test("Next due sorts soonest first, then latest, then back; blanks last both ways", () => {
  const tasks = [task("a", "en", known("2027-03-01")), task("b", "en"), task("c", "en", known("2026-12-01")),
    task("d", "en", { next: { on: null, at_reading: 900, unit: "hours", why: "x", overdue: false } })];
  const out = graftTasks(mowerTree, tasks);
  const kids = out.rows.get("en").kids;
  const ids = (keys) => keys.map((k) => out.rows.get(k)?.ref?.task?.id || k);
  let s = nextDueSort(null, "due");
  assert.deepEqual(s, { col: "due", dir: 1 });
  assert.deepEqual(ids(dueOrder(out, s)(kids)), ["c", "a", "d", "b", "ac"]);
  s = nextDueSort(s, "due");
  assert.deepEqual(ids(dueOrder(out, s)(kids)), ["a", "c", "d", "b", "ac"]);
  assert.equal(nextDueSort(s, "due"), null);
  // Positions by their soonest: the deck (nothing known) after the engine.
  assert.deepEqual(dueOrder(out, { col: "due", dir: 1 })(["dk", "en"]), ["en", "dk"]);
});

// ---- Open in › (Derryn, 23 Nov 2026) ----
import { openInItem, openInLink, openInSource } from "./explorerTasks.js";

test("Open in › on a position, a task and a package opens the left-menu tools filled in from it", () => {
  const out = graftTasks(mowerTree, [task("oil", "en", inPkg(svc))], { packages: [svc] });
  const pos = out.rows.get("en");
  const t = out.rows.get(taskKey("oil"));
  const p = out.rows.get(packageKey("s50"));
  assert.deepEqual(openInItem(pos)[0].items.map((x) => x.label), ["Optimise", "Spares forecast", "Hours forecast", "Cost forecast"]);
  assert.equal(openInLink(pos, "open-in-spares", "mw"), "/forecasts/spares?from=position%3Aen&root=mw");
  assert.equal(openInLink(t, "open-in-optimise"), "/strategy/replacement?from=task%3Aoil");
  assert.equal(openInLink(p, "open-in-costs"), "/forecasts/costs?from=package%3As50");
  // It takes the tab it was opened from, for the way back.
  assert.equal(openInLink(pos, "open-in-hours", "mw", { tab: "operations" }), "/forecasts/hours?from=position%3Aen&root=mw&tab=operations");
  // Not on a place, a reference or a product's design.
  assert.deepEqual(openInItem({ type: "loc", key: "l" }), []);
  assert.equal(openInSource(pos, { design: true }), null);
  assert.deepEqual(openInItem(out.rows.get(p.kids[0])), []);
});

import { forecastLinks } from "./explorerTasks.js";

test("a position's visible Forecast › links: Cost, Spares, Hours, at the Open in addresses", () => {
  const pos = { type: "pos", key: "p201", ref: { name: "P-201" } };
  const links = forecastLinks(pos, "site");
  assert.deepEqual(links.map((l) => l.label), ["Cost", "Spares", "Hours"]);
  assert.deepEqual(links.map((l) => l.to), [
    "/forecasts/costs?from=position%3Ap201&root=site",
    "/forecasts/spares?from=position%3Ap201&root=site",
    "/forecasts/hours?from=position%3Ap201&root=site",
  ]);
  // The same address the row menu's Open in › goes to.
  assert.equal(links[0].to, openInLink(pos, "open-in-costs", "site"));
  assert.equal(forecastLinks(pos)[1].to, "/forecasts/spares?from=position%3Ap201");
});

test("no Forecast › links on a design's rows or anything but a position", () => {
  const pos = { type: "pos", key: "p201", ref: {} };
  assert.deepEqual(forecastLinks(pos, null, { design: true }), []);
  assert.deepEqual(forecastLinks({ type: "loc", key: "l1", ref: {} }), []);
  assert.deepEqual(forecastLinks({ type: "item", key: "i1", ref: {} }), []);
  assert.deepEqual(forecastLinks(null), []);
});
