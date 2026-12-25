import { test } from "node:test";
import assert from "node:assert/strict";
import {
  ATTENTION_ROWS, LITTLE_WORK, NEAR_EMPTY, RECENT_ROWS, attentionFailed, attentionReady, attentionRest, attentionRows, dayText,
  recentRows, maintenanceRecent, dueFigures, dueRows, fleetRows, lateFigures, lateSummary, maintenanceRows, otherRecent, recentFor, sparesRows, startersPlace,
  waitingFigures, workTodayRows, planFigures, reportRows, shortSparesPath, sparesFigure, sparesNoneShort,
} from "./home.js";
import { lateWorkText, ordersSummary } from "./maintenanceOrders.js";
import { dueText } from "./maintenanceAssets.js";

test("needs attention: worst first, samples left out, only contradicted evidence", () => {
  const rows = attentionRows({
    changes: {
      alerts: [{ fleet_id: "f1", fleet: "Trucks", url: "/forecasts/f1", text: "Above 3", at: "2026-10-10" }],
      rcm_evidence: [
        { position_id: "p1", position: "Line 2", mode: "Bearing wear", status: "contradicted",
          url: "/asset-register/explorer?arrange=positions&tab=rcm&sel=p1" },
        { position_id: "p2", position: "Line 3", mode: "Seal", status: "supported",
          url: "/asset-register/explorer?arrange=positions&tab=rcm&sel=p2" },
      ],
    },
    tracked: [
      { id: "t1", name: "Pads", tracking: { replace: 2, plan: 1 } },
      { id: "t2", name: "Sample pads", is_sample: true, tracking: { replace: 5 } },
      { id: "t3", name: "Belts", tracking: { plan: 1 } },
      { id: "t4", name: "Fine", tracking: { healthy: 4 } },
    ],
    maintenance: { due: [
      { id: "k1", name: "Grease", next_due: "2026-10-20", overdue: false },
      { id: "k2", name: "Inspect", next_due: "2026-10-01", overdue: true, open_work_order: { id: "w9", number: 9 } },
      { id: "k3", name: "No date" },
    ] },
  });
  // "Inspect" has a work order open: it shows as that work order (none in this overview), not twice.
  assert.deepEqual(rows.map((r) => r.name), ["Line 2", "Pads", "Trucks", "Belts", "Grease"]);
  assert.equal(rows.find((r) => r.name === "Line 2").url, "/asset-register/explorer?arrange=positions&tab=rcm&sel=p1");
  assert.equal(rows.find((r) => r.name === "Pads").detail, "2 items past the replace threshold");
  assert.equal(rows.find((r) => r.name === "Grease").url, "/maintenance/work-orders?tab=due");
  assert.match(rows.find((r) => r.name === "Grease").detail, /^Due 20 Oct 2026 · no work order yet$/);
  // Four like pumps have the same check: each row says whose.
  const [check] = maintenanceRows({ due: [{ id: "t9", name: "Vibration check", next_due: "2027-01-20",
    subject: { name: "Drive-end bearing", within: "HLP-02 › Pump" } }] });
  assert.equal(check.detail, "HLP-02 › Pump › Drive-end bearing · Due 20 Jan 2027 · no work order yet");
  // Work a law requires says so, as a task and as its work order.
  const [task] = maintenanceRows({ due: [{ id: "t9", name: "Annual inspection", next_due: "2027-01-20", source: "statutory", subject: { name: "Crane 1" } }] });
  assert.equal(task.detail, "Crane 1 · Due 20 Jan 2027 · required by law · no work order yet");
  const [order] = maintenanceRows({ open_work_orders: [{ id: "w1", number: 1, title: "Annual inspection", due: "2027-01-20", by_law: true, subject: { name: "Crane 1" } }] });
  assert.equal(order.detail, "Due 20 Jan 2027 · Crane 1 · required by law");
});

