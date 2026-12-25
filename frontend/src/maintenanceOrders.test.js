import { test } from "node:test";
import assert from "node:assert/strict";
import {
  cancelNote, isOpenOrder, undatedRows, lateWorkText, createDetail, createLabel, createPlan, canRaise, dueSearchText, inArea, daysLate, doneText, dueDays, dueHorizon, dueHorizonParams, dueWithinText, groupDue,
  isOfKind, lateText, linesText, orderCardMeta, orderKind, orderTab, ordersPath, ordersSummary, dueAhead, packageMatches, packageNextVisit, packagePath, pauseRangeText, packageStatusText, packageStatusTone, packageTasksOn, splitOpen, orderLateText, orderPackage, packagesSummary,
} from "./maintenanceOrders.js";

const TODAY = "2026-11-10";

test("ordersPath: the Open tab is the page's own address; others and filters go in the query", () => {
  assert.equal(ordersPath(), "/maintenance/work-orders");
  assert.equal(ordersPath("open", { location: "l 1" }), "/maintenance/work-orders?location=l+1");
  assert.equal(ordersPath("due"), "/maintenance/work-orders?tab=due");
  assert.equal(ordersPath("closed", { q: "" }), "/maintenance/work-orders?tab=closed");
  assert.equal(packagePath("p/1"), "/maintenance/packages/p%2F1");
});

test("orderTab falls back to Open", () => {
  assert.equal(orderTab("closed"), "closed");
  assert.equal(orderTab("nope"), "open");
  assert.equal(orderTab(null), "open");
});

test("dueHorizon takes any days or weeks from the address, else the remembered choice, else 30 days", () => {
  const q = (s) => new URLSearchParams(s);
  assert.deepEqual(dueHorizon(q("days=7")), { value: 7, unit: "days" });
  // Not forced back to 7, 30 or 90 any more.
  assert.deepEqual(dueHorizon(q("days=45")), { value: 45, unit: "days" });
  assert.deepEqual(dueHorizon(q("weeks=6")), { value: 6, unit: "weeks" });
  assert.deepEqual(dueHorizon(q(""), { value: 2, unit: "weeks" }), { value: 2, unit: "weeks" });
  assert.deepEqual(dueHorizon(q("days=45"), { value: 2, unit: "weeks" }), { value: 45, unit: "days" });
  // Past the server's 366 days, not a number, or a unit it doesn't offer: the default.
  for (const bad of ["days=400", "days=abc", "days=0", "days=2.5", "weeks=60"]) assert.deepEqual(dueHorizon(q(bad)), { value: 30, unit: "days" });
  assert.deepEqual(dueHorizon(q(""), { value: 3, unit: "months" }), { value: 30, unit: "days" });
});

test("dueHorizonParams and dueDays: the address keys and the whole days the server is asked for", () => {
  assert.deepEqual(dueHorizonParams({ value: 30, unit: "days" }), { days: "", weeks: "" });
  assert.deepEqual(dueHorizonParams({ value: 45, unit: "days" }), { days: "45", weeks: "" });
  assert.deepEqual(dueHorizonParams({ value: 6, unit: "weeks" }), { days: "", weeks: "6" });
  assert.equal(dueDays({ value: 6, unit: "weeks" }), 42);
  assert.equal(dueDays({ value: 366, unit: "days" }), 366);
  assert.equal(dueDays({ value: 52, unit: "weeks" }), 364);
});

test("dueWithinText says the horizon an answer was read for", () => {
  assert.equal(dueWithinText(42, { value: 6, unit: "weeks" }), "6 weeks");
  assert.equal(dueWithinText(30, { value: 6, unit: "weeks" }), "30 days");
  assert.equal(dueWithinText(undefined, null), "30 days");
  assert.equal(dueWithinText(1, null), "1 day");
});

test("daysLate follows the server's overdue and a package visit's own count", () => {
  assert.equal(daysLate({ overdue: false, due: "2026-11-01" }, TODAY), null);
  assert.equal(daysLate({ overdue: true, due: "2026-11-06" }, TODAY), 4);
  assert.equal(daysLate({ overdue: true, due: "2026-11-01", days_late: 2 }, TODAY), 2);
  assert.equal(daysLate({ overdue: true, due: null }, TODAY), null);
  assert.equal(lateText(1), "1 day late");
  assert.equal(lateText(4), "4 days late");
  assert.equal(lateText(null), "");
});

