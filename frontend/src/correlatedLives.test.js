import test from "node:test";
import assert from "node:assert/strict";
import { addressOfTimes, correlatedOption, correlatedProblem, eachLifeRows, everyParameter, familiesFor, jointTiles, jointViews, livesCompared, pairPoints, parseJointTimes,
  seenInData, strongestLink, timesOfAddress, timesWords } from "./correlatedLives.js";
import { answerParts, forestRows, modelTabs } from "./modelFrame.js";

test("the option sent fills a distribution per life and drops blank lives", () => {
  assert.deepEqual(correlatedOption({ lives: [{ x: "right", c: "rs" }, { x: "" }], margins: ["lognormal"] }),
    { lives: [{ x: "right", c: "rs" }], margins: ["lognormal", "weibull"], copula: "best" });
  assert.deepEqual(correlatedOption(undefined), { lives: [], margins: ["weibull"], copula: "best" });
});

test("a fit needs a second life, each with its own columns", () => {
  const m = { x: "left", c: "ls" };
  assert.equal(correlatedProblem({}, m), "Choose the column of the second life.");
  assert.equal(correlatedProblem({ lives: [{ x: "left" }] }, m), "Each life needs its own column.");
  assert.equal(correlatedProblem({ lives: [{ x: "right", c: "ls" }] }, m), "Each life needs its own status column.");
  assert.equal(correlatedProblem({ lives: [{ x: "right", c: "left" }] }, m), "A status column can't also be a life's time column.");
  assert.equal(correlatedProblem({ lives: [{ x: "right", c: "rs" }] }, m), null);
  assert.match(correlatedProblem({ lives: [{ x: "r" }] }, {}), /first life/);
});

test("two-life copulas drop out for three lives", () => {
  const fams = [{ id: "best" }, { id: "gaussian", max_lives: null }, { id: "frank", max_lives: 2 }];
  assert.deepEqual(familiesFor(fams, 2).map((f) => f.id), ["best", "gaussian", "frank"]);
  assert.deepEqual(familiesFor(fams, 3).map((f) => f.id), ["best", "gaussian"]);
});

test("typed times are numbers of zero or more, one per life", () => {
  assert.deepEqual(parseJointTimes(["1,200", "50"], ["left", "right"]), { at: [1200, 50] });
  assert.equal(parseJointTimes(["", "50"], ["left", "right"]).error, "Enter a time for left.");
  assert.equal(parseJointTimes(["10", "-1"], ["left", "right"]).error, "The time for right can't be negative.");
});

test("the answer is labelled numbers: both surviving with its one-sided lower bound", () => {
  const tiles = jointTiles({ at: [50, 150], reliability: 0.7578, lower: 0.7263, independent: 0.70, each: [0.8, 0.875] },
    [{ column: "left" }, { column: "right" }], "hours");
  assert.equal(tiles.length, 4);
  assert.equal(tiles[0].label, "Both survive to 50 and 150 hours");
  assert.match(tiles[0].hint, /^≥ 72\.6% · 90% one-sided$/);
  assert.equal(tiles[1].label, "Both survive, if unrelated");
  assert.equal(tiles[2].label, "left reliability");
});

test("a correlated-lives model has its own tabs and answer line", () => {
  const r = { kind: "correlated_lives", distribution: "Correlated lives (Frank copula)", n: 200, ci_level: 0.9,
    lives: [{}, {}], copula: { params: [{ name: "theta", value: 5.68, ci: [4.56, 6.8] }], kendall_tau: 0.497 } };
  assert.deepEqual(modelTabs(r).map((t) => t.id), ["together", "chars", "data"]);
  assert.equal(modelTabs(r)[0].label, "Joint reliability");
  const parts = answerParts(r);
  assert.equal(parts[0], "Correlated lives (Frank copula)");
  assert.match(parts[1], /^theta 5\.68 \(4\.56 to 6\.8, 90% two-sided\)$/);
  assert.equal(parts[2], "Kendall's τ 0.5");
  assert.equal(parts[3], "2 lives of 200 units");
});