test("a task whose package's visit passed with no work order says how late, and how many it missed", () => {
  const [row] = maintenanceRows({ due: [{ id: "t9", name: "Grease", next_due: "2026-09-10", overdue: true, subject: { name: "Pump 1" },
    package: { id: "p1", owed_visit: { visit_on: "2026-09-10", late: true, days_late: 66, visits_missed: 3 } } }] });
  assert.equal(row.detail, "Pump 1 · Due 10 Sep 2026 · 66 days late · 3 visits missed · no work order yet");
  assert.equal(row.kind, "Overdue");
  const [order] = maintenanceRows({ today: "2026-11-10", open_work_orders: [{ id: "w1", number: 4, title: "Service", overdue: true,
    due: "2026-11-09", days_late: 1, by_meter: { over: 10 }, subject: { name: "Mower" } }] });
  assert.equal(order.detail, "Due 9 Nov 2026 · 10 h late · Mower");
});

// Home said "Nothing needs you right now" with three new requests waiting.
test("new requests are one row, in warning colours when any is urgent or high priority", () => {
  const [row, ...more] = attentionRows({ requests: { new: 3, urgent: 1, high: 1 } });
  assert.deepEqual(more, []);
  assert.deepEqual([row.name, row.tone, row.url, row.detail],
    ["3 new requests", "warning", "/maintenance/inbox", "1 urgent · 1 high priority · not answered yet"]);
  const [calm] = attentionRows({ requests: { new: 1, urgent: 0, high: 0 } });
  assert.deepEqual([calm.name, calm.tone, calm.detail], ["1 new request", null, "not answered yet"]);
  // None waiting, or somebody who can't answer them: no row. Not read: Home says so.
  assert.deepEqual(attentionRows({ requests: { new: 0, urgent: 0, high: 0 } }), []);
  assert.deepEqual(attentionRows({ requests: undefined }), []);
  assert.equal(attentionFailed({ changes: {}, tracked: [], access: true, maintenance: {}, requests: null }), true);
  assert.equal(attentionFailed({ changes: {}, tracked: [], access: true, maintenance: {}, requests: undefined }), false);
});

test("needs attention is empty with nothing to go on", () => {
  assert.deepEqual(attentionRows(), []);
  assert.deepEqual(attentionRows({ changes: null, tracked: null, maintenance: null }), []);
});

test("needs attention is ready only once every source it reads has answered", () => {
  const loaded = { changes: { alerts: [] }, tracked: [], access: false };
  // Nothing in yet, and each source alone still loading: not ready, so no "nothing needs you".
  assert.equal(attentionReady(), false);
  assert.equal(attentionReady({ ...loaded, changes: undefined }), false);
  assert.equal(attentionReady({ ...loaded, tracked: undefined }), false);
  assert.equal(attentionReady({ ...loaded, access: undefined }), false);
  // Without Reliafy Maintenance the overview is never asked for.
  assert.equal(attentionReady(loaded), true);
  // With it, the overview must be in: this is the wait that showed the empty sentence too early.
  assert.equal(attentionReady({ ...loaded, access: true }), false);
  assert.equal(attentionReady({ ...loaded, access: true, maintenance: { due: [] } }), true);
  // A source that failed (null) has answered: the page doesn't wait for ever.
  assert.equal(attentionReady({ ...loaded, changes: null }), true);
  assert.equal(attentionReady({ ...loaded, access: true, maintenance: null }), true);
  // The Maintenance access check itself failed: ready (no "Loading…" for ever) and failed (Try again).
  assert.equal(attentionReady({ ...loaded, access: null }), true);
  assert.equal(attentionFailed({ ...loaded, access: null }), true);
});

