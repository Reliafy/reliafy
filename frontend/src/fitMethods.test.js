import test from "node:test";
import assert from "node:assert/strict";
import { fitAsks, fitMethodOf, otherMethodLink, plotCaption, pointsName } from "./fitMethods.js";

const FIT = {
  kind: "distribution", distribution: "Weibull", distribution_id: "weibull", unit: "Hours",
  params: [{ name: "alpha", value: 1238.63 }, { name: "beta", value: 1.4527 }],
  plot: { empirical: { method: "Nelson-Aalen" } },
  life: { confidence: 0.9, b_lives: [{ label: "B10", value: 263.12, lower: 160.4 }] },
};
const HAND = { ...FIT, options: { how: "MPP", heuristic: "Median" }, plot: { empirical: { method: "Median" } },
  params: [{ name: "alpha", value: 1336.14 }, { name: "beta", value: 1.238188 }],
  life: { b_lives: [{ label: "B10", value: 216.98, lower: null }] } };

test("a saved plot carries its parameters, B10 life, data, method and where the points sit", () => {
  assert.deepEqual(plotCaption(FIT, { data: "15 failed, 5 running" }), [
    "Weibull · Scale η (hours) 1,239 · Shape β 1.453 · B10 life 263.1 hours (≥ 160 · 90% one-sided)",
    "15 failed, 5 running · Maximum likelihood · points: Nelson-Aalen",
  ]);
  assert.deepEqual(plotCaption(HAND, { data: "15 failed, 5 running" }), [
    "Weibull · Scale η (hours) 1,336 · Shape β 1.238 · B10 life 217 hours",
    "15 failed, 5 running · Probability plot · points: Median ranks (Benard)",
  ]);
});

test("the caption leaves out what a fit doesn't have", () => {
  // A mixture's parameters are a table of their own; a plot saved before it named its points says nothing of them.
  const mix = { ...FIT, mixture: 2, distribution: "Weibull mixture (2)", plot: {}, life: null };
  assert.deepEqual(plotCaption(mix), ["Weibull mixture (2)", "Maximum likelihood"]);
  assert.equal(pointsName({}), null);
});

test("each method links to the other on the same data, and the address reads back", () => {
  const byHand = otherMethodLink(FIT, "d1");
  assert.equal(byHand.label, "Fit by probability plot");
  assert.deepEqual(fitAsks(byHand.to.split("?")[1]), { distribution: "weibull", options: { how: "MPP", heuristic: "Median" } });
  const byMle = otherMethodLink(HAND, "d1");
  assert.equal(byMle.label, "Fit by maximum likelihood");
  assert.deepEqual(fitAsks(byMle.to.split("?")[1]), { distribution: "weibull", options: null });
});

test("no link without the data, nor for a fit with settings the other wouldn't have", () => {
  assert.equal(otherMethodLink(FIT, null), null);
  assert.equal(otherMethodLink({ ...FIT, options: { offset: true } }, "d1"), null);
  assert.equal(otherMethodLink({ ...FIT, mixture: 2 }, "d1"), null);
});

test("no fit method for a model that wasn't fitted, and an unknown one in an address is ignored", () => {
  assert.equal(fitMethodOf({ ...FIT, params_only: true }), null);
  assert.equal(fitMethodOf({ ...FIT, method: "bayesian_update" }), null);
  assert.equal(fitMethodOf({ kind: "regression" }), null);
  assert.deepEqual(fitAsks("how=guess&dist=nonsense"), { distribution: null, options: null });
});