test("splitOpen: overdue first, most late first; the rest keep the server's order", () => {
  const rows = [
    { id: "a", number: 1, overdue: true, due: "2026-11-08" },
    { id: "b", number: 2, overdue: false, due: "2026-11-12" },
    { id: "c", number: 3, overdue: true, due: "2026-11-01" },
    { id: "d", number: 4, overdue: false, due: null },
  ];
  const { overdue, open } = splitOpen(rows, TODAY);
  assert.deepEqual(overdue.map((w) => w.id), ["c", "a"]);
  assert.deepEqual(open.map((w) => w.id), ["b", "d"]);
});

test("ordersSummary puts the answer first, the late work in the shared wording", () => {
  assert.equal(ordersSummary({ open: [], due: [] }), "No open work orders. Nothing due in the next 30 days.");
  const open = [{ overdue: true, due: "2026-11-06" }, { overdue: false }, { overdue: false }];
  assert.equal(ordersSummary({ open, due: [{ overdue: true }, { overdue: true }, {}, {}], horizon: 30, today: TODAY,
    late: { work_orders_late: 1, tasks_overdue_without_work_order: 2 } }),
  "3 open work orders. 1 work order late (by up to 4 days) · 2 tasks overdue with no work order. 2 more tasks due in the next 30 days with no work order yet.");
  assert.equal(ordersSummary({ open: [], due: [{}], horizon: { value: 6, unit: "weeks" } }), "No open work orders. 1 task due in the next 6 weeks with no work order yet.");
  const two = [{ overdue: true, due: "2026-11-09" }, { overdue: true, due: "2026-11-03" }];
  assert.equal(ordersSummary({ open: two, today: TODAY, late: { work_orders_late: 2, tasks_overdue_without_work_order: 0 } }),
    "2 open work orders. 2 work orders late (by up to 7 days).");
  assert.equal(ordersSummary({ open: [{ overdue: false }], late: { work_orders_late: 0, tasks_overdue_without_work_order: 0 } }),
    "1 open work order. None late.");
  // No open work orders, but tasks overdue with none raised yet: still said.
  assert.equal(ordersSummary({ open: [], late: { work_orders_late: 0, tasks_overdue_without_work_order: 5 } }),
    "No open work orders. 5 tasks overdue with no work order.");
});

// Five jobs due within ten days read "4 due in the next 30 days": the four were tasks, three of them in one visit.
test("what's due counts work orders, and only the tasks that have none yet", () => {
  const on = (due, more = {}) => ({ due, overdue: false, ...more });
  const open = [on("2026-11-11"), on("2026-11-12"), on("2026-11-13"), on("2026-11-17"), on("2026-11-20"), on("2027-02-01"), on(null)];
  const covered = { open_work_order: { id: "w" } };
  const due = [covered, covered, covered, {}];
  assert.deepEqual(dueAhead({ open, due, today: TODAY, days: 30 }), { orders: 5, tasks: 1 });
  assert.equal(ordersSummary({ open, due, today: TODAY, late: {} }),
    "7 open work orders. None late. 5 due in the next 30 days, and 1 task with no work order yet.");
  assert.equal(ordersSummary({ open: [on("2026-11-10"), { due: "2026-11-01", overdue: true }], due: [covered], today: TODAY, late: { work_orders_late: 1 } }),
    "2 open work orders. 1 work order late (by up to 9 days). 1 more due in the next 30 days.");
  assert.equal(ordersSummary({ open: [{ due: "2026-11-01", overdue: true }], due: [], today: TODAY, late: { work_orders_late: 1 } }),
    "1 open work order. 1 work order late (by up to 9 days). Nothing else due in the next 30 days.");
});

