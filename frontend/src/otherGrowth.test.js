import { test } from "node:test";
import assert from "node:assert/strict";
import { aicAgainst, growthAhead, growthModels, growthName, otherReleases, shareOf } from "./otherGrowth.js";

// Goel-Okumoto with 100 faults found at 0.002 an hour, tested for 800 hours, beside three others.
const LN = (share) => -Math.log(1 - share) / 0.002;
const result = {
  model: { id: "goel_okumoto", name: "Goel-Okumoto (NHPP)", family: "nhpp" }, family: "nhpp", unit: "Hours",
  params: [{ name: "a", value: 100 }, { name: "b", value: 0.002 }],
  faults: {
    finite: true, at: 800, total: 100, remaining: 20.19,
    to_share: { share: 0.95, at: LN(0.95), ci: [900, 2100] },
    shares: [{ share: 0.9, at: LN(0.9), ci: [800, 1600] }, { share: 0.95, at: LN(0.95), ci: [900, 2100] }, { share: 0.99, at: LN(0.99), ci: [1500, 3400] }],
    others: [
      { id: "inflection_s", name: "Inflection S-shaped (NHPP)", aic: 533.9, delta: -1.5, params: [90, 0.004, 0.5], remaining: 5.3, found_by: 850 },
      { id: "musa_okumoto", name: "Musa-Okumoto (NHPP)", aic: 538.8, delta: 3.4, params: [0.3, 0.02] },
      { id: "yamada_delayed_s", name: "Yamada delayed S-shaped (NHPP)", reason: "couldn't be fitted to this data" },
    ],
  },
};

test("every growth model on the data in one list, lowest AIC first, this one marked", () => {
  const rows = growthModels(result);
  assert.deepEqual(rows.map((m) => [m.name, m.own, m.aic && Math.round(m.aic * 10) / 10, m.left]), [
    ["Inflection S-shaped", false, 533.9, 5.3], ["Goel-Okumoto", true, 535.4, 20.19],
    ["Musa-Okumoto", false, 538.8, null], ["Yamada delayed S-shaped", false, null, null]]);
  // 95% of 90 found by the inflection model: 1 − e^(−bt) = 0.95 (1 + ψ e^(−bt)), so t = ln((1 + 0.95 ψ) / 0.05) / b.
  assert.ok(Math.abs(rows[0].foundBy - Math.log((1 + 0.95 * 0.5) / 0.05) / 0.004) < 1e-6);
  assert.equal(rows[2].foundBy, null); // no total to find a share of
  assert.equal(rows[3].reason, "couldn't be fitted to this data");
  // Another share asked for moves every one of them.
  assert.ok(Math.abs(growthModels(result, 0.99).find((m) => m.own).foundBy - LN(0.99)) < 1e-9);
  assert.deepEqual(growthModels({ faults: { finite: true } }), []);
});

test("the chart carries on past the end of the test to where the share is found, with its range", () => {
  const ahead = growthAhead(result);
  assert.deepEqual([ahead.at, ahead.reach.share, Math.round(ahead.reach.t), ahead.reach.y, ahead.reach.ci], [800, 0.95, 1498, 95, [900, 2100]]);
  assert.ok(Math.abs(ahead.until - 1.04 * 2100) < 1e-9);
  assert.equal(ahead.beyond.x[0], 800);
  assert.ok(Math.abs(ahead.beyond.y[0] - 100 * (1 - Math.exp(-1.6))) < 1e-9);
  assert.deepEqual(ahead.others.map((o) => o.name), ["Inflection S-shaped", "Musa-Okumoto"]); // the one that didn't fit has no curve
  assert.equal(growthAhead(result, 0.99).until, 3200); // never more than four times the test
  assert.equal(growthAhead(result, 0.99).reach.share, 0.99);
  assert.equal(growthAhead({ model: { id: "crow_amsaa" }, family: "nhpp", params: [] }), null);
  // Saved before the other shares were sent: 95% is what it has.
  const old = { ...result, faults: { ...result.faults, shares: undefined } };
  assert.equal(shareOf(old.faults, 0.99).share, 0.95);
});

test("an AIC difference is signed, with a minus sign rather than a hyphen", () => {
  assert.equal(aicAgainst(10.337), "AIC +10.3");
  assert.equal(aicAgainst(-0.5), "AIC −0.5");
  assert.equal(aicAgainst(undefined), "");
  assert.equal(growthName("Jelinski-Moranda (fault count)"), "Jelinski-Moranda");
});

test("the release time by each other model, blank where it has none", () => {
  const rows = otherReleases({ others: [
    { id: "inflection_s", name: "Inflection S-shaped (NHPP)", delta: -1.469, time: 842.7, cost: 91671, left: 3.1 },
    { id: "yamada_delayed_s", name: "Yamada delayed S-shaped (NHPP)", delta: 8.87, reason: "no best release time" },
  ] });
  assert.deepEqual(rows[0], { id: "inflection_s", name: "Inflection S-shaped", aic: "−1.47", time: 842.7, cost: 91671, left: 3.1 });
  assert.equal(rows[1].time, null);
  assert.deepEqual(otherReleases({}), []);
});
