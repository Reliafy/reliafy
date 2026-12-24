import test from "node:test";
import assert from "node:assert/strict";
import { fewFailures, oneFailureFit } from "./fewFailures.js";

test("one failure or none: said with the counts, whatever way the failure was entered", () => {
  const one = fewFailures({ failed: 1, running: 45, left: 0, interval: 0 });
  assert.deepEqual([one.failures, one.total], [1, 46]);
  assert.match(one.words, /^One failure among 46: most distributions need two\./);
  // Found failed at its first inspection: a failure all the same.
  assert.deepEqual(fewFailures({ failed: 0, running: 45, left: 1, interval: 0 }).failures, 1);
  assert.match(fewFailures({ failed: 0, running: 12 }).words, /^No failure among 12:/);
  assert.match(one.words, /A prior adds a life you already have\. If each one is a check or a demand, the counts give the chance per check/);
  // Data that can't take a prior isn't told to use one.
  assert.doesNotMatch(fewFailures({ failed: 1, running: 45 }, { prior: false }).words, /prior/);
});

test("two failures, a single unit or no counts: nothing is said", () => {
  assert.equal(fewFailures({ failed: 2, running: 45 }), null);
  assert.equal(fewFailures({ failed: 1, running: 0 }), null);
  assert.equal(fewFailures({ failed: 1, running: 20, interval: 3 }), null);
  assert.equal(fewFailures(null), null);
});

test("the result of a plain fit made from one failure says so above its numbers", () => {
  const weibull = { kind: "distribution", params: [{ name: "alpha", value: 275807 }, { name: "beta", value: 0.997 }],
    split: { failed: 0, running: 45, other: 1 } };
  const one = oneFailureFit(weibull);
  assert.deepEqual([one.failures, one.total], [1, 46]);
  assert.equal(one.title, "One failure among 46: most distributions need two.");
  // The page's own counts come before the ones saved with the fit.
  assert.equal(oneFailureFit(weibull, { failed: 5, running: 45, other: 1 }), null);
  // A constant rate can come from one failure; a prior brings its own life; no finite estimate says its own.
  assert.equal(oneFailureFit({ ...weibull, params: [{ name: "failure_rate", value: 3.6e-6 }] }), null);
  assert.equal(oneFailureFit({ ...weibull, method: "bayesian_update" }), null);
  assert.equal(oneFailureFit({ ...weibull, no_finite_maximum: { message: "…" } }), null);
  assert.equal(oneFailureFit({ ...weibull, params_only: true }), null);
  assert.equal(oneFailureFit({ ...weibull, kind: "regression" }), null);
  assert.equal(oneFailureFit({ ...weibull, split: null }), null);
});
