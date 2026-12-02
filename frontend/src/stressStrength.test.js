import { test } from "node:test";
import assert from "node:assert/strict";
import { answerFacts, answerSentence, checkLoads, requestBody } from "./stressStrength.js";

const ONE = {
  n_loads: 1, reliability: 0.99972491, failure_probability: 0.00027509, unit: "kN",
  bound: { reliability_lower: 0.998917, failure_upper: 0.001085, level: 0.9, side: "one-sided" },
  strength: { name: "Bracket strength", unit: "kN" }, stress: { name: "Peak loads", unit: "kN" },
};

test("loads are a whole number from 1 to a million", () => {
  assert.deepEqual(checkLoads("1,000"), { ok: true, value: 1000 });
  assert.equal(checkLoads("").ok, false);
  assert.equal(checkLoads("0").ok, false);
  assert.equal(checkLoads("2.5").ok, false);
  assert.match(checkLoads("2000000").message, /from 1 to 1,000,000/);
});

test("the request names the other side as a saved model or typed parameters", () => {
  assert.deepEqual(requestBody({ role: "strength", other: { source: "saved", modelId: "m2" }, loads: "1000" }),
    { role: "strength", other_model_id: "m2", n_loads: 1000 });
  const typed = { source: "params", distribution_id: "lognormal", params: [{ name: "mu", value: 3.3 }, { name: "sigma", value: 0.15 }] };
  assert.deepEqual(requestBody({ role: "stress", other: typed, loads: "1" }),
    { role: "stress", other: { distribution_id: "lognormal", params: typed.params }, n_loads: 1 });
  assert.equal(requestBody({ other: null }), null);
  assert.equal(requestBody({ other: { source: "saved", modelId: "m2" }, loads: "x" }), null);
});

test("the answer says the chance of surviving first, with its one-sided bound, then the odds of failing", () => {
  assert.equal(answerSentence(ONE),
    "A part survives one load with a chance of 99.9725% (at least 99.892%, 90% one-sided). It fails at about 1 in 3,640 loads.");
  const many = { ...ONE, n_loads: 1000, reliability: 0.81446, failure_probability: 0.18554, bound: null };
  assert.equal(answerSentence(many), "A part survives 1,000 loads in a row with a chance of 81.4%. 18.6% of parts fail by then.");
});

test("the figures carry the row form of their bounds and each model's unit", () => {
  const facts = answerFacts(ONE);
  assert.deepEqual(facts.map((f) => f.value), ["99.9725%", "0.0275%", "Bracket strength · kN", "Peak loads · kN"]);
  assert.equal(facts[0].bound, "≥ 99.892% · 90% one-sided");
  assert.equal(facts[1].bound, "≤ 0.108% · 90% one-sided");
  assert.equal(answerFacts({ ...ONE, bound: null })[0].bound, null);
});
