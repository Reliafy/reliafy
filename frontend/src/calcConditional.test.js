import { test } from "node:test";
import assert from "node:assert/strict";
import { conditionalOn, reliabilityBoundFor } from "./calcConditional.js";

test("a chance of failing's upper bound is the reliability's lower bound", () => {
  assert.equal(reliabilityBoundFor("sf", "lower"), "lower");
  assert.equal(reliabilityBoundFor("ff", "upper"), "lower");
  assert.equal(reliabilityBoundFor("Hf", "upper"), "lower");
  assert.equal(reliabilityBoundFor("ff", "two-sided"), "two-sided");
});

test("the server's bound on R(t | s) read on F and H", () => {
  const pt = { reliability: 0.8, lower: 0.6, upper: null };
  assert.deepEqual(conditionalOn("sf", pt), { value: 0.8, lower: 0.6, upper: null });
  const f = conditionalOn("ff", pt);
  assert.ok(Math.abs(f.value - 0.2) < 1e-12 && Math.abs(f.upper - 0.4) < 1e-12 && f.lower === null);
  const h = conditionalOn("Hf", pt);
  assert.ok(Math.abs(h.value - -Math.log(0.8)) < 1e-12 && Math.abs(h.upper - -Math.log(0.6)) < 1e-12);
  assert.equal(conditionalOn("df", pt), null);
});
