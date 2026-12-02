import { test } from "node:test";
import assert from "node:assert/strict";
import { factBound, modelAnswer, modelDistId, modelFacts, paramRowLabel } from "./explorerModelSide.js";

const weibull = {
  kind: "Weibull", unit: "Hours", ci_level: 0.9,
  numbers: [
    { id: "char_life", label: "Characteristic life", value: 1440, lower: 1260, upper: 1630, unit: "Hours", bound: "" },
    { id: "shape", label: "Shape", value: 2.5, lower: 1.96, upper: 3.17, unit: "", bound: "" },
  ],
};

test("a Weibull's facts: Shape β and Scale η with its unit, each over the Panel's bound", () => {
  const facts = modelFacts(weibull);
  assert.deepEqual(facts.map((f) => f.label), ["Shape β", "Scale η"]);
  assert.equal(facts[0].value, "2.5");
  assert.equal(facts[0].bound, "1.96–3.17 · 90% two-sided");
  assert.equal(facts[1].value, "1,440 hours");
  assert.equal(facts[1].bound, "1,260–1,630 hours · 90% two-sided");
});

test("the answer is one sentence, and says the shape only as far as its interval does", () => {
  assert.equal(modelAnswer(weibull), "About 63% have failed by 1,440 hours; the failure rate rises with age (β above 1).");
  const flat = { ...weibull, numbers: [weibull.numbers[0], { ...weibull.numbers[1], value: 1.1, lower: 0.8, upper: 1.5 }] };
  assert.match(modelAnswer(flat), /interval includes 1/);
  assert.equal(modelAnswer({ numbers: [] }, "MTBF 900 hours"), "MTBF 900 hours");
});

test("a Bayesian update's bounds are credible, never two-sided", () => {
  const n = { value: 2, lower: 1.5, upper: 2.6, bound: "credible" };
  assert.equal(factBound(n, { credible: true, credible_level: 0.9 }), "1.5–2.6 · 90% two-sided credible");
});

test("parameter labels by meaning, never alpha or beta", () => {
  assert.equal(modelDistId(weibull), "weibull");
  assert.equal(modelDistId({ kind: "Log-logistic" }), "loglogistic");
  assert.equal(modelDistId({ kind: "Weibull (Bayesian)" }), "weibull");
  assert.equal(paramRowLabel("weibull", { name: "alpha" }, "Hours"), "Scale η (hours)");
  assert.equal(paramRowLabel("weibull", { name: "beta", label: "Wear" }), "Wear: Shape β");
});
