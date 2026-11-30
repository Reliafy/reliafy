import { test } from "node:test";
import assert from "node:assert/strict";
import { chanceText, nextFailureLines } from "./recurrentNextFailure.js";

// The compressor fleet (Crow-AMSAA, β 1.546), C-01 at 8,000 h, the next
// 1,000 h: Λ(9000) − Λ(8000) = 4.4568, so P(none) = exp(−4.4568) = 1.16%.
const RES = {
  age: 8000, level: 0.9, mean_time_to_next_failure: 228.43,
  within: [{ time_ahead: 1000, prob_failure: 0.98840059, expected_failures: 4.4568, prob_failure_upper: 0.99629 }],
  quantiles: [{ q: 0.1, time_ahead: 24.41, time_ahead_lower: 19.69 }, { q: 0.5, time_ahead: 159.87, time_ahead_lower: 128.75 },
              { q: 0.9, time_ahead: 524.7, time_ahead_lower: 422.0 }],
};

test("chances read with enough figures near 0 and 100%", () => {
  assert.equal(chanceText(0.0116), "1.16%");
  assert.equal(chanceText(0.98840059), "98.8%");
  assert.equal(chanceText(0.99629), "99.63%");
  assert.equal(chanceText(null), "—");
});

test("the card's lines: the chance with its one-sided upper bound, none, and the time to it", () => {
  const lines = nextFailureLines(RES, "hours");
  assert.deepEqual(lines[0], { label: "Chance of a failure in the next 1,000 hours", value: "98.8%",
    bound: "at most 99.63% (90% one-sided)" });
  assert.equal(lines[1].value, "1.16%");
  assert.equal(lines[1].bound, "at least 0.371% (90% one-sided)");
  assert.equal(lines[2].value, "4.457");
  const med = lines.find((l) => l.label.startsWith("Median"));
  assert.equal(med.value, "159.9 hours");
  assert.equal(med.bound, "at least 129 hours (90% one-sided)");
});

test("a model with no fit uncertainty gives no bound", () => {
  const lines = nextFailureLines({ ...RES, within: [{ ...RES.within[0], prob_failure_upper: null }], quantiles: [] }, "");
  assert.equal(lines[0].bound, null);
  assert.equal(lines[0].label, "Chance of a failure in the next 1,000");
});
