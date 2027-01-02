import { test } from "node:test";
import assert from "node:assert/strict";
import { repairOrReplaceBody, repairOrReplaceMissing, repairOrReplaceStats, vsLowestWords } from "./repairOrReplace.js";

const F = { recurrent_scale: "100", recurrent_shape: "2", write_off_scale: "400", write_off_shape: "2",
  frailty_variance: "0.5", cost_repair: "1", cost_replace: "10", cost_failure: "2", unit: "Hours" };

test("Calculate waits for the model, the costs and the unit", () => {
  assert.equal(repairOrReplaceMissing(F), null);
  assert.match(repairOrReplaceMissing({ ...F, recurrent_shape: "" }), /repeat failures/);
  assert.match(repairOrReplaceMissing({ ...F, write_off_scale: "0" }), /write-offs/);
  assert.match(repairOrReplaceMissing({ ...F, frailty_variance: "" }), /frailty variance/);
  assert.match(repairOrReplaceMissing({ ...F, cost_replace: "" }), /replacement cost/);
  assert.match(repairOrReplaceMissing({ ...F, unit: " " }), /unit/);
});

test("the request keeps the numbers typed", () => {
  const b = repairOrReplaceBody({ ...F, frailty_power: "", max_failures: "40" });
  assert.equal(b.recurrent_scale, 100);
  assert.equal(b.max_failures, 40);
  assert.equal("frailty_power" in b, false);
  assert.equal(b.unit, "Hours");
});

test("the tiles: labelled numbers from RePyability's example", () => {
  const result = {
    unit: "Hours", lowest: { id: "replace_at_failure", cost_rate: 0.08987 },
    rules: [
      { id: "keep_repairing", label: "Keep repairing until written off", cost_rate: 0.13505, vs_lowest_pct: 50.26 },
      { id: "replace_at_age", label: "Replace at an age", cost_rate: 0.11077, age: 199.21, vs_lowest_pct: 23.25 },
      { id: "replace_at_failure", label: "Replace at a failure", cost_rate: 0.08987, failure_count: 4, vs_lowest_pct: 0 },
    ],
  };
  const s = repairOrReplaceStats(result, "$");
  assert.deepEqual(s.map((t) => t.value), ["Replace at a failure", "$0.08987 per hour", "199 hours", "4th failure"]);
  assert.equal(s[2].hint, "$0.1108 per hour");
  assert.equal(vsLowestWords(50.26), "costs 50% more");
  assert.equal(vsLowestWords(0), "lowest");
  assert.equal(vsLowestWords(2.345), "costs 2.3% more");
});