test("a cure regression's coefficients keep their own ratio and part", () => {
  const r = { kind: "regression", ratio_label: null, ci_level: 0.9, coefficients: [
    { name: "z", part: "life", value: 0.27, ci: [0.14, 0.39], ratio: 0.764, ratio_ci: [0.674, 0.867], ratio_label: "time ratio", p: 0.0005 },
    { name: "z", part: "incidence", value: 1.48, ci: [1.07, 1.9], ratio: 4.4, ratio_ci: [2.9, 6.67], ratio_label: "odds ratio of ever failing", p: 1e-9 },
  ] };
  const rows = forestRows(r);
  assert.deepEqual(rows.map((x) => [x.part, x.ratio, x.lo, x.hi, x.ratioLabel]), [
    ["life", 0.764, 0.674, 0.867, "time ratio"],
    ["incidence", 4.4, 2.9, 6.67, "odds ratio of ever failing"],
  ]);
  assert.ok(!rows.some((x) => x.additive));
  // The answer line's strongest effect names its own ratio.
  assert.match(answerParts({ ...r, distribution: "Weibull cure regression" })[1], /^z: odds ratio of ever failing 4\.4/);
});

test("both failing and both surviving each name the time, beside what unrelated lives would give", () => {
  const answer = { at: [4000, 4000], reliability: 0.576, lower: 0.535, independent: 0.519, each: [0.628, 0.827],
    all_fail: 0.121, all_fail_upper: 0.142, all_fail_independent: 0.0644 };
  const lives = [{ column: "seal" }, { column: "bearing" }];
  const tiles = jointTiles(answer, lives, "hours");
  assert.deepEqual(tiles.map((t) => t.label), ["Both survive to 4,000 hours", "Both survive, if unrelated",
    "Both fail by 4,000 hours", "Both fail, if unrelated"]);
  assert.equal(tiles[2].value, "12.1%");
  assert.match(tiles[2].hint, /^≤ 14\.2% · 90% one-sided$/);
  assert.equal(tiles[3].value, "6.44%");
  assert.equal(jointTiles({ ...answer, at: [1, 2, 3], each: [0.9, 0.9, 0.9] }, [], "")[2].label, "All fail by 1, 2 and 3");
  const rows = eachLifeRows(answer, lives);
  assert.deepEqual(rows[0], { life: "seal", at: "4,000", reliability: "62.8%", failure: "37.2%" });
  // An older answer (no joint failure) keeps the earlier tiles and no rows.
  const { all_fail, ...old } = answer;
  assert.equal(jointTiles(old, lives)[2].label, "seal reliability");
  assert.deepEqual(eachLifeRows(old, lives), []);
});

test("the times are in words, and in the address a copied link opens on", () => {
  assert.equal(timesWords([4000, 4000], "hours"), "4,000 hours");
  assert.equal(timesWords([1669.8, 2982.4], "hours"), "1,669.8 and 2,982.4 hours");
  assert.equal(timesWords([5, 5]), "5");
  assert.equal(addressOfTimes([4000, 4000]), "4000");
  assert.equal(addressOfTimes([1000, 2000]), "1000,2000");
  assert.deepEqual(timesOfAddress("4000", 2), [4000, 4000]);
  assert.deepEqual(timesOfAddress("1000,2000", 2), [1000, 2000]);
  for (const bad of [null, "", "1000,2000", "abc", "-5", "1000,"]) assert.equal(timesOfAddress(bad, 3), null);
});

