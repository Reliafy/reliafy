import { test } from "node:test";
import assert from "node:assert/strict";
import { cardFailed, homeFromSummary } from "./homeSummary.js";
import { modelRows } from "./modelRows.js";
import { attentionFailed, attentionReady, attentionRows, recentRows } from "./home.js";

const life = { models: [{ id: "m1", name: "Pumps", distribution: "Weibull", created_at: "2026-11-02" }] };
const alt = { models: [{ id: "a1", name: "Bearings", distribution: "Weibull", life_model: "Arrhenius",
  created_at: "2026-11-05" }] };
const summary = {
  maintenance: true,
  sections: {
    models: life, alt_models: alt, recurrent_models: { models: [] }, degradation_models: { models: [] },
    joint_models: { models: [] },
    datasets: { datasets: [{ id: "d1", name: "Pump data", created_at: "2026-11-01" }] },
    rbds: { rbds: [] }, fleets: { fleets: [] }, strategy_analyses: { analyses: [] },
    tracked_fleets: { fleets: [{ id: "t1", name: "Line 2" }] },
    changes: { counts: { items: 2 }, sentence: "2 things changed." },
    maintenance_overview: { due: [], open_work_orders: [], late: { work_orders_late: 0 } },
    rcm_rollup: { decisions: 3 },
  },
  errors: {},
};

test("Home draws from the summary what it used to read from each list", () => {
  const home = homeFromSummary(summary);
  // The models are the rows the Models list draws, from the same lists.
  assert.deepEqual(home.lists.models, modelRows({ life, alt }));
  assert.deepEqual(home.lists.models.map((m) => m.id), ["a1", "m1"]);
  assert.deepEqual(home.lists.datasets, summary.sections.datasets.datasets);
  assert.deepEqual(home.lists.tracked, summary.sections.tracked_fleets.fleets);
  assert.equal(home.lists.failed, false);
  assert.equal(home.changes, summary.sections.changes);
  assert.equal(home.access, true);
  assert.equal(home.maintenance, summary.sections.maintenance_overview);
  assert.deepEqual(home.rcm, { decisions: 3 });
  assert.deepEqual(home.failedParts, []);
  assert.equal(attentionReady({ ...home, tracked: home.lists.tracked }), true);
  assert.equal(attentionFailed({ ...home, tracked: home.lists.tracked }), false);
  assert.equal(recentRows(home.lists).length, 4);
  // The first-run starts are worked out from the same lists, not read again.
  assert.deepEqual(home.firstRunLists.models, life.models);
  assert.deepEqual(home.firstRunLists.alt, alt.models);
  assert.deepEqual(home.firstRunLists.datasets, summary.sections.datasets.datasets);
});

test("a part that failed spoils only the lists drawn from it", () => {
  const { changes, ...sections } = summary.sections;
  delete sections.datasets;
  const home = homeFromSummary({ ...summary, sections,
    errors: { changes: "Couldn't load what changed.", datasets: "Couldn't load this list." } });
  assert.equal(home.changes, null);
  assert.equal(home.lists.failed, true);
  assert.deepEqual(home.lists.datasets, []);
  assert.equal(home.lists.models.length, 2);
  assert.equal(cardFailed("recent-data", home.failedParts), true);
  assert.equal(cardFailed("recent-models", home.failedParts), false);
  assert.equal(cardFailed("recent", home.failedParts), true);
  // "Needs attention" says it couldn't load, never "Nothing needs you".
  assert.equal(attentionFailed({ ...home, tracked: home.lists.tracked }), true);
});

test("without Maintenance its pieces are never waited for", () => {
  const home = homeFromSummary({ ...summary, maintenance: false });
  assert.equal(home.access, false);
  assert.equal(home.maintenance, undefined);
  assert.equal(attentionReady({ ...home, tracked: home.lists.tracked }), true);
});

test("the request itself failing: every section says it couldn't load", () => {
  const home = homeFromSummary(null);
  assert.equal(home.lists.failed, true);
  assert.equal(home.changes, null);
  assert.equal(home.access, null);
  assert.equal(cardFailed("recent-models", home.failedParts), true);
  assert.equal(attentionFailed({ ...home, tracked: null }), true);
});