test("a visit late by its hour meter is late by so many hours", () => {
  const byMeter = { number: 1, overdue: true, late: true, due: "2026-11-09", days_late: 1, by_meter: { over: 10 } };
  assert.equal(orderLateText(byMeter, TODAY), "10 h late");
  assert.deepEqual(orderCardMeta(byMeter, TODAY), { when: "10 h late", late: true, where: "" });
  assert.equal(orderLateText({ overdue: true, due: "2026-11-06" }, TODAY), "4 days late");
  assert.equal(orderLateText({ overdue: false, due: "2026-11-06" }, TODAY), "");
  const late = { work_orders_late: 1, tasks_overdue_without_work_order: 0 };
  assert.equal(ordersSummary({ open: [byMeter], today: TODAY, late }), "1 open work order. 1 work order late (by up to 10 h).");
  // Days and hours don't compare: the latest is by the days one is, when any is.
  assert.equal(ordersSummary({ open: [byMeter, { overdue: true, due: "2026-11-06" }], today: TODAY, late: { ...late, work_orders_late: 2 } }),
    "2 open work orders. 2 work orders late (by up to 4 days).");
});

test("a package whose visit passed with no work order is late too", () => {
  const p = { status: "active", owed_visit: { late: true, days_late: 13 } };
  assert.equal(packageStatusText(p), "Visit late");
  assert.equal(packageStatusTone(p), "danger");
  assert.equal(packageStatusText({ status: "active", owed_visit: { late: false } }), "Active");
  assert.equal(packagesSummary({ count: 5, open: 3, late: 2 }), "5 packages. 3 with a visit open, 2 late.");
  assert.equal(packagesSummary({ count: 1, open: 0, late: 1 }), "1 package. No visit open, 1 late.");
  assert.equal(packagesSummary({ count: 2, open: 0, late: 0 }), "2 packages. No visit open.");
  assert.equal(packagesSummary({ count: 2, late: 0, workOrders: false }), "2 packages.");
  assert.equal(packagesSummary(), "No packages here.");
});

test("lateWorkText: one wording for the late work on Home, Orders and Assets", () => {
  assert.equal(lateWorkText({ work_orders_late: 27, tasks_overdue_without_work_order: 5 }),
    "27 work orders late · 5 tasks overdue with no work order");
  assert.equal(lateWorkText({ work_orders_late: 1, tasks_overdue_without_work_order: 0 }), "1 work order late");
  assert.equal(lateWorkText({ work_orders_late: 0, tasks_overdue_without_work_order: 1 }), "1 task overdue with no work order");
  assert.equal(lateWorkText({ work_orders_late: 0, tasks_overdue_without_work_order: 0 }), "");
  assert.equal(lateWorkText(null), "");
  assert.equal(lateWorkText({ work_orders_late: 3 }, { worst: "1 day" }), "3 work orders late (by up to 1 day)");
});

test("groupDue: packages by name, then the tasks in none", () => {
  const rows = [
    { id: "t1", package: { id: "p2", name: "Weekly" } },
    { id: "t2" },
    { id: "t3", package: { id: "p1", name: "Monthly" } },
    { id: "t4", package: { id: "p2", name: "Weekly" } },
  ];
  const groups = groupDue(rows);
  assert.deepEqual(groups.map((g) => g.key), ["p1", "p2", "none"]);
  assert.deepEqual(groups[1].tasks.map((t) => t.id), ["t1", "t4"]);
  assert.equal(groups[2].package, null);
  assert.deepEqual(groupDue([]), []);
});

test("a visit is raised from its heading, but not while its work order is open", () => {
  const group = (pkg, ...tasks) => canRaise({ package: pkg && { id: "p", active: true, ...pkg }, tasks });
  assert.equal(group({}, { id: "a" }), true);
  assert.equal(group({ open_work_order: { id: "w", number: 121 } }, { id: "a" }), false); // late or not
  assert.equal(group({ active: false }, { id: "a" }), false);
  assert.equal(group({}, { id: "a", open_work_order: { id: "w" } }), false);
  assert.equal(group(null, { id: "a" }), false);
});

test("createPlan: one work order per package visit and per loose task", () => {
  const rows = [
    { id: "t1", package: { id: "p1", active: true } },
    { id: "t2", package: { id: "p1", active: true } },
    { id: "t3" },
    { id: "t4", open_work_order: { id: "w" } },
    { id: "t5", package: { id: "p2", active: false }, held: true },
    { id: "t6", package: { id: "p3", active: true }, open_work_order: { id: "w2" } },
  ];
  const plan = createPlan(rows);
  assert.deepEqual(plan, { packages: 1, tasks: 1, total: 2 });
  // A package's next visit waits for its open work order to be closed.
  const next = { id: "t7", package: { id: "p4", active: true, open_work_order: { id: "w3", number: 121 } } };
  assert.equal(createPlan([next]).total, 0);
  assert.equal(createLabel(plan), "Create 2 work orders");
  assert.equal(createDetail(plan), "1 package visit, 1 task");
  assert.equal(createLabel({ total: 1 }), "Create 1 work order");
  assert.equal(createDetail({ packages: 0, tasks: 3 }), "3 tasks");
});

