import test from "node:test";
import assert from "node:assert/strict";
import { bandsIn, copiesText, horizonWords, pfdRange, pfdText, pfdTicks, silLimit } from "./rbdOwnership.js";

test("horizonWords: whole years, other times in the unit, and for ever", () => {
  assert.equal(horizonWords({ horizon: 43800, years: 5 }, "Hours"), "5 years");
  assert.equal(horizonWords({ horizon: 8760, years: 1 }, "Hours"), "1 year");
  assert.equal(horizonWords({ horizon: 1000, years: 1000 / 8760 }, "Hours"), "1,000 hours");
  assert.equal(horizonWords({ horizon: 5000, years: null }, "Cycles"), "5,000 cycles");
  assert.equal(horizonWords({ horizon: null, endless: true }, "Hours"), "For ever");
});

test("copiesText lists only the blocks given copies", () => {
  assert.equal(copiesText([{ label: "Pump", copies: 2 }, { label: "Valve", copies: 1 }]), "Pump ×2");
  assert.equal(copiesText([{ label: "Pump", copies: 1 }]), "As drawn");
  assert.equal(copiesText(null), "As drawn");
  // A block of identical units in parallel: its units now and in the design.
  assert.equal(copiesText([{ label: "Transfer pump", copies: 2, now: 2 }, { label: "Feed pump", copies: 1 }]), "As drawn");
  assert.equal(copiesText([{ label: "Transfer pump", copies: 4, now: 2 }]), "Transfer pump ×4 (now 2)");
});

test("a PFD axis is labelled between its powers of ten, and a PFD keeps four figures", () => {
  assert.deepEqual(pfdTicks([-3, -1]), [0.001, 0.002, 0.005, 0.01, 0.02, 0.05, 0.1]);
  assert.deepEqual(pfdTicks([-6, -2]), [1e-6, 1e-5, 1e-4, 1e-3, 1e-2]);
  assert.deepEqual([0.012966, 0.0028874, 0.02].map(pfdText), ["0.01297", "0.002887", "0.02"]);
});

test("pfdRange spans the PFDavg, the limit and the curve, on whole decades", () => {
  assert.equal(silLimit(2), 0.01);
  // PFDavg 1.3e-3 with the SIL 2 limit: 1e-5 up to the decade above the limit.
  assert.deepEqual(pfdRange([0, 2.6e-6, 1e-4, 2.7e-3], 1.34e-3, 2), [-5, -1]);
  // No band: up to the decade above the highest PFD.
  assert.deepEqual(pfdRange([2.6e-6, 2.7e-3], 1.34e-3, null), [-5, -2]);
  // Nothing to draw on a log axis.
  assert.equal(pfdRange([0, null], 1e-3, 2), null);
  // Never above 1, never below 1e-9, at least one decade.
  assert.deepEqual(pfdRange([0.5], 0.5, null), [-1, 0]);
  assert.deepEqual(pfdRange([1e-14, 1e-12], 1e-12, null), [-9, -8]);
  assert.deepEqual(bandsIn([-5, -2]), [2, 3, 4]);
  assert.deepEqual(bandsIn([-5, -1]), [1, 2, 3, 4]);
});
