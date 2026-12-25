import { test } from "node:test";
import assert from "node:assert/strict";
import { adjustRequest, adjustableWhy, adjustedLine, boundsWords, canScaleLife, compareRows, ratioWords, reasonKept, scaleWords, sourceTimeWords } from "./modelAdjust.js";

const weibull = { kind: "distribution", results: { kind: "distribution", distribution_id: "weibull",
  params: [{ name: "alpha", value: 1000 }, { name: "beta", value: 2 }] } };

test("a single-distribution model can be adjusted; others say why not", () => {
  assert.equal(adjustableWhy(weibull), null);
  assert.match(adjustableWhy({ kind: "regression", results: { kind: "regression" } }), /single-distribution/);
  assert.match(adjustableWhy({ ...weibull, results: { ...weibull.results, no_finite_maximum: {} } }), /refit/);
});

test("any distribution's life can be scaled but the Beta's, which runs from 0 to 1", () => {
  for (const id of ["weibull", "exponential", "lognormal", "gamma"]) assert.equal(canScaleLife({ distribution_id: id }), true, id);
  assert.equal(canScaleLife({ distribution_id: "weibull", extras: { gamma: 10 } }), true);
  assert.equal(canScaleLife({ distribution_id: "beta" }), false);
});

test("the form's number becomes the request, or says what to do", () => {
  assert.deepEqual(adjustRequest("hr", "1.5"), { hazardRatio: 1.5 });
  assert.deepEqual(adjustRequest("life", "0.667"), { lifeScale: 0.667 });
  assert.deepEqual(adjustRequest("life", "8"), { lifeScale: 8 });
  assert.match(adjustRequest("hr", "").error, /Enter a hazard ratio/);
  assert.equal(adjustRequest("life", "").waiting, true); // nothing typed yet isn't a mistake
  assert.match(adjustRequest("hr", "0").error, /above 0/);
  assert.match(adjustRequest("hr", "5000").error, /between/);
  assert.match(adjustRequest("life", "twice").error, /number above 0/);
});

test("the rate doubling every 10 °C, from 55 °C to 25 °C, is a factor of 8, and says so", () => {
  const got = adjustRequest("temperature", { tested: "55", used: "25", times: "2", step: "10" });
  assert.ok(Math.abs(got.lifeScale - 8) < 1e-12);
  assert.equal(got.reason, "Rate doubles every 10 °C, from 55 °C to 25 °C");
  const other = adjustRequest("temperature", { tested: "60", used: "20", times: "2.5", step: "10" });
  assert.ok(Math.abs(other.lifeScale - 2.5 ** 4) < 1e-9);
  assert.equal(other.reason, "Rate multiplies by 2.5 every 10 °C, from 60 °C to 20 °C");
  // Used hotter than it was tested: it lasts less long.
  assert.equal(adjustRequest("temperature", { tested: "20", used: "30", times: "2", step: "10" }).lifeScale, 0.5);
  assert.equal(adjustRequest("temperature", { tested: "55", used: "", times: "2", step: "10" }).waiting, true);
  assert.match(adjustRequest("temperature", { tested: "55", used: "25", times: "1", step: "10" }).error, /above 1/);
  assert.match(adjustRequest("temperature", { tested: "55", used: "25", times: "2", step: "0" }).error, /above 0 °C/);
  assert.match(adjustRequest("temperature", { tested: "155", used: "25", times: "2", step: "10" }).error, /outside/);
});

test("a life factor in words, and what its bounds hold fixed", () => {
  assert.equal(scaleWords(8, "Days"), "Every life is 8 times as long here. 1 day in the original is 8 days here.");
  assert.equal(scaleWords(0.5, ""), "Every life is 0.5 times as long here.");
  assert.match(boundsWords({ total_life_scale: 8, before: {}, after: {} })[0], /factor taken as known/);
});

test("the hand check's before and after: B10 324.6 h to 265.0 h", () => {
  const preview = { unit: "Hours", before: { b10: 324.593, mean: 886.227 }, after: { b10: 265.029, mean: 723.601,
    mean_note: "No bound on the mean life: SurPyval doesn't give one for a model adjusted by a hazard ratio." } };
  const [b10, mean] = compareRows(preview);
  assert.equal(b10.before, "325 hours");
  assert.equal(b10.after, "265 hours");
  assert.equal(b10.change, "−18.4%");
  assert.equal(mean.change, "−18.4%");
  assert.match(boundsWords(preview).join(" "), /one-sided.*held fixed.*No bound on the mean/);
  assert.deepEqual(boundsWords({ before: { bounds_note: "No confidence bounds: x." }, after: { bounds_note: "No confidence bounds: x." } }),
                   ["No confidence bounds: x."]);
  assert.match(ratioWords(1.5), /^1\.5 times the hazard.*harsher/);
  assert.match(ratioWords(0.8), /milder/);
});

test("an adjusted model names its original", () => {
  assert.equal(adjustedLine({}), null);
  assert.deepEqual(adjustedLine({ adjusted: { from_model_id: "m1", from_name: "Pump", hazard_ratio: 1.5 } }),
                   { from: "m1", name: "Pump", how: "1.5 times its hazard at every age", reason: null });
  const scaled = { from_model_id: "m1", from_name: "Cassettes", life_scale: 8, total_life_scale: 8, hazard_ratio: 0.0008, reason: "Rate doubles every 10 °C" };
  assert.deepEqual(adjustedLine({ adjusted: scaled }),
                   { from: "m1", name: "Cassettes", how: "lasts 8 times as long", reason: "Rate doubles every 10 °C" });
  // One saved as a life scale before it was one: the ratio it was made with.
  assert.equal(adjustedLine({ adjusted: { ...scaled, total_life_scale: undefined, hazard_ratio: 2.25 } }).how, "2.25 times its hazard at every age");
});

test("a typed source sits beside how the temperatures gave the factor, never instead of it", () => {
  const { reason } = adjustRequest("temperature", { tested: "55", used: "25", times: "2", step: "10" });
  assert.equal(reasonKept(reason, " Protocol 118, approved Sept. "), "Rate doubles every 10 °C, from 55 °C to 25 °C (Protocol 118, approved Sept)");
  assert.equal(reasonKept(reason, ""), reason);
  assert.equal(reasonKept(undefined, "data sheet DS-200"), "data sheet DS-200");
  assert.equal(reasonKept(undefined, "  "), null);
});

test("a time on a model that lasts longer is said at the original's conditions too", () => {
  const results = { adjusted: { from_name: "Cassettes at 55 °C", life_scale: 8, total_life_scale: 8 } };
  assert.equal(sourceTimeWords(results, 730.5, "Days"), "730.5 days here is 91.31 days in “Cassettes at 55 °C”.");
  assert.equal(sourceTimeWords(results, 0, "Days"), null);
  assert.equal(sourceTimeWords({ adjusted: { from_name: "Pump", hazard_ratio: 1.5 } }, 730.5, "Days"), null);
  assert.equal(sourceTimeWords({}, 730.5, "Days"), null);
});
