import test from "node:test";
import assert from "node:assert/strict";
import { covariatesFor, singlePoints, unitClash } from "./rbdCompareDesigns.js";

test("designs in different time units are flagged", () => {
  assert.equal(unitClash([{ unit: "Hours" }, { unit: "hours" }]), false);
  assert.equal(unitClash([{ unit: "Hours" }, { unit: "Cycles" }]), true);
});

test("a block with copies isn't a single point of failure: the server's count wins", () => {
  // Rev B: Controller ×2 and Fan ×2 are cut sets of one node, but need two failures each.
  assert.equal(singlePoints({
    min_cut_sets: [["Airend"], ["Controller ×2"], ["Fan ×2"], ["Motor"], ["Valve"]],
    single_points: ["Airend", "Motor", "Valve"],
  }), 3);
  // An older result without the field: the cut sets of one.
  assert.equal(singlePoints({ min_cut_sets: [["a"], ["b"], ["c", "d"]] }), 2);
  assert.equal(singlePoints(undefined), 0);
});

test("this diagram is compared at the Calculator's covariate values, saved designs at their defaults", () => {
  // Three pumps at a flow of 300 set in the Calculator (R = 0.9960 there): Compare worked "This
  // diagram" out at the data mean (475, R = 0.9178) because it always sent {}.
  const cov = { p1: { flow: 300 }, p2: { flow: 300 }, p3: { flow: 300 } };
  assert.deepEqual(covariatesFor(true, cov), cov);
  assert.deepEqual(covariatesFor(false, cov), {});
  assert.deepEqual(covariatesFor(true, null), {});
});
