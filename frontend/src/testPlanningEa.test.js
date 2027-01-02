import { test } from "node:test";
import assert from "node:assert/strict";
import { activationEnergy, arrheniusA, BOLTZMANN_EV } from "./testPlanning.js";

test("Arrhenius a comes from Ea in eV: a = Ea / k", () => {
  assert.ok(Math.abs(Number(arrheniusA("0.7")) - 8123.1) < 0.1); // 0.7 / 8.617e-5
  assert.equal(arrheniusA(""), "");
  assert.equal(arrheniusA("abc"), "");
  assert.equal(activationEnergy("6694"), String(Number((6694 * BOLTZMANN_EV).toPrecision(4)))); // 0.5769 eV
  assert.equal(activationEnergy(arrheniusA("0.7")), "0.7");
  assert.equal(activationEnergy(""), "");
});
