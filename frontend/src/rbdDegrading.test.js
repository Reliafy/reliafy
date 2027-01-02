import test from "node:test";
import assert from "node:assert/strict";
import { degradingFrom, isDegrading, stageRows, stagesSummary } from "./rbdDegrading.js";

const W = { distribution_id: "weibull", params: [{ name: "alpha", value: 1000 }, { name: "beta", value: 2 }] };
const E = { distribution_id: "exponential", params: [{ name: "failure_rate", value: 0.002 }] };

test("a new block starts with two stages, 100 then 50", () => {
  assert.deepEqual(stageRows(null), [{ capacity: "100", model: null }, { capacity: "50", model: null }]);
});

test("stages round-trip and are checked", () => {
  const model = { kind: "degrading", stages: [{ capacity: 100, model: W }, { capacity: 50, model: E }] };
  assert.equal(isDegrading(model), true);
  const rows = stageRows(model);
  assert.deepEqual(degradingFrom(rows), { value: model, error: null });
  assert.match(degradingFrom([{ capacity: "0", model: W }]).error, /Stage 1: its capacity must be a positive/);
  assert.match(degradingFrom([{ capacity: "100", model: W }, { capacity: "50", model: null }]).error, /Stage 2: give how long/);
  assert.match(degradingFrom([]).error, /at least one/);
  assert.match(degradingFrom(Array(7).fill({ capacity: "1", model: W })).error, /At most 6/);
  assert.equal(stagesSummary(model), "2 stages: 100 → 50");
  assert.equal(stagesSummary(W), "");
});
