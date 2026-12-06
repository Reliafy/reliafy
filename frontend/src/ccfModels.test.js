import test from "node:test";
import assert from "node:assert/strict";
import { alphaCheck, defaultAlphas, groupWith, impliedBeta, methodOf, methodTag } from "./ccfModels.js";

test("a starting table of alpha factors adds up to 1, one per member", () => {
  for (const n of [2, 3, 4, 6]) {
    const a = defaultAlphas(n);
    assert.equal(a.length, n);
    assert.ok(Math.abs(a.reduce((s, x) => s + x, 0) - 1) < 1e-9, `${n}: ${a}`);
    assert.equal(a[0], 0.95);
  }
  assert.deepEqual(defaultAlphas(3), [0.95, 0.0333, 0.0167]);
  assert.deepEqual(defaultAlphas(1), []);
});

test("alpha factors are checked as the backend checks them", () => {
  assert.equal(alphaCheck([0.95, 0.035, 0.015], 3).ok, true);
  assert.equal(alphaCheck([0.95, 0.035, 0.0151], 3).ok, true); // a rounded table, scaled
  assert.match(alphaCheck([0.95, 0.05], 3).message, /needs 3/);
  assert.match(alphaCheck([0.9, 0.2, 0.1], 3).message, /add up to 1\.2.*must add up to 1/);
  assert.match(alphaCheck([0.95, -0.05, 0.1], 3).message, /from 0 to 1/);
  assert.match(alphaCheck([0.95, "", 0.05], 3).message, /from 0 to 1/);
  assert.match(alphaCheck([1, 0, 0], 3).message, /no failure is shared/);
});

test("the beta the alpha factors imply, by testing scheme", () => {
  assert.ok(Math.abs(impliedBeta([0.95, 0.035, 0.015]) - 0.05) < 1e-12);
  assert.ok(Math.abs(impliedBeta([0.95, 0.035, 0.015], "non-staggered") - (1 - 0.95 / 1.065)) < 1e-12);
  assert.ok(Number.isNaN(impliedBeta([])));
});

test("the group keeps only its own model's settings", () => {
  const mgl = { id: "g", members: ["a", "b", "c"], beta: 0.1, mgl: [0.3], basis: "probability" };
  const alpha = groupWith(mgl, { beta: 0.05, basis: "rate", alpha: [0.95, 0.035, 0.015], testing: "non-staggered" });
  assert.deepEqual(alpha, { id: "g", members: ["a", "b", "c"], beta: 0.05, alpha: [0.95, 0.035, 0.015], testing: "non-staggered" });
  assert.equal(methodOf(alpha), "alpha");
  assert.equal(methodTag(alpha), " · alpha factors");
  const back = groupWith(alpha, { beta: 0.1, basis: "probability", mgl: [0.3] });
  assert.deepEqual(back, mgl);
  assert.equal(methodTag(back), " · MGL");
  const plain = groupWith(back, { beta: 0.1, basis: "rate" });
  assert.deepEqual(plain, { id: "g", members: ["a", "b", "c"], beta: 0.1 });
  assert.equal(methodOf(plain), "beta");
  // Staggered is the default, so it isn't stored.
  assert.equal("testing" in groupWith(plain, { beta: 0.05, basis: "rate", alpha: [0.95, 0.05] }), false);
});

test("shocks: once every N as a rate, checked, and a group with no beta", async () => {
  const { chipValue, everyFromRate, groupSummary, rateFromEvery, shocksCheck } = await import("./ccfModels.js");
  assert.equal(rateFromEvery("20000"), 5e-5);
  assert.ok(Number.isNaN(rateFromEvery("0")) && Number.isNaN(rateFromEvery("")));
  assert.equal(everyFromRate(5e-5), 20000);
  assert.equal(shocksCheck("20000", "100").ok, true);
  assert.match(shocksCheck("", "100").message, /how often/);
  assert.match(shocksCheck("20000", "0").message, /above 0%/);
  assert.match(shocksCheck("20000", "120").message, /at most 100%/);
  const beta = { id: "g", members: ["a", "b"], beta: 0.1, basis: "probability" };
  const shock = groupWith(beta, { shocks: { rate: 5e-5, p: 0.6 } });
  assert.deepEqual(shock, { id: "g", members: ["a", "b"], shocks: { rate: 5e-5, p: 0.6 } });
  assert.equal(methodOf(shock), "shocks");
  assert.equal(chipValue(shock), "shocks");
  assert.equal(chipValue(beta), 0.1);
  assert.equal(groupSummary(shock, "hours", (v) => `${v * 100}%`), "Shocks, once every 20,000 hours, 60% each");
  assert.equal(groupSummary(beta, "hours", (v) => `${v * 100}%`), "β 10% (prob.)");
  // Back to a beta factor: the shocks go.
  assert.deepEqual(groupWith(shock, { beta: 0.1, basis: "rate" }), { id: "g", members: ["a", "b"], beta: 0.1 });
});

test("blocks already in a group edit that group instead of overlapping it", async () => {
  const { ccfOverlap, ccfOverlapNotice } = await import("./ccfModels.js");
  const groups = [{ id: "g1", members: ["a", "b"], beta: 0.1 }, { id: "g2", members: ["c", "d"], beta: 0.05 }];
  assert.equal(ccfOverlap(groups, ["e", "f"]), null);
  const same = ccfOverlap(groups, ["a", "b"]);
  assert.deepEqual(same.existing.map((g) => g.id), ["g1"]);
  assert.deepEqual(same.members, ["a", "b"]);
  assert.deepEqual(same.added, []);
  const label = (x) => x.toUpperCase();
  assert.equal(ccfOverlapNotice(same, label),
    "A, B are already a common-cause group, and a block can be in only one group. Saving updates that group.");
  const more = ccfOverlap(groups, ["a", "b", "e"]);
  assert.deepEqual(more.members, ["a", "b", "e"]);
  assert.match(ccfOverlapNotice(more, label), /Saving updates that group, adding E\.$/);
  const two = ccfOverlap(groups, ["b", "c"]);
  assert.deepEqual(two.members, ["a", "b", "c", "d"]);
  assert.match(ccfOverlapNotice(two, label), /already in 2 common-cause groups.*joins them into one group\.$/);
});
