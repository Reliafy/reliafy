import test from "node:test";
import assert from "node:assert/strict";
import { demandPct, successRunReliability } from "./perDemand.js";

test("a success run's reliability is its bound alone, never a 100% point value", () => {
  // 100 demands, no failures, 90%: R ≥ 0.1^(1/100) = 0.97724.
  const r = Math.pow(0.1, 1 / 100);
  assert.equal(successRunReliability(r, 90), "(at least 97.7%, 90% one-sided)");
  assert.doesNotMatch(successRunReliability(r, 90), /100/);
  assert.equal(successRunReliability(Math.pow(0.05, 1 / 100), 95), "(at least 97.0%, 95% one-sided)");
});

test("chances per demand to their precision", () => {
  assert.equal(demandPct(0.995), "99.50%");
  assert.equal(demandPct(0.25), "25.0%");
});