test("an account with the asset tree alone: its assets in Recent, its open failure reports in Needs attention", () => {
  // Home said "Nothing saved yet" and "Nothing needs you right now" with an asset and an open report saved.
  const report = { id: "fr1", name: "FR-1 · Diaphragm split", path: "/asset-register/explorer?report=fr1",
    position: "Dosing pump A", status: "corrective_action", actions: 2, overdue: 0, next_due: "2027-01-08", actions_due: "2027-01-08" };
  const home = homeFromSummary({ ...summary, maintenance: false, sections: { ...summary.sections,
    maintenance_overview: undefined, rcm_rollup: undefined, open_reports: [report],
    maintenance_recent: [{ kind: "asset", id: "p1", name: "Dosing skid", path: "/asset-register/explorer?root=p1",
      detail: null, at: "2026-12-22T00:00:00Z" }] } });
  assert.equal(home.access, false);
  const recent = recentRows({ maintenance: home.maintenanceRecent });
  assert.deepEqual(recent.map((r) => [r.kind, r.name, r.url]), [["Asset", "Dosing skid", "/asset-register/explorer?root=p1"]]);
  const [row] = attentionRows({ reports: home.openReports });
  assert.deepEqual([row.kind, row.name, row.url, row.tone], ["Failure report", report.name, report.path, null]);
  assert.equal(row.detail, "Dosing pump A · Corrective action · 2 actions still open, next due 8 Jan 2027");
  // Who has it and who reported it, when that's known; nobody yet, while it's only reported.
  const [given] = attentionRows({ reports: [{ ...report, with: "Robin Vale", reported_by: "Jo", reported_on: "2026-12-20" }] });
  assert.equal(given.detail, "Dosing pump A · Corrective action · with Robin Vale · 2 actions still open, next due 8 Jan 2027 · reported by Jo, 20 Dec 2026");
  assert.match(attentionRows({ reports: [{ ...report, status: "reported", actions: 0 }] })[0].detail, /Reported · with nobody yet/);
  // One waiting on the person reading: what they're asked first, with its own date.
  const [mine] = attentionRows({ reports: [{ ...report, mine: true, asked: "Why does it keep failing?", overdue: 1 }] });
  assert.ok(mine.mine);
  assert.equal(mine.detail, "For you: Why does it keep failing? · was due 8 Jan 2027\nDosing pump A · Corrective action");
  // An action past its date: in warning colours, above the rest.
  const late = attentionRows({ reports: [report, { ...report, id: "fr2", overdue: 1, actions_late: 1 }] });
  assert.deepEqual(late.map((r) => [r.key, r.tone]), [["report-fr2", "warning"], ["report-fr1", null]]);
  assert.equal(late[0].detail, "Dosing pump A · Corrective action · 2 actions still open, 1 overdue");
  // The hand-over's own date isn't one more action: each is said with its own, as on the report.
  const both = { ...report, with: "Lee Carter", with_due: { on: "2027-01-22", late: true }, overdue: 2, actions_all: 3, actions_late: 1, actions_due: "2027-01-20" };
  assert.equal(attentionRows({ reports: [both] })[0].detail, "Dosing pump A · Corrective action · with Lee Carter, was due 22 Jan 2027 · 2 of 3 actions still open, 1 overdue");
  // Every action done: the day to look whether it worked.
  assert.equal(attentionRows({ reports: [{ ...report, status: "verifying", actions: 0, actions_due: null, next_due: "2027-08-06", check: { due: "2027-08-06" } }] })[0].detail,
    "Dosing pump A · Verifying · check due 6 Aug 2027");
  // The reports couldn't be read: "Needs attention" says so, never "nothing".
  const failed = homeFromSummary({ ...summary, maintenance: false, errors: { open_reports: "x" } });
  assert.equal(attentionFailed({ changes: {}, tracked: [], access: false, reports: failed.openReports }), true);
  assert.equal(attentionFailed({ changes: {}, tracked: [], access: false, reports: [] }), false);
});