test("needs attention: the rows not shown are linked to the pages that list them", () => {
  const due = (n) => Array.from({ length: n }, (_, i) => ({ key: `due-t${i}` }));
  // Everything fits: nowhere else to send anyone.
  assert.deepEqual(attentionRest(due(ATTENTION_ROWS)), []);
  assert.deepEqual(attentionRest([]), []);
  assert.deepEqual(attentionRest(), []);
  // 35 due tasks, 6 shown: the rest are on Due soon, named once.
  assert.deepEqual(attentionRest(due(35)), [{ to: "/maintenance/work-orders?tab=due", label: "Due soon" }]);
  // Only the rows left out count: a shown alert doesn't add its page.
  assert.deepEqual(attentionRest([{ key: "alert-f1-x" }, ...due(ATTENTION_ROWS)]),
    [{ to: "/maintenance/work-orders?tab=due", label: "Due soon" }]);
  // Open work orders left out are on Orders.
  assert.deepEqual(attentionRest([...due(ATTENTION_ROWS), { key: "order-w1" }]),
    [{ to: "/maintenance/work-orders", label: "Orders" }]);
  // Mixed kinds left out: each page once, in the rows' order; alerts and RCM evidence share one.
  const mixed = [...due(ATTENTION_ROWS), { key: "track-f2" }, { key: "alert-f1-x" }, { key: "rcm-p1-m-u" }, { key: "due-z" }];
  assert.deepEqual(attentionRest(mixed).map((p) => [p.to, p.label]),
    [["/risk", "Condition monitoring"], ["/changes", "What changed"], ["/maintenance/work-orders?tab=due", "Due soon"]]);
  // A smaller window, and a row of a kind with no page of its own.
  assert.deepEqual(attentionRest([{ key: "due-a" }, { key: "track-b" }], 1).map((p) => p.to), ["/risk"]);
  assert.deepEqual(attentionRest([{ key: "due-a" }, { key: "other-b" }], 1), []);
});

test("the ways to start: large and first when near-empty, compact and first with a little work, last with plenty", () => {
  assert.equal(startersPlace(0), "large");
  assert.equal(startersPlace(NEAR_EMPTY - 1), "large");
  assert.equal(startersPlace(NEAR_EMPTY), "first");
  assert.equal(startersPlace(LITTLE_WORK - 1), "first");
  // From a full Recent list up, the order is as it was: the lists, then the ways to start.
  assert.equal(LITTLE_WORK, RECENT_ROWS);
  assert.equal(startersPlace(LITTLE_WORK), "last");
  assert.equal(startersPlace(400), "last");
});

test("recent: own items only, newest save first, each linked to its page", () => {
  const rows = recentRows({
    models: [{ id: "m1", type: "life", kind: "Non-repairable model", name: "Bearings", to: "/models/m/m1", created_at: "2026-10-03" },
      { id: "m2", type: "life", name: "Sample", is_sample: true, to: "/models/m/m2", created_at: "2026-10-09" }],
    datasets: [{ id: "d1", name: "Lives", n_rows: 1, created_at: "2026-10-05" }],
    rbds: [{ id: "r1", name: "Pump train", n_nodes: 3, n_blocks: 1, created_at: "2026-09-01", updated_at: "2026-10-07" }],
    analyses: [{ id: "a1", name: "Bearing replacement", headline: "Every 580 h", updated_at: "2026-10-01" }],
  });
  assert.deepEqual(rows.map((r) => r.url), ["/systems/b/r1", "/data/d1", "/models/m/m1", "/strategy/analyses/a1"]);
  assert.equal(rows[1].detail, "1 row");
  assert.equal(rows[2].kind, "Non-repairable model");
  // A diagram is named as the menu names them (RBDs), not "Block diagram".
  assert.equal(rows[0].kind, "RBD");
  // One component between Input and Output is one block, not three (DES-J10).
  assert.equal(rows[0].detail, "1 block");
});

test("a workspace date reads as that calendar day", () => {
  assert.equal(dayText("2026-10-20"), "20 Oct 2026");
  assert.equal(dayText(""), "");
});

// ---- Role cards ----

const RECENT = recentRows({
  models: [{ id: "m1", type: "life", name: "Bearings", to: "/models/m/m1", created_at: "2026-10-03" }],
  datasets: [{ id: "d1", name: "Lives", n_rows: 3, created_at: "2026-10-04" }],
  rbds: [{ id: "r1", name: "Pump train", n_nodes: 4, created_at: "2026-10-05" }],
  forecasts: [{ id: "f1", name: "Trucks", n_items: 40, created_at: "2026-10-06" }],
});

