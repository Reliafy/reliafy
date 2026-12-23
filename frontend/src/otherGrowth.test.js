import { test } from "node:test";
import assert from "node:assert/strict";
import { aicAgainst, growthName, otherGrowthFacts, otherReleases } from "./otherGrowth.js";

test("each other growth model's faults left, when 95% are found and its AIC against this one's", () => {
  const faults = { others: [
    { id: "inflection_s", name: "Inflection S-shaped (NHPP)", delta: -1.469, params: [1], remaining: 4.118, found_by: 784.2 },
    { id: "musa_okumoto", name: "Musa-Okumoto (NHPP)", delta: 3.473, params: [1] },
    { id: "yamada_delayed_s", name: "Yamada delayed S-shaped (NHPP)", reason: "couldn't be fitted to this data" },
  ] };
  assert.deepEqual(otherGrowthFacts(faults, "hours").map((f) => [f.label, f.value, f.bound]), [
    ["Inflection S-shaped", "4.12 left", "95% found by 784 hours · AIC −1.47"],
    ["Musa-Okumoto", "no total", "AIC +3.47"],
    ["Yamada delayed S-shaped", "—", "couldn't be fitted to this data"],
  ]);
  assert.deepEqual(otherGrowthFacts(null), []);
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
