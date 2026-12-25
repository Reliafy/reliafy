// The calculator's builders: what is sent as the blocks' state now, which blocks can take one, and
// the horizon's presets and words.
import test from "node:test";
import assert from "node:assert/strict";
import { autoWindowText, covNodesOf, currentStatePayload, exactAt, isShown, reportTimeText, shownOn, unsharedTimeText, presetAt, stateBlocksOf, windowLabelOf, WINDOW_PRESETS, presetChip } from "./calcInputs.js";

const life = { kind: "life", distribution: "Weibull" };
const node = (id, data = {}, type = "component") => ({ id, type, data: { label: id.toUpperCase(), ...data } });

test("the state now is sent only when asked for, and only for blocks that were set", () => {
  const stateBlocks = [{ id: "a" }, { id: "b" }, { id: "c", wear: { unit: "mm", limit: 5 } }, { id: "d", jointNow: true }, { id: "e" }];
  const blockStates = {
    a: { mode: "age", value: "120" }, b: { mode: "down", value: "" }, c: { mode: "level", value: "2" },
    d: { mode: "joint", joint: { modelId: "m1" } }, e: { mode: "new", value: "9" },
  };
  assert.equal(currentStatePayload({ asOf: false, stateBlocks, blockStates, repairable: true }), null);
  assert.deepEqual(currentStatePayload({ asOf: true, stateBlocks, blockStates, repairable: true }), {
    a: { age: 120 }, b: { down: true, since: 0 }, c: { level: 2 }, d: { joint: { modelId: "m1" } },
  });
  // Non-repairable: a block that is out has failed for good.
  assert.deepEqual(currentStatePayload({ asOf: true, stateBlocks, blockStates: { b: { mode: "failed", value: "3" } }, repairable: false }),
    { b: { failed: true } });
  // Every block left New (or an age of 0): nothing to send.
  assert.equal(currentStatePayload({ asOf: true, stateBlocks, blockStates: { a: { mode: "age", value: "0" } }, repairable: false }), null);
});

test("blocks that can take a state now: components, not pinned, not condition-based or per-demand", () => {
  const nodes = [
    node("input", {}, "input"), node("a", { model: life }), node("b", { model: life, state: "failed" }),
    node("c", { model: { kind: "joint" } }), node("d", { model: { kind: "per_demand" } }),
    node("e", { model: { kind: "wear", level_unit: "mm", threshold: 4 } }),
  ];
  const blocks = stateBlocksOf(nodes, "Hours", true);
  assert.deepEqual(blocks.map((b) => b.id), ["a", "e"]);
  assert.deepEqual(blocks[0], { id: "a", label: "A", own: null, wear: null, jointNow: true });
  assert.deepEqual(blocks[1].wear, { unit: "mm", limit: 4 });
  assert.equal(blocks[1].jointNow, false);
  assert.equal(stateBlocksOf(nodes, "Hours", false)[0].jointNow, false);
  assert.deepEqual(stateBlocksOf(undefined, "Hours", false), []);
});

test("covariate blocks are the regression models with covariates", () => {
  const covariates = [{ name: "temp", default: 40 }];
  const nodes = [node("a", { model: life }), node("b", { model: { kind: "regression", covariates, model_id: "m9" }, covariate_schedules: { temp: [] } }),
                 node("c", { model: { kind: "regression", covariates: [] } })];
  assert.deepEqual(covNodesOf(nodes), [{ id: "b", label: "B", covariates, modelId: "m9", schedules: { temp: [] } }]);
  assert.deepEqual(covNodesOf(null), []);
});

