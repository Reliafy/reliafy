import { test } from "node:test";
import assert from "node:assert/strict";
import { growthPlanMissing, growthPlanParams, mtbfAt } from "./growthPlan.js";

test("a growth plan from its first phase and growth rate", () => {
  // 120 h on average over the first 200 h, growing at 0.35: 324 h at 1,000 h, and 500 h at 3,446 h.
  const p = growthPlanParams({ hours: "200", mtbf: "120", rate: "0.35" });
  assert.ok(Math.abs(p.alpha - 91.15) < 0.01);
  assert.ok(Math.abs(p.beta - 0.65) < 1e-12);
  assert.ok(Math.abs((200 / p.alpha) ** p.beta - 200 / 120) < 1e-9); // the failures the first phase saw
  assert.ok(Math.abs(mtbfAt(p, 1000) - 324.3) < 0.1);
  assert.ok(Math.abs(mtbfAt(p, 3446) - 500) < 0.1);
});

test("a growth plan waits for all three figures, and for a rate a plan can have", () => {
  assert.equal(growthPlanParams({ hours: "200", mtbf: "", rate: "0.35" }), null);
  assert.equal(growthPlanParams({ hours: "200", mtbf: "120", rate: "35" }), null);
  assert.equal(growthPlanParams({ hours: "200", mtbf: "120", rate: "0" }), null);
  assert.deepEqual(growthPlanMissing({ hours: "", mtbf: "120", rate: "35" }),
    ["the first phase's test time", "a growth rate between 0 and 1"]);
  assert.deepEqual(growthPlanMissing({ hours: "200", mtbf: "120", rate: "0.35" }), []);
  assert.equal(mtbfAt({ alpha: 91, beta: 0.65 }, ""), null);
});
