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
    bound: "≤ 99.63% · 90% one-sided" });
  assert.equal(lines[1].value, "1.16%");
  assert.equal(lines[1].bound, "≥ 0.371% · 90% one-sided");
  assert.equal(lines[2].value, "4.457");
  const med = lines.find((l) => l.label.startsWith("Median"));
  assert.equal(med.value, "159.9 hours");
  assert.equal(med.bound, "≥ 129 hours · 90% one-sided");
});

test("a model with no fit uncertainty gives no bound", () => {
  const lines = nextFailureLines({ ...RES, within: [{ ...RES.within[0], prob_failure_upper: null }], quantiles: [] }, "");
  assert.equal(lines[0].bound, null);
  assert.equal(lines[0].label, "Chance of a failure in the next 1,000");
});

// Goel-Okumoto a = 30, b = 0.01 at 400: Λ(∞) − Λ(400) = 30·e^−4 = 0.549, so
// a 57.7% chance of no further failure and the mean is infinite.
test("a model whose failures level off: the mean is not finite, the chance of none after is shown", () => {
  const res = {
    age: 400, level: 0.9, mean_time_to_next_failure: null, mean_finite: false,
    prob_no_further_failure: 0.5772561558761805, prob_no_further_failure_lower: 0.4607,
    within: [{ time_ahead: 100, prob_failure: 0.2, expected_failures: 0.22 }],
    quantiles: [{ q: 0.1, reached: true, time_ahead: 21.29, time_ahead_lower: null },
                { q: 0.5, reached: false, time_ahead: null, time_ahead_lower: null }],
  };
  const lines = nextFailureLines(res, "hours");
  const by = (label) => lines.find((l) => l.label === label);
  assert.equal(by("Mean time to the next failure").value, "not finite");
  assert.equal(by("Chance of no further failure").value, "57.7%");
  assert.equal(by("Chance of no further failure").bound, "≥ 46.1% · 90% one-sided");
  assert.equal(by("Median time to the next failure").value, "not reached");
  assert.equal(by("1-in-10 chance of a failure by").value, "21.29 hours");
  assert.ok(lines.every((l) => !/NaN|Infinity/.test(l.value)));
});

test("an unbounded model keeps its finite mean and shows no chance of none after", () => {
  const lines = nextFailureLines({ ...RES, mean_finite: true, prob_no_further_failure: 0 }, "hours");
  assert.equal(lines.find((l) => l.label === "Mean time to the next failure").value, "228.4 hours");
  assert.equal(lines.find((l) => l.label === "Chance of no further failure"), undefined);
});