test("the horizon's presets and words", () => {
  assert.deepEqual(WINDOW_PRESETS.map((w) => [w.id, w.hours]), [["month", 730], ["year", 8760], ["5y", 43800]]);
  assert.equal(presetAt(8760, 1).id, "year");
  assert.equal(presetAt(365, 24).id, "year");
  assert.equal(presetAt(200, 1), undefined);
  assert.equal(presetAt(8760, null), null);
  assert.equal(windowLabelOf(null, 1, "Hours"), null);
  assert.equal(windowLabelOf(730, 1, "Hours"), "1 month");
  assert.equal(windowLabelOf(200, 1, ""), "200");
  assert.match(windowLabelOf(200, 1, "Hours"), /^200 /);
  assert.equal(windowLabelOf(1, 1, "Hours"), "1 hour");
  // The automatic window, in years, only while the horizon is automatic.
  const result = { kind: "repairable", exact: { window: 17520 } };
  assert.equal(autoWindowText(result, 1, true), "≈ 2 years");
  assert.equal(autoWindowText({ kind: "repairable", t_simulation: 8760 }, 1, true), "≈ 1 year");
  assert.equal(autoWindowText(result, 1, false), null);
  assert.equal(autoWindowText(result, null, true), null);
  assert.equal(autoWindowText({ kind: "series" }, 1, true), null);
});

test("the answer at t is the grid's own value there, never read between two points (NEW-J19)", () => {
  const x = [0, 500, 1000, 42260];
  const y = [1, 0.99, 0.966666, 0.1];
  assert.equal(exactAt(x, y, 1000), 0.966666);
  // A time between two points (typed since the result was worked out) has no stated answer.
  assert.equal(exactAt(x, y, 750), null);
  assert.equal(exactAt(x, y, null), null);
  assert.equal(exactAt(x, [1, null, 0.9, 0.1], 500), null);
});

test("the time shared pages and reports show a diagram at, and who kept it (MGR-J11)", () => {
  assert.equal(reportTimeText({ evaluate_at: 2000, set_by: "Dana", set_at: "2026-12-12" }, "Hours", (d) => `on-${d}`),
    "Shared pages and reports show this diagram at 2,000 hours (kept by Dana on on-2026-12-12).");
  assert.equal(reportTimeText({ evaluate_at: 4000 }, "Hours"), "Shared pages and reports show this diagram at 4,000 hours.");
  assert.match(reportTimeText({ evaluate_at: null }, "Hours"), /lead with this diagram's lives: no time is kept/);
  assert.match(reportTimeText({ evaluate_at: null }, "Years", undefined, true), /about 90% likely to be connected/);
});

test("a diagram nobody has been sent says what sharing it would show, not what somebody sees now", () => {
  assert.equal(unsharedTimeText({ evaluate_at: 2000, set_by: "Dana", set_at: "2026-12-12" }, "Hours"),
    "If you share this diagram or put it in a report, it shows at 2,000 hours (kept by Dana on 2026-12-12).");
  assert.match(unsharedTimeText({ evaluate_at: null }, "Hours"), /it leads with its lives: no time is kept/);
});

test("a horizon preset says its length in the diagram's own unit", () => {
  const chips = (hpu, unit) => WINDOW_PRESETS.map((w) => presetChip(w, hpu, unit));
  assert.deepEqual(chips(1, "hours"), ["1 month (730 h)", "1 year (8,760 h)", "5 years (43,800 h)"]);
  assert.deepEqual(chips(24, "days"), ["1 month (30.4 days)", "1 year (365 days)", "5 years (1,825 days)"]);
  assert.deepEqual(chips(8760, "years").slice(1), ["1 year", "5 years"]);
});

test("where a diagram is already being read: its links and the reports it's in", () => {
  assert.equal(shownOn({ links: 1, reports: 2 }), "1 public link and 2 reports");
  assert.equal(shownOn({ links: 0, reports: 1 }), "1 report");
  assert.equal(isShown({ evaluate_at: 2000, shared: { links: 0, reports: 1 } }), true);
  assert.equal(isShown({ evaluate_at: 2000, shared: { links: 0, reports: 0 } }), false);
  assert.equal(isShown(null), false);
});
