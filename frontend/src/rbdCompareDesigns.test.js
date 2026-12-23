import test from "node:test";
import assert from "node:assert/strict";
import { bestOf, covariatesFor, designRow, unitClash } from "./rbdCompareDesigns.js";

const res = (r, mttf, basis = "given") => ({
  unit: "Hours", mttf, blife: { b10: mttf / 5, b50: mttf / 1.2 },
  importance: { time: 8760, time_basis: basis, reliability: r },
  structure: { min_cut_sets: [["a"], ["b", "c"]] },
});

test("a design's row takes R(t) from the analysis at the time asked about", () => {
  const row = designRow("C", res(0.4283, 8776), { id: "c" });
  assert.equal(row.reliability, 0.4283);
  assert.equal(row.mttf, 8776);
  assert.equal(row.singlePoints, 1);
  // Importance at the default time is not the user's t: no R(t) from it.
  assert.equal(designRow("A", res(0.9, 7135, "reliability_90")).reliability, null);
});

test("the best design is marked only when one leads", () => {
  const rows = [designRow("A", res(0.316, 7135), { id: "a" }), designRow("C", res(0.4283, 8776), { id: "c" })];
  assert.equal(bestOf(rows, "reliability"), "c");
  assert.equal(bestOf([rows[0], { ...rows[0], id: "b" }], "reliability"), null);
  assert.equal(bestOf([rows[0]], "reliability"), null);
});

test("designs in different time units are flagged", () => {
  assert.equal(unitClash([{ unit: "Hours" }, { unit: "hours" }]), false);
  assert.equal(unitClash([{ unit: "Hours" }, { unit: "Cycles" }]), true);
});

test("a block with copies isn't a single point of failure: the server's count wins", () => {
  // Rev B: Controller ×2 and Fan ×2 are cut sets of one node, but need two failures each.
  const structure = {
    min_cut_sets: [["Airend"], ["Controller ×2"], ["Fan ×2"], ["Motor"], ["Valve"]],
    single_points: ["Airend", "Motor", "Valve"],
  };
  assert.equal(designRow("Rev B", { structure }).singlePoints, 3);
  // An older result without the field: the cut sets of one.
  assert.equal(designRow("Old", { structure: { min_cut_sets: [["a"], ["b"], ["c", "d"]] } }).singlePoints, 2);
});

test("this diagram is compared at the Calculator's covariate values, saved designs at their defaults", () => {
  // Three pumps at a flow of 300 set in the Calculator (R = 0.9960 there): Compare worked "This
  // diagram" out at the data mean (475, R = 0.9178) because it always sent {}.
  const cov = { p1: { flow: 300 }, p2: { flow: 300 }, p3: { flow: 300 } };
  assert.deepEqual(covariatesFor(true, cov), cov);
  assert.deepEqual(covariatesFor(false, cov), {});
  assert.deepEqual(covariatesFor(true, null), {});
});

test("compared without a running time, a design with lives says it needs one", () => {
  const imp = { time_basis: "given", reliability: 0.9 };
  assert.equal(designRow("One-shot", { any_time: true, importance: imp }, { anyTime: true }).reliability, 0.9);
  const lives = designRow("Pumps", { importance: imp }, { anyTime: true });
  assert.equal(lives.reliability, null);
  assert.equal(lives.needsTime, true);
  assert.equal(designRow("Pumps", { importance: imp }).reliability, 0.9);
});