test("a prediction or a report alone is work of your own: Home lists it", () => {
  const rows = recentRows({
    predictions: [{ id: "p1", name: "PSU board", created_at: "2026-10-03" }],
    maintainability: [{ id: "q1", name: "Pump repairs", updated_at: "2026-10-04" }],
    reports: [{ id: "x1", title: "Design review", sections: [{}, {}], updated_at: "2026-10-05" }],
  });
  assert.deepEqual(rows.map((r) => [r.kind, r.name, r.url, r.detail]), [
    ["Report", "Design review", "/reports?open=x1", "2 sections"],
    ["Maintainability prediction", "Pump repairs", "/maintainability/q1", null],
    ["Reliability prediction", "PSU board", "/predictions/p1", null],
  ]);
});

test("role cards: each recent card shows its kind, and the rest stays in Recent", () => {
  assert.deepEqual(recentFor("recent-models", RECENT).map((r) => r.url), ["/models/m/m1"]);
  assert.deepEqual(recentFor("recent-data", RECENT).map((r) => r.url), ["/data/d1"]);
  assert.deepEqual(recentFor("recent-systems", RECENT).map((r) => r.url), ["/systems/b/r1"]);
  assert.deepEqual(otherRecent(["recent-models", "recent-data"], RECENT).map((r) => r.url),
    ["/forecasts/f1", "/systems/b/r1"]);
  assert.equal(otherRecent([], RECENT).length, RECENT.length);
});

test("role cards: a fleet's alert comes before the fleet, once", () => {
  const attention = [{ key: "alert-f1-x", url: "/forecasts/f1", kind: "Fleet alert" },
    { key: "due-t", url: "/maintenance", kind: "Overdue" }];
  assert.deepEqual(fleetRows(attention, RECENT).map((r) => r.key), ["alert-f1-x"]);
  assert.deepEqual(fleetRows([], RECENT).map((r) => r.url), ["/forecasts/f1"]);
});

const OVERVIEW = {
  today: "2026-10-20",
  due: [{ id: "t1", name: "Grease", next_due: "2026-10-18", overdue: true, open_work_order: { id: "w1", number: 7 } }],
  open_work_orders: [
    { id: "w2", number: 8, title: "Seal", due: "2026-10-20", subject: { name: "P-101" } },
    { id: "w1", number: 7, title: "Grease", due: "2026-10-18", overdue: true },
    { id: "w3", number: 9, title: "Later", due: "2026-11-01" },
  ],
  late: { work_orders_late: 1, tasks_overdue_without_work_order: 0 },
  proposals: [{ id: "p" }],
  critical_spares: [{ id: "c1", usable_on_hand: 0, min_on_hand: 2, part: { id: "pt", part_number: "B-1", name: "Bearing" } }],
};

test("role cards: due tasks, today's work orders and short spares from the overview", () => {
  assert.deepEqual(dueRows(OVERVIEW).map((r) => [r.kind, r.url]), [
    ["Late", "/maintenance/work-orders/w1"], ["Open", "/maintenance/work-orders/w2"], ["Open", "/maintenance/work-orders/w3"]]);
  assert.deepEqual(workTodayRows(OVERVIEW).map((r) => [r.kind, r.name]), [["Overdue", "#7 Grease"], ["Today", "#8 Seal"]]);
  assert.deepEqual(workTodayRows(null), []);
  assert.deepEqual(sparesRows(OVERVIEW).map((r) => [r.kind, r.url, r.detail]),
    [["None left", "/asset-register/parts/pt", "keep 2 · usable 0 · short 2"]]);
});

test("role cards: the manager's figures, from the tree's RCM rollup and the overview, each only when it's there", () => {
  const rollup = { modes: 9, decided: 7, supported: 3, contradicted: 1, unevidenced: 2, inconclusive: 1, stale: 0 };
  const rcm = waitingFigures(rollup);
  assert.deepEqual(rcm.map((f) => f.n), [3, 1, 3]);
  assert.ok(rcm.every((f) => f.to === "/asset-register/explorer?tab=rcm"));
  const both = waitingFigures(rollup, OVERVIEW);
  assert.deepEqual(both.slice(3).map((f) => [f.label, f.n]),
    [["changes to decide", 1], ["work orders late", 1], ["tasks overdue with no work order", 0], ["open work orders", 3]]);
  // Without Reliafy Maintenance there is no RCM on the tree and no overview: nothing to show.
  assert.deepEqual(waitingFigures(), []);
  assert.deepEqual(waitingFigures(null, OVERVIEW).map((f) => f.label),
    ["changes to decide", "work orders late", "tasks overdue with no work order", "open work orders"]);
});

