import { test } from "node:test";
import assert from "node:assert/strict";
import { comparisonForm, demoForm, samePlan, savedPlanLink, sequentialForm } from "./savedPlans.js";

test("an answer belongs to its form until an input really changes", () => {
  const sent = { method: "attribute", reliability: 0.95, failures: 0, unit: "cycles", shape: null };
  assert.ok(samePlan(sent, { unit: "cycles", failures: 0, reliability: 0.95, method: "attribute" }));
  assert.ok(samePlan({ ...sent, finished: false }, sent));
  assert.ok(!samePlan(sent, { ...sent, failures: 1 }));
  assert.ok(!samePlan(sent, { ...sent, reliability: null })); // cleared, or not a percentage yet
});

test("a saved demonstration plan comes back as the form had it", () => {
  const f = demoForm({ method: "attribute", reliability: 0.95, confidence: 0.9, mission_time: 5000, failures: 0,
    test_multiple: 1.5, shape: 2, unit: "cycles" });
  assert.deepEqual([f.reading, f.solveFor, f.reliability, f.confidence, f.missionTime, f.multiple, f.shape, f.units],
    [false, "units", "95", "90", "5000", "1.5", "2", ""]);
  assert.equal(demoForm({ method: "attribute", units: 20, shape: 2 }).solveFor, "test_time");
  const b = demoForm({ b_life: 10, mission_time: 1000, shape: 1.8, shape_model: "Bearings", shape_interval: [1.2, 2.5] });
  assert.deepEqual([b.target, b.bLife, b.beta], ["b_life", "10", { name: "Bearings", estimate: 1.8, lower: 1.2, upper: 2.5 }]);
  const m = demoForm({ method: "mtbf", mtbf: 500, failures: 2, failure_terminated: true, design_mtbf: 1500 });
  assert.deepEqual([m.method, m.mtbf, m.design, m.stopAt, m.units], ["mtbf", "500", "1500", "failure", ""]);
});

test("a finished test's reading comes back as a reading", () => {
  const f = demoForm({ finished: true, method: "attribute", units: 45, failures: 1, confidence: 0.9 });
  assert.deepEqual([f.reading, f.solveFor, f.units, f.failures, f.reliability], [true, "units", "45", "1", ""]);
  assert.equal(demoForm({ finished: true, method: "mtbf", test_time: 1945, failures: 0 }).failures, "0");
});

test("sequential and comparison plans come back too", () => {
  assert.deepEqual(sequentialForm({ method: "mtbf", mtbf: 500, good_mtbf: 1500, confidence: 0.9, producer_risk: 0.1,
    unit: "hours", failures_seen: 2, time_seen: 1200 }),
  { method: "mtbf", confidence: "90", producerRisk: "10", failuresSeen: "2", seen: "1200", target: "500", good: "1500", unit: "hours" });
  assert.equal(sequentialForm({ method: "attribute", reliability: 0.9, good_reliability: 0.97 }).rGood, "97");
  const c = comparisonForm({ kind: "logrank", solve_for: "power", hazard_ratio: 0.6, event_probability: 0.5,
    units_per_group: 100, confidence: 0.9, one_sided: true });
  assert.deepEqual([c.kind, c.lrSolve, c.hrDrop, c.eventPct, c.perGroup, c.oneSided, "power" in c],
    ["logrank", "power", "40", "50", "100", true, false]);
  assert.equal(comparisonForm({ kind: "rate_ratio", solve_for: "exposure", rate_ratio: 0.5, power: 0.8 }).drop, "50");
});

test("a saved plan's link opens the tab it was made on", () => {
  assert.equal(savedPlanLink("demonstration_test", "a1"), "/strategy/test-planning?saved=a1");
  assert.equal(savedPlanLink("comparison_test", "a1"), "/strategy/test-planning/comparison?saved=a1");
  assert.equal(savedPlanLink("optimal_replacement", "a1"), null);
});