test("the Data tab lists each life's parameters, then the copula's", () => {
  const r = { lives: [{ column: "seal", params: [{ name: "alpha", value: 6270, ci: [1, 2] }] }, { column: "bearing", params: [{ name: "beta", value: 2 }] }],
    copula: { params: [{ name: "theta", value: 2.84, ci: [2.4, 3.4], words: "dependence" }] } };
  assert.deepEqual(everyParameter(r).map((p) => [p.name, p.value]), [["seal alpha", 6270], ["bearing beta", 2], ["copula theta", 2.84]]);
  assert.deepEqual(everyParameter({}), []);
});

test("a model has the charts its results hold: an older one, both surviving only", () => {
  const lives = [{}, {}];
  const curve = { x: [0, 1], joint: [1, 0.9] };
  assert.deepEqual(jointViews({ lives, curve }).map((v) => v.value), ["survive"]);
  const full = { lives, curve: { ...curve, all_fail: [0, 0.1] }, pairs: { x: [[1], [2]] } };
  assert.deepEqual(jointViews(full).map((v) => v.label), ["Both survive", "Both fail", "Each unit"]);
  assert.equal(jointViews({ ...full, lives: [{}, {}, {}] })[1].label, "All fail");
  assert.deepEqual(jointViews({}), []);
});

test("a unit with a life still running is drawn apart from those that failed", () => {
  const pairs = { x: [[1, 2, 3], [4, 5, 6], [7, 8, 9]], running: [[0, 0, 0], [0, 1, 0], [0, 0, 1]] };
  assert.deepEqual(pairPoints(pairs), { failed: { x: [1, 3], y: [4, 6] }, running: { x: [2], y: [5] } });
  assert.deepEqual(pairPoints(pairs, 0, 2), { failed: { x: [1, 2], y: [7, 8] }, running: { x: [3], y: [9] } });
});

test("what the data show at the times asked, a unit not known when a life stopped being watched first", () => {
  // Five units at 100 and 100: both past, both failed, one of each, the second watched to 80 only (the first
  // failed, then the first survived).
  const x = [[150, 40, 40, 60, 130], [120, 90, 200, 80, 80]];
  const running = [[0, 0, 0, 0, 1], [1, 0, 0, 1, 1]];
  const result = { n: 5, pairs: { x, running, rows: 5, drawn: 5 }, lives: [{ failures: 4, running: 1 }, { failures: 2, running: 3 }] };
  assert.deepEqual(seenInData(result, [100, 100]), [
    { label: "Both survived", count: "1 of 5", share: "1 not known" }, { label: "Both failed", count: "1 of 5", share: "1 not known" }]);
  // At 80 everything is known: watched to 80 is past it, failed at 80 isn't.
  assert.deepEqual(seenInData(result, [60, 80]).map((r) => [r.count, r.share]), [["2 of 5", "40%"], ["0 of 5", "0%"]]);
  // Not every unit here, a row for several units, or a life failed at an unknown time: nothing to count.
  assert.deepEqual(seenInData({ ...result, pairs: { ...result.pairs, rows: 900 } }, [100, 100]), []);
  assert.deepEqual(seenInData({ ...result, n: 9 }, [100, 100]), []);
  assert.deepEqual(seenInData({ ...result, lives: [{ failures: 3, running: 1 }, result.lives[1]] }, [100, 100]), []);
  assert.deepEqual(seenInData({ n: 5 }, [100, 100]), []);
});

test("where each copula ties the lives together, and what Best tried for a life", () => {
  assert.equal(strongestLink({ id: "joe" }), "long lives");
  assert.equal(strongestLink({ id: "joe_survival" }), "early failures");
  assert.equal(strongestLink({ id: "other" }), null);
  const tried = [{ name: "Gamma", aic: 10, delta_aic: 0, chosen: true }, { name: "Weibull", aic: 12, delta_aic: 2, chosen: false }];
  assert.deepEqual(livesCompared({ lives: [{ column: "seal", compared: tried }, { column: "bearing" }] }).map((r) => [r.life, r.name, r.delta, r.chosen]),
    [["seal", "Gamma", 0, true], ["seal", "Weibull", 2, false]]);
});