// Before Nov 2026 hand-raised work orders a month late never
// reached Home, which listed only work raised from tasks.
const HOUSE = {
  today: "2026-11-20",
  open_work_orders: [
    { id: "w7", number: 7, title: "Gutter clean", type: "corrective", due: "2026-11-14", overdue: true },
    { id: "w4", number: 4, title: "Fix the gate", type: "corrective", due: "2026-10-18", overdue: true, subject: { name: "Gate" } },
    { id: "w12", number: 12, title: "Filter swap", type: "preventive", due: "2026-11-02", overdue: true },
    { id: "w20", number: 20, title: "Paint fence", type: "corrective", due: "2026-12-15", overdue: false },
    { id: "w21", number: 21, title: "Whenever", type: "corrective", due: null, overdue: false },
  ],
  due: [
    // Raised: shown once, as work order #12.
    { id: "t1", name: "Filter swap", next_due: "2026-11-02", overdue: true, open_work_order: { id: "w12", number: 12 } },
    // Overdue with no work order yet.
    { id: "t2", name: "Test the RCD", next_due: "2026-10-25", overdue: true },
    { id: "t3", name: "Flush the tank", next_due: "2026-12-01", overdue: false },
  ],
  late: { work_orders_late: 3, tasks_overdue_without_work_order: 1 },
};

test("needs attention lists every open work order, however raised, and tasks with none, oldest due first", () => {
  const rows = maintenanceRows(HOUSE);
  assert.deepEqual(rows.map((r) => r.key),
    ["order-w4", "due-t2", "order-w12", "order-w7", "due-t3", "order-w20", "order-w21"]);
  const gate = rows[0];
  assert.equal(gate.kind, "Late");
  assert.equal(gate.tone, "danger");
  assert.equal(gate.name, "#4 Fix the gate");
  assert.equal(gate.url, "/maintenance/work-orders/w4");
  assert.equal(gate.detail, "Due 18 Oct 2026 · 33 days late · Gate");
  // Home's list: the late and overdue ones first (danger), oldest first, then the rest.
  const home = attentionRows({ maintenance: HOUSE });
  assert.deepEqual(home.slice(0, 4).map((r) => r.name), ["#4 Fix the gate", "Test the RCD", "#12 Filter swap", "#7 Gutter clean"]);
  // The rows count what the shared counts count: late work orders and overdue tasks with none.
  assert.equal(home.filter((r) => r.kind === "Late").length, HOUSE.late.work_orders_late);
  assert.equal(home.filter((r) => r.kind === "Overdue").length, HOUSE.late.tasks_overdue_without_work_order);
});

test("one count, one wording: Home, Orders and Assets say the late work the same way", () => {
  const words = "3 work orders late · 1 task overdue with no work order";
  assert.equal(lateWorkText(HOUSE.late), words);
  assert.equal(lateSummary(HOUSE), words);
  assert.match(ordersSummary({ open: HOUSE.open_work_orders, late: HOUSE.late, today: HOUSE.today }),
    /^5 open work orders\. 3 work orders late \(by up to 33 days\) · 1 task overdue with no work order\.$/);
  assert.equal(dueText({ due: 2, overdue: 2, late: HOUSE.late }).overdue, words);
  assert.deepEqual(lateFigures(HOUSE).map((f) => [f.label, f.n]),
    [["work orders late", 3], ["tasks overdue with no work order", 1]]);
  assert.equal(lateSummary(null), "");
});

test("what's due on Home counts work orders, a job raised by hand too, and the tasks that have none yet", () => {
  const read = { today: "2026-12-25", horizon_days: 30, due: [{ open_work_order: { id: "w1" } }, { open_work_order: { id: "w1" } }, {}],
    open_work_orders: [{ id: "w1", due: "2026-12-28" }, { id: "w2", due: "2026-12-26" }, { id: "w3", due: "2027-03-01" }] };
  assert.deepEqual(dueFigures(read, "30 days", "/due"), [
    { label: "work orders due in 30 days", n: 2, to: "/maintenance/work-orders" },
    { label: "tasks due in 30 days with no work order", n: 1, to: "/due" },
  ]);
});

