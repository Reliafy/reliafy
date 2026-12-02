import test from "node:test";
import assert from "node:assert/strict";
import { demandPct, successRunReliability } from "./perDemand.js";

test("a success run's reliability says its bound in the sentence form", () => {
  // 100 demands, no failures, 90%: R ≥ 0.1^(1/100) = 0.97724.
  const r = Math.pow(0.1, 1 / 100);
  assert.equal(successRunReliability(r, 90), "100.00% (at least 97.7%, 90% one-sided)");
  assert.equal(successRunReliability(Math.pow(0.05, 1 / 100), 95), "100.00% (at least 97.0%, 95% one-sided)");
});

test("chances per demand to their precision", () => {
  assert.equal(demandPct(0.995), "99.50%");
  assert.equal(demandPct(0.25), "25.0%");
});