test("doneText says what was done", () => {
  assert.equal(doneText({ status: "cancelled", done: [] }), "Cancelled");
  assert.equal(doneText({ status: "closed", done: [{ kind: "inspect", finding: "ok" }] }), "Checked, nothing done");
  assert.equal(doneText({ status: "closed", done: [{ kind: "replace" }, { kind: "repair" }, { kind: "replace" }] }),
    "Replaced, Repaired");
  assert.equal(doneText({ status: "closed", done: [{ kind: "inspect", finding: "found_failed" }] }), "Inspected, found failed");
  assert.equal(doneText({ status: "closed", done: [] }), "Closed");
});

test("linesText and orderKind", () => {
  assert.equal(linesText({ lines_answered: 13, lines_total: 29 }), "13 of 29 lines");
  assert.equal(linesText({ lines_total: 1 }), "0 of 1 line");
  assert.equal(linesText({}), "");
  assert.equal(orderKind({ package: { id: "p" } }), "package");
  assert.equal(orderKind({ type: "preventive" }), "task");
  assert.equal(orderKind({ type: "corrective" }), "hand");
  // The Kind filter: where it came from, or that a law requires it, wherever it came from.
  assert.ok(isOfKind({ type: "corrective" }, "") && isOfKind({ type: "corrective" }, "hand") && !isOfKind({ type: "corrective" }, "task"));
  assert.ok(isOfKind({ package: { id: "p" }, by_law: true }, "law") && !isOfKind({ package: { id: "p" } }, "law"));
});

test("packageStatusText and packageMatches", () => {
  assert.equal(packageStatusText({ status: "active" }), "Active");
  assert.equal(packageStatusText({ status: "active", open_work_order: { late: true } }), "Visit late");
  assert.equal(packageStatusText({ status: "paused", pause: { text: "paused until 1 Dec 2026" } }), "Paused until 1 Dec 2026");
  assert.equal(packageStatusText({ status: "retired" }), "Retired");
  assert.equal(packageStatusTone({ status: "active" }), "success");
  assert.equal(packageStatusTone({ status: "active", open_work_order: { late: true } }), "danger");
  assert.equal(packageStatusTone({ status: "paused" }), "warning");
  assert.equal(packageStatusTone({ status: "retired" }), "neutral");
  const p = { name: "Weekly round", subject: { name: "Pump house" }, cadence: { text: "every Saturday" } };
  assert.ok(packageMatches(p, "pump"));
  assert.ok(packageMatches(p, "SATURDAY"));
  assert.ok(packageMatches(p, ""));
  assert.ok(!packageMatches(p, "fan"));
});

test("inArea: a due task is in a site when its place is the site or inside it", () => {
  const row = { location: { id: "L3", path: [{ id: "L1" }, { id: "L2" }], display: "Riverside › Pump hall › Bay 3" } };
  assert.equal(inArea(row, ""), true);
  assert.equal(inArea(row, "L3"), true);
  assert.equal(inArea(row, "L1"), true);
  assert.equal(inArea(row, "L9"), false);
  assert.equal(inArea({ location: null }, "L1"), false);
  // An item's task: where the item is now.
  assert.equal(inArea({ at: { location: { id: "L1", path: [] } } }, "L1"), true);
});

test("dueSearchText: a due task is found by its site and what its position sits in", () => {
  const words = dueSearchText({
    name: "Check motor", subject: { name: "Drive motor 75 kW", within: "Riverside › Pump 3" },
    location: { name: "Bay 3", display: "Riverside › Bay 3" },
  });
  assert.ok(words.includes("Riverside › Pump 3"));
  assert.ok(words.includes("Riverside › Bay 3"));
});