// Before Nov 2026 a failed load said "Nothing needs you right now" and welcomed a new account.
test("needs attention says it failed, not that there's nothing, when what it reads didn't load", () => {
  const ok = { changes: { alerts: [] }, tracked: [], access: false };
  assert.equal(attentionFailed(ok), false);
  assert.equal(attentionFailed({ ...ok, changes: null }), true);
  assert.equal(attentionFailed({ ...ok, tracked: null }), true);
  assert.equal(attentionFailed({ ...ok, access: true, maintenance: null }), true);
  assert.equal(attentionFailed({ ...ok, access: true, maintenance: { due: [] } }), false);
  // Without Maintenance, its overview isn't read: not a failure.
  assert.equal(attentionFailed({ ...ok, maintenance: null }), false);
  // A failed source is still an answer: the card stops loading and shows the error.
  assert.equal(attentionReady({ ...ok, changes: null }), true);
});

test("work management off: the plan card's figures, and no late or open work waiting", () => {
  const m = { work_management: false, proposals: [{ id: "p" }], critical_spares: [{ id: "s" }, { id: "t" }],
    summary: { tasks: 7 }, late: { work_orders_late: 0, tasks_overdue_without_work_order: 0 }, open_work_orders: [] };
  assert.deepEqual(planFigures(m).map((f) => [f.label, f.n, f.to]), [
    ["changes proposed", 1, "/maintenance/packages"], ["critical spares short", 2, planFigures(m)[1].to],
    ["planned tasks", 7, "/maintenance/packages"]]);
  assert.deepEqual(planFigures(null), []);
  const labels = waitingFigures(null, m).map((f) => f.label);
  assert.deepEqual(labels, ["changes to decide"]);
  assert.equal(waitingFigures(null, m)[0].to, "/maintenance/packages");
  for (const f of planFigures(m)) assert.doesNotMatch(f.label, /work order|overdue|late|due/);
});

test("no critical spare marked is said apart from none short", () => {
  assert.equal(sparesNoneShort({ critical_spares: [], critical_marked: 0 }),
    "No critical spares marked yet, so there's no stock to check. Mark one on a position's Parts list.");
  assert.equal(sparesNoneShort({ critical_spares: [], critical_marked: 1 }), "0 of 1 critical spare short.");
  assert.equal(sparesNoneShort({ critical_spares: [], critical_marked: 5 }), "0 of 5 critical spares short.");
  assert.equal(sparesNoneShort({ critical_spares: [] }), "No critical spare is short."); // how many isn't said
  assert.deepEqual(sparesFigure({ critical_spares: [], critical_marked: 0 }, "/x"),
    { label: "critical spares marked", n: 0, to: null });
  assert.deepEqual(sparesFigure({ critical_spares: [{ id: "a" }], critical_marked: 5 }, "/x"),
    { label: "critical spares short", n: 1, to: "/x", alert: true });
});

test("critical spares short links where they can be seen, never the Assets list", () => {
  const one = { critical_spares: [{ id: "c1", part: { id: "pt" } }] };
  const two = { critical_spares: [{ id: "c1", part: { id: "pt" } }, { id: "c2", part: { id: "pu" } }] };
  assert.equal(shortSparesPath(one, false), "/asset-register/parts/pt");
  // Several, with Parts and stock hidden: no link (the card lists each one, each opening its part).
  assert.equal(shortSparesPath(two, false), null);
  assert.ok(shortSparesPath(two, true)); // Parts and stock shown: its list
});

