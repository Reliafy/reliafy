import { test } from "node:test";
import assert from "node:assert/strict";
import { costsBody, costsClassKey, costsProblem, costsSummary } from "./classCosts.js";

test("the class a position's costs are kept under", () => {
  assert.equal(costsClassKey({ position_class: " Dredge impeller " }), "Dredge impeller");
  assert.equal(costsClassKey({ class: { class_key: "design:d1" }, position_class: "x" }), "design:d1");
  assert.equal(costsClassKey({}, { designRowId: "d2" }), "design:d2");
  assert.equal(costsClassKey(null), "");
});

test("the folded line says what's set", () => {
  assert.equal(costsSummary({ failure_cost: 14000, planned_cost: 3000 }), "Failure $14,000 · planned $3,000");
  assert.equal(costsSummary({ planned_cost: 3000 }), "Planned $3,000");
  assert.equal(costsSummary({ downtime_hours: 8 }), "8 h out of use");
  assert.equal(costsSummary(null), "");
});

test("save sends what's typed; the rule is said as you type", () => {
  assert.deepEqual(costsBody("Pump", { planned_cost: "3000", failure_cost: "", downtime_hours: "8" }),
    { position_class: "Pump", planned_cost: 3000, downtime_hours: 8 });
  assert.match(costsProblem({ planned_cost: "3000", failure_cost: "2000" }), /more than a planned/);
  assert.match(costsProblem({ planned_cost: "-1" }), /0 or more/);
  assert.equal(costsProblem({ planned_cost: "3000", failure_cost: "14000" }), null);
});