test("a work order on a phone: when, then where, under its title", () => {
  const fmt = (d) => `[${d}]`;
  const late = { overdue: true, due: "2026-10-23", location: { name: "Pool Area" }, subject: { name: "Media filter" } };
  assert.deepEqual(orderCardMeta(late, TODAY, fmt), { when: "18 days late", late: true, where: "Pool Area" });
  assert.deepEqual(orderCardMeta({ due: "2026-12-04", subject: { name: "Media filter" } }, TODAY, fmt),
    { when: "Due [2026-12-04]", late: false, where: "Media filter" });
  assert.deepEqual(orderCardMeta({ overdue: true }, TODAY, fmt), { when: "Late", late: true, where: "" });
  assert.deepEqual(orderCardMeta({}, TODAY, fmt), { when: "No due date", late: false, where: "" });
});

test("Package tasks on… opens the picked tree isolated, on its LSA tab, its top row picked", () => {
  const url = new URL(packageTasksOn("pos 1"), "http://x");
  assert.equal(url.pathname, "/asset-register/explorer");
  assert.deepEqual(Object.fromEntries(url.searchParams), { arrange: "positions", tab: "maintenance", root: "pos 1", sel: "pos 1" });
});

test("a paused package's next visit in the list is its first visit back, as its page says", () => {
  const paused = { status: "paused", next_visit: null, after_pause: "2026-12-21", pause: { on: "2026-11-09", until: "2026-12-01" } };
  assert.deepEqual(packageNextVisit(paused), { on: "2026-12-21", afterPause: true });
  assert.deepEqual(packageNextVisit({ status: "active", next_visit: "2026-11-21" }), { on: "2026-11-21", afterPause: false });
  assert.equal(packageNextVisit({ status: "paused", next_visit: null }), null); // no return date
  assert.equal(packageNextVisit({ status: "retired", after_pause: "2026-12-21" }), null);
  const fmt = (d) => `[${d}]`;
  assert.equal(pauseRangeText(paused.pause, fmt), "[2026-11-09] – [2026-12-01]");
  assert.equal(pauseRangeText({ on: "2026-11-09", until: null }, fmt), "from [2026-11-09], no return date");
  assert.equal(pauseRangeText(null, fmt), "");
});

test("a work order can be edited or cancelled until it's closed or cancelled", () => {
  assert.deepEqual(["open", "planned", "in_progress", "waiting", "closed", "cancelled", undefined].map((status) => isOpenOrder({ status })),
    [true, true, true, true, false, false, false]);
  assert.equal(isOpenOrder(null), false);
});

test("cancelling says what it leaves: answered lines, and parts taken from stock", () => {
  assert.equal(cancelNote({ status: "in_progress" }), "");
  assert.equal(cancelNote({ lines: [{ state: "todo" }, {}] }), "");
  assert.match(cancelNote({ lines_answered: 1 }), /^1 line is already answered: cancelling records no work done on it\.$/);
  assert.match(cancelNote({ lines: [{ state: "done" }, { state: "problem" }, { state: "todo" }] }), /^2 lines are already answered/);
  assert.match(cancelNote({ parts: [{ stock: { returns: true } }, { stock: null }] }), /^Parts taken from stock stay out.*remove their line under/);
});

test("what Due soon can't list: each task, where it is and what it needs", () => {
  const rows = [
    { id: "t1", name: "Replace the diaphragm", why: "needs an hours counter on the position",
      subject: { kind: "position", id: "p1", name: "CD-201", within: "Works › Chemical dosing" }, location: { id: "l1", path: [] } },
    { id: "t2", name: "Grease it", why: "needs counter readings", subject: { kind: "item", id: "i1", name: "Motor" } },
  ];
  assert.deepEqual(undatedRows(rows), [
    { id: "t1", name: "Replace the diaphragm", where: "Works › Chemical dosing › CD-201", why: "an hours counter on the position", position: "p1" },
    { id: "t2", name: "Grease it", where: "Motor", why: "counter readings", position: null }]);
  assert.deepEqual(undatedRows(rows, "l1").map((r) => r.id), ["t1"]); // one site picked
  assert.deepEqual(undatedRows(undefined), []);
});

test("a visit's package is named under its title only when the title says something else", () => {
  assert.equal(orderPackage({ title: "Monthly pump service", package: { id: "p", name: "Monthly pump service" } }), "");
  assert.equal(orderPackage({ title: "Pump service, with the seal", package: { id: "p", name: "Monthly pump service" } }), "Monthly pump service");
  assert.equal(orderPackage({ title: "Bearing hot", package: null }), "");
});