test("Needs attention lists critical spares short and readings past their alarm", () => {
  const maintenance = {
    today: "2026-12-06",
    critical_spares: [{ id: "l1", min_on_hand: 2, usable_on_hand: 0, part: { id: "p1", part_number: "AVR-B", name: "Regulator" },
      position: { name: "Alternator" } }],
    alarms: [{ id: "mp1", name: "Bearing vibration", unit: "mm/s", reading: 7.4, read_on: "2026-12-04", status: "high",
      limit: 7.1, on: { kind: "position", id: "pos1", name: "Pump 3" } }],
  };
  const rows = attentionRows({ maintenance });
  const spare = rows.find((r) => r.key === "spare-l1");
  assert.equal(spare.kind, "None left");
  assert.equal(spare.detail, "keep 2 · usable 0 · short 2 · Alternator");
  const alarm = rows.find((r) => r.key === "alarm-mp1");
  assert.equal(alarm.name, "Pump 3 · Bearing vibration");
  assert.equal(alarm.url, "/asset-register/points/mp1");
  assert.equal(alarm.detail, "7.4 mm/s on 4 Dec 2026 · high alarm 7.1 mm/s");
  assert.equal(alarm.tone, "danger");
  // The rows beyond the first few: spares have no list page while Parts and stock is hidden.
  const many = Array.from({ length: 8 }, (_, i) => ({ key: `spare-${i}` }));
  assert.deepEqual(attentionRest(many, 6, false), []);
  assert.equal(attentionRest(many, 6, true)[0].label, "Parts and stock");
});

// SPC-J07: "6 of 7" with no way to the 7th (a critical spare with Parts and stock off has no page):
// Home's "Needs attention" shows all its rows in place.
import { readFileSync as readSource } from "node:fs";

test("Needs attention opens in full in place: Show all N, then Show fewer", () => {
  const src = readSource(new URL("./views/HomePage.jsx", import.meta.url), "utf8");
  assert.match(src, /rows=\{allAttention \? needs : needs\.slice\(0, ATTENTION_ROWS\)\}/);
  assert.match(src, />Show all \{rows\.length\}<\/button>/);
  assert.match(src, />Show fewer<\/button>/);
});

test("Recent lists maintenance packages and tasks changed or opened, newest first", async () => {
  const { noteOpened, openedRecently } = await import("./recentOpened.js");
  const store = new Map();
  const storage = { getItem: (k) => store.get(k) ?? null, setItem: (k, v) => store.set(k, v) };
  // Nothing opened yet: no maintenance rows.
  assert.deepEqual(maintenanceRecent([], openedRecently("t1", storage)), []);
  // The planner opens a package: it's in Recent, above older work.
  noteOpened("t1", { kind: "package", id: "pk1", name: "Fence walk", path: "/maintenance/packages/pk1", detail: "2 tasks" },
    "2026-12-11T01:00:00Z", storage);
  const changed = [{ kind: "task", id: "t9", name: "Check oil", path: "/asset-register/explorer?sel=p", detail: "Pump",
    at: "2026-12-10T22:00:00+00:00" }];
  const rows = recentRows({
    rbds: [{ id: "r1", name: "Loop", n_blocks: 3, updated_at: "2026-12-09T00:00:00+00:00" }],
    maintenance: maintenanceRecent(changed, openedRecently("t1", storage)),
  });
  assert.deepEqual(rows.map((r) => [r.kind, r.name, r.url]), [
    ["Maintenance package", "Fence walk", "/maintenance/packages/pk1"],
    ["Maintenance task", "Check oil", "/asset-register/explorer?sel=p"],
    ["RBD", "Loop", "/systems/b/r1"],
  ]);
  // Another workspace's opens stay there.
  assert.deepEqual(openedRecently("t2", storage), []);
  // Changed and opened: once, at the latest, with the server's (current) name.
  const both = maintenanceRecent([{ kind: "package", id: "pk1", name: "Fence walk (renamed)", path: "/p", at: "2026-12-10T00:00:00Z" }],
    openedRecently("t1", storage));
  assert.deepEqual(both.map((r) => [r.name, r.at]), [["Fence walk (renamed)", "2026-12-11T01:00:00Z"]]);
  // Storage that throws: nothing remembered, nothing broken.
  const broken = { getItem: () => { throw new Error("blocked"); }, setItem: () => { throw new Error("blocked"); } };
  noteOpened("t1", { kind: "package", id: "x", name: "X", path: "/x" }, undefined, broken);
  assert.deepEqual(openedRecently("t1", broken), []);
});

