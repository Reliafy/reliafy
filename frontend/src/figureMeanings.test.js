import { test } from "node:test";
import assert from "node:assert/strict";
import { lifeMeanings, repairableMeanings } from "./figureMeanings.js";

const terms = (list) => list.map(([t]) => t);

test("a Weibull's figures: its own names, B10, at least and the range", () => {
  assert.deepEqual(terms(lifeMeanings("weibull")), ["Shape β", "Scale η", "B10 life", "At least (90% one-sided)", "90% two-sided"]);
  assert.match(lifeMeanings("weibull")[0][1], /below 1 it falls, at 1 it stays the same, above 1 it rises/);
  assert.match(lifeMeanings("weibull")[1][1], /63% have failed/);
});

test("a distribution without its own lines keeps the shared ones; a typed-in model has no intervals", () => {
  assert.deepEqual(terms(lifeMeanings("expo_weibull")), ["B10 life", "At least (90% one-sided)", "90% two-sided"]);
  assert.deepEqual(terms(lifeMeanings("exponential", { intervals: false })), ["Failure rate λ", "B10 life"]);
});

test("a repairable model reads β against 1 only where β says that", () => {
  assert.ok(terms(repairableMeanings({ powerLaw: true })).includes("Shape β"));
  assert.ok(!terms(repairableMeanings()).includes("Shape β"));
});
