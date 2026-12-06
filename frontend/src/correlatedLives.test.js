import test from "node:test";
import assert from "node:assert/strict";
import { correlatedOption, correlatedProblem, eachLifeRows, familiesFor, jointTiles, parseJointTimes } from "./correlatedLives.js";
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

test("the answer is labelled numbers: the joint reliability with its one-sided lower bound", () => {
  const tiles = jointTiles({ at: [50, 150], reliability: 0.7578, lower: 0.7263, independent: 0.70, each: [0.8, 0.875] },
    [{ column: "left" }, { column: "right" }], "hours");
  assert.equal(tiles.length, 4);
  assert.equal(tiles[0].label, "Joint reliability");
  assert.match(tiles[0].hint, /^≥ 72\.6% · 90% one-sided$/);
  assert.equal(tiles[1].label, "Product of each life's reliability");
  assert.equal(tiles[2].label, "left reliability");
  assert.equal(tiles[0].title, "left 50 hours, right 150 hours");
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

test("both fail by t sits beside the joint reliability, with its one-sided upper bound (DSC-J04)", () => {
  const answer = { at: [4000, 4000], reliability: 0.576, lower: 0.535, independent: 0.519, each: [0.628, 0.827],
    all_fail: 0.121, all_fail_upper: 0.142, all_fail_independent: 0.0644 };
  const lives = [{ column: "seal" }, { column: "bearing" }];
  const tiles = jointTiles(answer, lives, "hours");
  assert.deepEqual(tiles.map((t) => t.label), ["Joint reliability", "Both fail by t", "Product of each life's reliability",
    "Product of each life's failure probability"]);
  assert.equal(tiles[1].value, "12.1%");
  assert.match(tiles[1].hint, /^≤ 14\.2% · 90% one-sided$/);
  assert.equal(tiles[3].value, "6.44%");
  assert.equal(jointTiles({ ...answer, at: [1, 2, 3], each: [0.9, 0.9, 0.9] }, [], "")[1].label, "All fail by t");
  const rows = eachLifeRows(answer, lives, "hours");
  assert.deepEqual(rows[0], { life: "seal", at: "4,000 hours", reliability: "62.8%", failure: "37.2%" });
  // An older answer (no joint failure) keeps the earlier tiles and no rows.
  const { all_fail, ...old } = answer;
  assert.equal(jointTiles(old, lives)[2].label, "seal reliability");
  assert.deepEqual(eachLifeRows(old, lives), []);
});
