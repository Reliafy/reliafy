import { test } from "node:test";
import assert from "node:assert/strict";
import { finishedName, finishedTiles, moreNeeded, shownText } from "./finishedTest.js";

test("what a test shows rounds down, so it never claims more than the evidence", () => {
  assert.equal(shownText(0.91689), "≥ 91.6%");
  assert.equal(shownText(0.99949), "≥ 99.949%");
  assert.equal(shownText(0.9), "≥ 90.0%");
});

test("a pass/fail test read back: the reliability shown, the estimate, the target", () => {
  const r = { finished: true, method: "attribute", units: 45, failures: 1, confidence: 0.9, reliability: 0.95,
    demonstrated_reliability: 0.91689, best_estimate: 44 / 45, confidence_in_target: 0.66498, met: false };
  assert.deepEqual(finishedTiles(r).map((t) => [t.label, t.value]), [
    ["Reliability shown (90% one-sided)", "≥ 91.6%"], ["Best estimate", "97.8%"],
    ["Confidence in the target", "66.4%"], ["Target at 90% confidence", "Not met"],
  ]);
  assert.equal(finishedTiles({ ...r, reliability: null, confidence_in_target: null, met: null }).length, 2);
  assert.equal(finishedName(r), "Test result: 1 of 45 failed");
});

test("a missed target says how much more testing would reach it", () => {
  assert.deepEqual(moreNeeded({ method: "attribute", more_needed: { units: 32, in_all: 77 } }),
    { label: "More units to reach it, none failing", value: "32 (77 in all)" });
  assert.equal(moreNeeded({ method: "mtbf", unit: "Hours", more_needed: { test_time: 1395.38, in_all: 3340.38 } }).value,
    "1,396 hours (3,341 hours in all)"); // rounded up, never short
  assert.equal(moreNeeded({ method: "attribute", met: true }), null);
});

test("an MTBF test read back, with no failures: a bound but no estimate", () => {
  const r = { finished: true, method: "mtbf", unit: "hours", total_test_time: 2303, failures: 0, confidence: 0.9, mtbf: 1000,
    demonstrated_mtbf: 1000.18, best_estimate: null, confidence_in_target: 0.90003, met: true };
  assert.deepEqual(finishedTiles(r).map((t) => t.value), ["≥ 1,000 hours", "—", "90.0%", "Met"]);
  // Total time ÷ failures, to four figures: 1,945 hours with one failure isn't "1,950".
  assert.equal(finishedTiles({ ...r, total_test_time: 1945, failures: 1, best_estimate: 1945 })[1].value, "1,945 hours");
  assert.equal(finishedName({ ...r, failures: 1 }), "Test result: 1 failure in 2,303 hours");
});
