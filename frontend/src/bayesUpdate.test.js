import { test } from "node:test";
import assert from "node:assert/strict";
import { TRUST_CHOICES, baselineOf, priorEntryError, trustMeans } from "./bayesUpdate.js";

test("the trust choices and their widths", () => {
  assert.deepEqual(TRUST_CHOICES.map((t) => t.value), ["close", "guide", "start"]);
  assert.deepEqual(TRUST_CHOICES.map((t) => t.within), [0.1, 0.3, 0.6]);
});

test("each trust choice says what it weighs before the fit", () => {
  assert.equal(trustMeans("guide", "params", "exponential"), "The rate within about 30%: weighs as much as about 39 failures.");
  assert.equal(trustMeans("start", "params", "exponential"), "The rate within about 60%: weighs as much as about 12 failures.");
  assert.equal(trustMeans("guide", "params", "weibull"), "Each number within about 30%.");
  assert.equal(trustMeans("start", "model", "weibull"), "Counts as a fifth of its own evidence.");
  assert.equal(trustMeans("guide", "library", "weibull"), null); // the record's own range is the prior
});

test("the prior from each way of giving it", () => {
  assert.equal(baselineOf({ kind: "class" }), null);
  assert.equal(baselineOf({ kind: "model" }), null);
  assert.deepEqual(baselineOf({ kind: "model", modelId: "m1" }), { model_id: "m1" });
  assert.equal(baselineOf({ kind: "params", distribution: "weibull", params: { alpha: "3000" } }), null);
  assert.deepEqual(baselineOf({ kind: "params", distribution: "weibull", unit: "hours", params: { alpha: "3000", beta: "2" } }),
    { distribution: "weibull", unit: "hours", params: [{ name: "alpha", value: 3000 }, { name: "beta", value: 2 }] });
  // A datasheet's rate, quoted per hour, for data in days.
  const quoted = baselineOf({ kind: "params", distribution: "exponential", unit: "days", params: { failure_rate: "3e-6 per hour" } });
  assert.ok(Math.abs(quoted.params[0].value - 7.2e-5) < 1e-12);
  assert.equal(priorEntryError("failure_rate", "three", "days"), "Type a number (like 0.000085), or one with its unit (like 85 per million hours).");
  assert.equal(baselineOf({ kind: "b10", b10: { value: 5000, low: 6000, high: 8000 } }), null);
  // No shape given: none sent (the server assumes a wide one and says so).
  assert.equal(baselineOf({ kind: "b10", unit: "hours", b10: { value: "5000", low: "3000", high: "8000" }, shape: {} }).shape, undefined);
  assert.deepEqual(baselineOf({ kind: "b10", unit: "hours", b10: { value: "5000", low: "3000", high: "8000" },
                                shape: { low: "1.5", high: "2.5" } }).shape, { low: 1.5, high: 2.5 });
});
