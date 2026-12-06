import { test } from "node:test";
import assert from "node:assert/strict";
import { answerFacts, checkLoads, requestBody } from "./stressStrength.js";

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

test("the figures carry the row form of their bounds and each model's unit", () => {
  const facts = answerFacts(ONE);
  assert.deepEqual(facts.map((f) => f.value), ["99.9725%", "0.0275%", "Bracket strength · kN", "Peak loads · kN"]);
  assert.equal(facts[0].bound, "≥ 99.892% · 90% one-sided");
  assert.equal(facts[1].bound, "≤ 0.108% · 90% one-sided");
  assert.equal(answerFacts({ ...ONE, bound: null })[0].bound, null);
});

// ---- A strength that changes with age (#1067) ----
import { ageAnswerFacts, ageRequestBody, checkAges, checkTarget, paramNames, startRows } from "./stressStrength.js";

const coupons = () => [
  { key: 0, age: "0", params: { mu: "48", sigma: "3.5" } },
  { key: 1, age: "5", params: { mu: "44.5", sigma: "3.8" } },
  { key: 2, age: "10", params: { mu: "40", sigma: "4.2" } },
];

test("the age table checks each age once and every parameter", () => {
  assert.deepEqual(paramNames("normal"), ["mu", "sigma"]);
  const ok = checkAges(coupons(), "normal");
  assert.equal(ok.ok, true);
  assert.deepEqual(ok.rows[1], { age: 5, distribution_id: "normal", params: [{ name: "mu", value: 44.5 }, { name: "sigma", value: 3.8 }] });
  assert.match(checkAges(coupons().slice(0, 1), "normal").message, /two ages or more/);
  const twice = coupons();
  twice[1].age = "0";
  assert.match(checkAges(twice, "normal").message, /once/);
  const blank = coupons();
  blank[2].params.sigma = "";
  assert.match(checkAges(blank, "normal").message, /every parameter of the strength at age 10/);
  assert.deepEqual(checkAges([{ age: "0", thisModel: true }, coupons()[2]], "normal").rows[0], { age: 0, this_model: true });
});

test("the target is a percentage: 1 means 1 in 100, never 'did you mean'", () => {
  assert.deepEqual(checkTarget("1"), { ok: true, value: 0.01 });
  assert.equal(checkTarget("0").ok, false);
  assert.equal(checkTarget("100").ok, false);
});

test("the request by age: the open model as the stress, or as the strength new with a stress picked", () => {
  const asStress = ageRequestBody({ role: "stress", rows: coupons(), distribution: "normal", target: "1", ageUnit: "years" });
  assert.equal(asStress.role, "stress");
  assert.equal(asStress.target_failure, 0.01);
  assert.equal(asStress.strength_by_age.length, 3);
  assert.equal(asStress.age_unit, "years");
  assert.equal("other_model_id" in asStress, false);
  const rows = startRows({ role: "strength", distribution: "normal" });
  assert.equal(rows[0].thisModel, true);
  rows[1] = { ...rows[1], age: "10", params: { mu: "40", sigma: "4.2" } };
  assert.equal(ageRequestBody({ role: "strength", rows, distribution: "normal" }), null); // no stress yet
  const asStrength = ageRequestBody({ role: "strength", other: { source: "saved", modelId: "m2" }, rows, distribution: "normal" });
  assert.equal(asStrength.other_model_id, "m2");
  assert.deepEqual(asStrength.strength_by_age[0], { age: 0, this_model: true });
});

test("the figures by age: each age's chance, then the age at the target", () => {
  const r = {
    n_loads: 1, age_unit: "years", target_failure: 0.01, target_age: 7.0312, target_where: "between",
    by_age: [{ age: 0, failure_probability: 0.0007125 }, { age: 5, failure_probability: 0.004297 },
      { age: 10, failure_probability: 0.02983 }],
    strength_by_age: [{ age: 0, name: "Normal (typed in)", unit: "kN" }, {}, {}],
    stress: { name: "Peak loads", unit: "kN" },
  };
  const facts = ageAnswerFacts(r);
  assert.equal(facts[0].label, "Fails at age 0 years");
  assert.equal(ageAnswerFacts({ ...r, n_loads: 1000 })[1].label, "Fails in 1,000 loads at age 5 years");
  assert.equal(facts[0].value, "0.0713%");
  assert.equal(facts[3].label, "Age at a 1% chance of failing");
  assert.equal(facts[3].value, "7.031 years");
  assert.equal(facts[4].value, "Normal (typed in) · kN, 3 ages");
  assert.equal(ageAnswerFacts({ ...r, target_where: "not_reached", target_age: null })[3].value, "Not reached by 10 years");
});