test("Recent puts a record opened since at the top, and What changed leaves out one's own new items it lists", async () => {
  const { forgetPages, forgetRecord, notePage, pagesOpened } = await import("./recentOpened.js");
  const { changeRows, homeChangeRows, leftOutText } = await import("./changes.js");
  const { recentGroup } = await import("./globalSearch.js");
  // As localStorage: its keys are its own properties.
  const storage = Object.create({ getItem(k) { return this[k] ?? null; }, setItem(k, v) { this[k] = v; }, removeItem(k) { delete this[k]; } });
  notePage("personal", "/data/d1", "Pump lives", "2026-12-20T10:00:00.000Z", storage);
  notePage("personal", "/systems/b/r1", "Skid", "2026-12-20T09:00:00.000Z", storage);
  notePage("personal", "/libraries/generic", "Generic", undefined, storage); // no record's id
  const items = {
    datasets: [{ id: "d1", name: "Pump lives", n_rows: 9, created_at: "2026-12-01T00:00:00+00:00" }],
    rbds: [{ id: "r1", name: "Skid rev B", n_blocks: 3, updated_at: "2026-12-19T00:00:00+00:00" }, { id: "r2", name: "Loop", updated_at: "2026-12-20T09:30:00+00:00" }],
  };
  assert.deepEqual(recentRows(items).map((r) => r.name), ["Loop", "Skid rev B", "Pump lives"]);
  const rows = recentRows({ ...items, opened: pagesOpened("personal", storage) });
  assert.deepEqual(rows.map((r) => r.name), ["Pump lives", "Loop", "Skid rev B"]);

  const news = changeRows({ new: [{ collection: "rbds", id: "r2", type: "RBD", name: "Loop", url: "/systems/b/r2" },
    { collection: "rbds", id: "r1", type: "RBD", name: "Skid rev B", url: "/systems/b/r1", by: "Ana" }] });
  assert.deepEqual(homeChangeRows(news, rows.map((r) => r.url)).map((r) => r.name), ["Skid rev B"]);
  assert.equal(homeChangeRows(news).length, 2);
  // "2 items were added" over a list of one: the line under it says where the other is.
  const two = { counts: { new: 2 }, new: [{}, {}] };
  const home = homeChangeRows(news, rows.map((r) => r.url));
  assert.equal(leftOutText(two, news, home, 1), "Not listed here: 1 new item that Recent shows.");
  assert.equal(leftOutText(two, news, news, 2), "");
  assert.equal(leftOutText(two, news, [], 0), "Recent shows them.");
  assert.equal(leftOutText({ counts: { new: 60 }, new: Array(50) }, Array(50), Array(48), 4), "Not listed here: 54 more changes and 2 new items that Recent shows.");

  // The search box, before anything is typed: not the page on screen.
  const [group] = recentGroup(pagesOpened("personal", storage), "/data/d1", () => "RBDs");
  assert.deepEqual(group.results.map((r) => [r.name, r.path, r.context]), [["Skid", "/systems/b/r1", "RBDs"]]);
  forgetRecord("personal", "/api/rbds/r1?x=1", storage);
  assert.deepEqual(pagesOpened("personal", storage).map((r) => r.name), ["Pump lives"]);
  forgetPages(storage);
  assert.deepEqual(pagesOpened("personal", storage), []);
  assert.deepEqual(recentGroup([]), []);
});

test("a report you have says your own actions, then what you're asked, each with its own date", () => {
  const [row] = reportRows([{ id: "r1", name: "FR-4 · Seal leaking", path: "/asset-register?report=r1", position: "Mechanical seal", status: "corrective_action", mine: true, given: true,
    asked: "Is it rewritten?", overdue: 1, next_due: "2027-01-20", given_due: { on: "2027-08-11", late: false },
    own_actions: [{ what: "Tell the night shift", due: { on: "2027-01-20", late: true } }, { what: "Rewrite the procedure", due: null }], actions: 4, actions_late: 2 }]);
  const day = (d) => dayText(d);
  assert.equal(row.detail, `Your action: Tell the night shift · was due ${day("2027-01-20")}\nYour action: Rewrite the procedure`
    + `\nFor you: Is it rewritten? · due ${day("2027-08-11")}`
    + "\nMechanical seal · Corrective action · 4 actions still open, 2 overdue");
  assert.equal(row.tone, "warning");
});
