import { test } from "node:test";
import assert from "node:assert/strict";
import { enteredNotes, paramsMissing } from "./enteredSource.js";

test("where a typed-in model's numbers come from, as saved (#1013)", () => {
  assert.equal(enteredNotes("Supplier's figure", "DS-200 rev C"), "Supplier's figure: DS-200 rev C");
  assert.equal(enteredNotes("Handbook", " "), "Handbook");
  assert.equal(enteredNotes("", ""), "");
});

test("why Save is off says what's missing (#1013)", () => {
  const exp = [["failure_rate", "Failure rate"]];
  assert.equal(paramsMissing("exponential", exp, {}, "mtbf", "hours"), "Give the MTBF in hours (a number above 0) to save.");
  assert.equal(paramsMissing("exponential", exp, { failure_rate: "5000" }, "mtbf", "hours"), "");
  assert.equal(paramsMissing("exponential", exp, { failure_rate: "0" }, "rate"), "Give the failure rate (a number above 0) to save.");
  const wb = [["alpha", "Scale η"], ["beta", "Shape β"]];
  assert.equal(paramsMissing("weibull", wb, { alpha: "7000" }), "Give the shape β (a number above 0) to save.");
  assert.equal(paramsMissing("weibull", wb, {}), "Give the scale η and shape β (numbers above 0) to save.");
  assert.equal(paramsMissing("lognormal", [["mu", "μ"], ["sigma", "σ"]], { mu: "-1", sigma: "0.5" }), "");
});
