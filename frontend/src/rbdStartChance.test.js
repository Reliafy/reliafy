import test from "node:test";
import assert from "node:assert/strict";
import { startChanceValue, startPctError } from "./rbdStartChance.js";

test("a start chance is a percentage from 0 to 100, blank meaning it always starts", () => {
  assert.equal(startPctError(""), null);
  assert.equal(startPctError("98"), null);
  assert.equal(startPctError("0"), null);
  assert.match(startPctError("101"), /0 to 100/);
  assert.match(startPctError("abc"), /0 to 100/);
});

test("it is stored as a fraction, cleared when blank or 100%", () => {
  assert.equal(startChanceValue("98"), 0.98);
  assert.equal(startChanceValue("0"), 0);
  assert.equal(startChanceValue(""), null);
  assert.equal(startChanceValue("100"), null);
  assert.equal(startChanceValue("150"), null);
});
