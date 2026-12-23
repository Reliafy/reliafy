import { test } from "node:test";
import assert from "node:assert/strict";
import { growthPlanCurve, growthPlanMissing, growthPlanParams, mtbfAt, timeToMtbf } from "./growthPlan.js";

test("a growth plan from its first phase and growth rate", () => {
  // 120 h on average over the first 200 h, growing at 0.35: 324 h at 1,000 h, and 500 h at 3,446 h.
  const p = growthPlanParams({ hours: "200", mtbf: "120", rate: "0.35" });
  assert.ok(Math.abs(p.alpha - 91.143) < 0.001);
  assert.ok(Math.abs(p.beta - 0.65) < 1e-12);
  assert.ok(Math.abs((200 / p.alpha) ** p.beta - 200 / 120) < 1e-9); // the failures the first phase saw
  assert.ok(Math.abs(mtbfAt(p, 1000) - 324.3) < 0.1);
  assert.ok(Math.abs(mtbfAt(p, 3446) - 500) < 0.1);
  assert.ok(Math.abs(mtbfAt(p, timeToMtbf(p, 500)) - 500) < 1e-9); // and back from the target to its time
  assert.equal(timeToMtbf(p, ""), null);
});

test("a plan's curve carries past the planned time and the target", () => {
  const p = growthPlanParams({ hours: "200", mtbf: "120", rate: "0.35" });
  const c = growthPlanCurve(p, { target: "500", total: "3000" });
  assert.ok(Math.abs(c.reach.at - 3446.2) < 1 && c.reach.target === 500);
  assert.ok(Math.abs(c.curve.t.at(-1) - 1.15 * c.reach.at) < 1e-6);
  assert.ok(Math.abs(c.mtbf_at_end - mtbfAt(p, 3000)) < 1e-9);
  assert.equal(growthPlanCurve(p).reach, null); // no target yet: the curve alone
  assert.ok(growthPlanCurve(p).curve.t.at(-1) > 0);
  assert.equal(growthPlanCurve(null), null);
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
