// Run with: node --test src/
import { test } from "node:test";
import assert from "node:assert/strict";
import {
  SHARED_SHAPE_NOTE, answerFigure, answerParts, baseLevels, bothWaysRows, chartRow, countsSummary, sharesShape, curveSummary, dataWords, effectText, forestRows, hazardShape, modelTabs,
  groupTestWords, intervalLevel, listN, nextTabIndex, oddUnits, ppSummary, ratioSign, resolveTab, sharedFigures, termName,
} from "./modelFrame.js";

const labels = (tabs) => tabs.map((t) => t.label);
const fns = { curves: { x: [0, 1], sf: [1, 0.5] }, life_path: "/api/models/x/life" };
const weibull = {
  kind: "distribution", distribution: "Weibull", distribution_id: "weibull", unit: "Hours", n: 30,
  params: [{ name: "alpha", value: 1435, ci: [1234, 1669] }, { name: "beta", value: 2.495, ci: [1.876, 3.319] }],
  plot: { scatter: {} }, functions: fns, randomness: { verdict: "wear_out" },
  life: { confidence: 0.9, b_lives: [{ label: "B10", value: 582.37, lower: 467.25 }], mttf: { value: 1273.2, lower: 1151 } },
  split: { failed: 30, running: 0, other: 0 },
};

test("every kind of model gets the approved tabs, in order", () => {
  assert.deepEqual(labels(modelTabs(weibull)),
    ["Probability plot", "Calculator", "Model characteristics", "Diagnostics", "Data"]);
  assert.deepEqual(labels(modelTabs({ kind: "nonparametric", functions: fns, estimate: {} })),
    ["Survival curve", "Calculator", "Model characteristics", "Data"]);
  assert.deepEqual(labels(modelTabs({ kind: "flexible", functions: fns, life: {} })),
    ["Survival curve", "Calculator", "Model characteristics", "Diagnostics", "Data"]);
  assert.deepEqual(labels(modelTabs({ kind: "discrete", functions: fns, counts: { k: [1] } })),
    ["Chance by count", "Calculator", "Model characteristics", "Diagnostics", "Data"]);
  assert.deepEqual(labels(modelTabs({ kind: "regression", functions: fns })),
    ["Effects", "Calculator", "Model characteristics", "Diagnostics", "Data"]);
  assert.deepEqual(labels(modelTabs({ kind: "regression", functions: fns, tvc: {} })),
    ["Effects", "Calculator", "Model characteristics", "Diagnostics", "Data"]);
  // Condition and life: no Fleet tab.
  assert.deepEqual(labels(modelTabs({ kind: "joint" })), ["Risk now", "Calculator", "Effects", "Diagnostics", "Data"]);
  // Risk now stays for every account, Maintenance on or off: the Explorer scores only
  // positions on the asset tree, so a dataset's own running units are scored here.
  assert.deepEqual(labels(modelTabs({ kind: "joint" }, { riskNow: false })), ["Risk now", "Calculator", "Effects", "Diagnostics", "Data"]);
  assert.equal(resolveTab(modelTabs({ kind: "joint" }), "risk"), "risk");
  assert.equal(resolveTab(modelTabs({ kind: "joint" }), undefined), "risk");
});

test("a tab that doesn't apply is left out, and a one-view model has none", () => {
  // Made from parameters: no data, so no plot and nothing to check.
  assert.deepEqual(labels(modelTabs({ ...weibull, plot: null, params_only: true })),
    ["Calculator", "Model characteristics", "Data"]);
  // A regression saved without functions has no calculator.
  assert.deepEqual(labels(modelTabs({ kind: "regression" })), ["Effects", "Diagnostics", "Data"]);
  assert.deepEqual(modelTabs({ kind: "per_demand" }), []);
  // Competing risks: Effects only with covariates, the Calculator only with
  // stored curves.
  const cr = { kind: "competing_risks", curves: { x: [0, 1] } };
  assert.deepEqual(labels(modelTabs(cr)), ["Failure modes", "Calculator", "Diagnostics", "Data"]);
  assert.deepEqual(labels(modelTabs({ ...cr, regression: { coefficients: [{ cause: "a", covariate: "z" }] } })),
    ["Failure modes", "Effects", "Calculator", "Diagnostics", "Data"]);
  assert.deepEqual(labels(modelTabs({ kind: "competing_risks" })), ["Failure modes", "Diagnostics", "Data"]);
  // Two modes or more: each mode's own life, and with one eliminated.
  const lives = { ...cr, own_lives: [{ cause: "a" }, { cause: "b" }], eliminated: [{ cause: "a" }, { cause: "b" }] };
  assert.deepEqual(labels(modelTabs(lives)), ["Failure modes", "Life by mode", "Calculator", "Diagnostics", "Data"]);
  assert.deepEqual(labels(modelTabs({ ...lives, eliminated: [] })), ["Failure modes", "Calculator", "Diagnostics", "Data"]);
  // Its old tab ids still open the tab that holds them.
  assert.equal(resolveTab(modelTabs(cr), "cif"), "modes");
  assert.equal(resolveTab(modelTabs({ ...cr, regression: { coefficients: [{}] } }), "coef"), "effects");
  for (const r of [weibull, { kind: "joint" }, { kind: "regression", functions: fns }]) {
    assert.ok(modelTabs(r).length <= 6);
  }
});

test("old tab ids and names in links open the tab that holds them now", () => {
  const tabs = modelTabs({ kind: "regression", functions: fns });
  assert.equal(resolveTab(tabs, "coef"), "effects");
  assert.equal(resolveTab(tabs, "gof"), "diag");
  assert.equal(resolveTab(tabs, "check"), "diag");
  assert.equal(resolveTab(tabs, "Calculator"), "calc");
  assert.equal(resolveTab(tabs, "model characteristics"), "chars");
  assert.equal(resolveTab(tabs, "nonsense"), "effects");
  assert.equal(resolveTab(tabs, null), "effects");
  assert.equal(resolveTab([], "calc"), null);
});

test("the arrow keys move between tabs and wrap round", () => {
  assert.equal(nextTabIndex("ArrowRight", 0, 5), 1);
  assert.equal(nextTabIndex("ArrowRight", 4, 5), 0);
  assert.equal(nextTabIndex("ArrowLeft", 0, 5), 4);
  assert.equal(nextTabIndex("Home", 3, 5), 0);
  assert.equal(nextTabIndex("End", 0, 5), 4);
  assert.equal(nextTabIndex("Enter", 0, 5), null);
});

test("the answer line gives the distribution, the shape, B10 with its bound, the mean and the data", () => {
  assert.deepEqual(answerParts(weibull, { saved: "saved 3 min ago" }), [
    "Weibull", "shape β 2.50 (1.88 to 3.32, 95% two-sided)", "B10 582 hours (at least 467, 90% one-sided)", "mean 1,270 hours (at least 1,150, 90% one-sided)", "30 failed",
    "saved 3 min ago",
  ]);
});

test("a fit with no finite maximum quotes no headline figures (ANA-DAT-01)", () => {
  const runaway = { ...weibull, no_finite_maximum: { maximum: "no finite maximum", parameters: ["gamma"] } };
  const parts = answerParts(runaway);
  assert.deepEqual(parts, ["Weibull", "no finite estimate", "30 failed"]);
  assert.ok(!parts.some((p) => /β|B10|mean/.test(p)));
});

test("a mean past the data's oldest age says so in the answer line", () => {
  const far = { ...weibull, data_range: { first_failure: 100, last_seen: 900 } };
  assert.ok(answerParts(far).includes("mean 1,270 hours (at least 1,150, 90% one-sided), past the data's oldest age of 900 hours"));
  assert.ok(answerParts({ ...weibull, data_range: { last_seen: 5000 } }).includes("mean 1,270 hours (at least 1,150, 90% one-sided)"));
});

test("a constant rate leads with the rate as it's quoted, with its interval", () => {
  const rate = { kind: "distribution", distribution: "Exponential", distribution_id: "exponential", unit: "Hours",
    params: [{ name: "failure_rate", value: 1.209e-6, ci: [6.78e-7, 2.001e-6] }], ci_level: 0.9, life: { confidence: 0.9, b_lives: [] } };
  assert.equal(answerParts(rate)[1], "1,209 FIT (678 to 2,001, 90% two-sided)");
  // No interval (a rate typed in): the figure alone. Not a unit of time: no FIT.
  assert.equal(answerParts({ ...rate, params: [{ name: "failure_rate", value: 1e-6 }] })[1], "1,000 FIT");
  assert.ok(!answerParts({ ...rate, unit: "cycles" }).some((p) => /FIT|per million/.test(p)));
});

test("no mean life where it can be infinite", () => {
  const lfp = { ...weibull, extras: { p: 0.6 }, life: { ...weibull.life, mttf: { value: null } } };
  assert.ok(!answerParts(lfp).some((p) => p.startsWith("mean")));
});

test("other kinds answer in their own terms", () => {
  assert.deepEqual(answerParts({ kind: "per_demand", per_demand: { p: 0.0075, ci: [0.00155, 0.0218], reliability: 0.9925,
    demands: 400, failures: 3 } }), ["chance of a failure or finding per check or demand 0.75% (0.155% to 2.18%, 95% two-sided)", "reliability 99.25%", "3 failures or findings in 400 checks or demands"]);
  // One finding in 46 checks: the range as the page's card has it, 11.5% and not 12%.
  assert.equal(answerParts({ kind: "per_demand", per_demand: { p: 1 / 46, ci: [0.00055, 0.11525], reliability: 45 / 46, method: "exact",
    confidence: 0.95, demands: 46, failures: 1 } })[0], "chance of a failure or finding per check or demand 2.17% (0.055% to 11.5%, 95% two-sided)");
  const joint = answerParts({ kind: "joint", n_items: 40, n_events: 22, n_running: 18, n_readings: 300,
    marker: "vibration", risk: [{ id: "P6", risk: [0.1, 0.92] }], horizons: { labels: ["7 days", "30 days"] }, fit_ok: true });
  assert.deepEqual(joint, ["40 units (22 failed, 18 running)", "300 readings of vibration",
    "highest risk: unit P6, 92% in the next 30 days"]);
  // Near certain reads as the Risk now table says it: "> 99.9%", not "100%".
  // The table set to a stretch of the reader's own: the line names that one.
  const own = answerParts({ kind: "joint", horizons: { labels: ["2,160 hours"] }, risk: [{ id: "GB-60", risk: [0.9999] }] },
    { ranked: { labels: ["1,000 hours"], col: 0, rows: [{ id: "GB-60", risk: [0.92] }, { id: "GB-53", risk: [0.86] }] } });
  assert.ok(own.includes("highest risk: unit GB-60, 92% in the next 1,000 hours"), own.join(" | "));
  const sure = answerParts({ kind: "joint", risk: [{ id: "P-19", risk: [0.5, 0.9999] }],
    horizons: { labels: ["30 days", "90 days"] } });
  assert.deepEqual(sure, ["highest risk: unit P-19, > 99.9% in the next 90 days"]);
  // ... for every account: the Risk now tab it points to is always there.
  assert.deepEqual(answerParts({ kind: "joint", risk: [{ id: "P-19", risk: [0.5, 0.9999] }],
    horizons: { labels: ["30 days", "90 days"] } }, { riskNow: false }), ["highest risk: unit P-19, > 99.9% in the next 90 days"]);
  // Every unit "> 99.9%" over 90 days: the headline ranks by and quotes the 30 days that tell them apart.
  assert.deepEqual(answerParts({ kind: "joint", risk: [{ id: "P-04", risk: [0.73, 0.9995] }, { id: "P-19", risk: [0.91, 0.9999] }],
    horizons: { labels: ["30 days", "90 days"] } }), ["highest risk: unit P-19, 91% in the next 30 days"]);
  const reg = answerParts({ kind: "regression", distribution: "Weibull PH", ratio_label: "hazard ratio", unit: "Hours",
    coefficients: [{ name: "temp_C", value: 0.138, ci: [0.093, 0.183] }, { name: "load", value: 0.5, ci: [-1, 2] }],
    validation: { available: true, concordance: { value: 0.868 } }, n: 32 });
  assert.equal(reg[0], "Weibull PH");
  assert.match(reg[1], /^load: hazard ratio 1.65 \(0.368 to 7.39, 95% two-sided\)$/);
  assert.equal(reg[2], "ranking 0.87 (Harrell's C)");
  assert.equal(reg[3], "32 observations");
  assert.deepEqual(answerParts({ kind: "nonparametric", distribution: "Kaplan-Meier", unit: "Months",
    metrics: { b10: 9 }, split: { failed: 18, running: 7 } }), ["Kaplan-Meier", "B10 9 months", "18 failed, 7 running"]);
  // By failure mode: the modes, the leading one at the horizon with its band,
  // any mode with its band, the data.
  const cr = {
    kind: "competing_risks", unit: "Hours", horizon: 5000, failed: 50, running: 22, ci_level: 0.9,
    causes: [
      { name: "bearing wear", failures: 29, at: { cif: 0.4, lower: 0.28, upper: 0.52 } },
      { name: "seal leak", failures: 15, at: { cif: 0.21, lower: 0.12, upper: 0.31 } },
    ],
    curves: { x: [0, 5000], all: [0, 0.69], all_lower: [0, 0.57], all_upper: [0, 0.8] },
  };
  assert.deepEqual(answerParts(cr), [
    "2 failure modes", "bearing wear 40% of units by 5,000 hours (28% to 52%, 90% two-sided)", "any mode 69% (57% to 80%, 90% two-sided)",
    "50 failed, 22 running",
  ]);
  const crReg = answerParts({ ...cr, regression: { model: "Fine-Gray" } });
  assert.equal(crReg[1], "Fine-Gray by mode");
});

test("the data in words", () => {
  assert.equal(dataWords({ n: 25 }, { failed: 18, running: 7, other: 0 }), "18 failed, 7 running");
  assert.equal(dataWords({ n: 1200 }), "1,200 observations");
  assert.equal(dataWords({}), null);
});

test("effects read as labelled ratios with their intervals", () => {
  const rows = forestRows({ kind: "regression", ratio_label: "hazard ratio",
    coefficients: [{ name: "temp_C", value: Math.log(1.0478), ci: [Math.log(1.0154), Math.log(1.0811)], covariate_unit: "°C" }] });
  assert.equal(rows[0].unit, "°C");
  assert.ok(Math.abs(rows[0].ratio - 1.0478) < 1e-9);
  assert.equal(effectText(rows[0]),
    "temp_C, per +1 °C: hazard ratio 1.05 (1.02 to 1.08, 95% two-sided); per +10 °C: 1.6");
  // No reading of the interval: an interval through 1 is just the numbers.
  assert.doesNotMatch(effectText({ name: "load", ratio: 1.6, lo: 0.4, hi: 7 }), /rule out|means/);
  // A life (AFT) model's ratio is labelled as a time ratio.
  assert.match(effectText({ name: "load", ratio: 0.5, lo: 0.4, hi: 0.6 }, "time ratio"), /^load, per \+1: time ratio 0\.5 /);
  // A category against its base level.
  assert.match(effectText({ name: "C(site)[T.B]", ratio: 2, lo: 1.2, hi: 3 }), /^site = B vs the base level: hazard ratio 2/);
  assert.match(effectText({ name: "C(site)[T.B]", ratio: 2, lo: 1.2, hi: 3, base: "A" }), /^site = B vs A: /);
  // Two groups: the ratio from each side, its range turned over with it. Three: the base level's only.
  const table = (levels) => ({ kind: "regression", ratio_label: "hazard ratio", effect: "hazard", ci_level: 0.9, base_levels: { route: "coastal" },
    coefficients: levels.map((l) => ({ name: `route[T.${l}]`, value: Math.log(0.5), ci: [Math.log(0.4), Math.log(0.8)] })) });
  assert.match(effectText(forestRows(table(["inland"]))[0]),
    /^route = inland vs coastal: hazard ratio 0\.5 \(0\.4 to 0\.8, .*\); coastal vs inland: 2 \(1\.25 to 2\.5, /);
  assert.doesNotMatch(effectText(forestRows(table(["inland", "mixed"]))[0]), /coastal vs/);
  assert.match(answerParts(table(["inland"])).join(" · "), /route = inland vs coastal: hazard ratio 0\.5 .*; coastal vs inland: 2 \(1\.25 to 2\.5, /);
  // The Effects tab gives each side a row of its own, the same size in the list and the chart.
  const both = bothWaysRows(forestRows(table(["inland"])));
  assert.deepEqual(both.map((r) => r.label), ["route = inland vs coastal", "route = coastal vs inland"]);
  assert.match(effectText(both[0]), /^route = inland vs coastal: hazard ratio 0\.5 \(0\.4 to 0\.8, [^;]*\)$/);
  assert.match(effectText(both[1]), /^route = coastal vs inland: hazard ratio 2 \(1\.25 to 2\.5, [^;]*\)$/);
  assert.equal(bothWaysRows(forestRows(table(["inland", "mixed"]))).length, 2);
  // An additive model has no ratio.
  const add = forestRows({ kind: "regression", coefficients: [{ name: "x", value: 0.002, ci: [0.001, 0.003] }] });
  assert.equal(add[0].additive, true);
  assert.equal(effectText(add[0]), "x, per +1: added failure rate 0.002 (0.001 to 0.003, 95% two-sided)");
  // The condition and life model's ratios are labelled the same way (not the server's sentence).
  const joint = forestRows({ kind: "joint", marker: "vibration", marker_unit: "mm/s",
    hazard_ratios: [{ name: "link", kind: "marker", hr: 3, lower: 2, upper: 4, text: "Each 1 unit higher vibration…" }] });
  assert.deepEqual([joint[0].name, joint[0].unit], ["vibration", "mm/s"]);
  assert.match(effectText(joint[0], "hazard ratio"), /^vibration, per \+1 mm\/s: hazard ratio 3 /);
});

test("an effect the data can't pin down shows its ratio with no range", () => {
  const [row] = forestRows({ kind: "regression", ratio_label: "hazard ratio", effect: "hazard", ci_level: 0.9,
    coefficients: [{ name: "dusty", value: 0, ci: [-9e7, 9e7] }] });
  assert.deepEqual([row.ratio, row.lo, row.hi], [1, null, null]);
  assert.doesNotMatch(effectText(row), /Infinity|∞|two-sided/);
});

test("the P-P check gives the largest gap in words", () => {
  const e = { x: [100, 200, 300], F: [0.1, 0.4, 0.7], model_F: [0.12, 0.3, 0.69] };
  const s = ppSummary(e, "Hours");
  assert.ok(Math.abs(s.gap - 0.1) < 1e-9);
  assert.equal(s.words, "Largest gap: 10 percentage points, at 200 hours (data 40%, model 30% failed).");
  assert.equal(curveSummary(e, "Hours").words, s.words);
  assert.match(ppSummary({ x: [1], F: [0.5], model_F: [0.5] }).words, /^Largest gap: 0 percentage points/);
  assert.equal(ppSummary(null), null);
});

test("a discrete fit's counts name the biggest difference", () => {
  const s = countsSummary({ k: [1, 2, 3], failed: [2, 5, 1], expected: [2.1, 2.5, 1.2] }, "Cycles");
  assert.equal(s.words, "Largest difference: at 2 cycles, 5 failed, model 2.5.");
});

test("a hazard rate's shape in words", () => {
  const x = Array.from({ length: 50 }, (_, i) => i + 1);
  assert.equal(hazardShape(x, x.map((t) => t * 0.01)).shape, "rising");
  assert.equal(hazardShape(x, x.map((t) => 1 / t)).shape, "falling");
  assert.equal(hazardShape(x, x.map(() => 0.2)).shape, "level");
  assert.equal(hazardShape(x, x.map((t) => (t - 25) ** 2 + 10)).shape, "bathtub");
  assert.equal(hazardShape([1, 2], [1, 2]), null);
});

test("units beyond ±2.5 on the deviance residuals are counted", () => {
  assert.equal(oddUnits({ y: [0.1, -1, 2] }).odd, 0);
  assert.ok(!("tone" in oddUnits({ y: [0.1, -1, 2] })));
  const some = oddUnits({ y: [3, -0.2, 0.5, 1, 0.1, 0, 0.2, 0.1, 0.3, 0.2, 0.1, 0.4, 0.2, 0.1, 0.3, 0.2, 0.1, 0.4, 0.3, 0.1, 0.2] });
  assert.equal(some.odd, 1);
  assert.equal(oddUnits({ y: [3, -3] }).words, "Units beyond ±2.5: 2 of 2");
});

test("a discrete model's chance at each count, read off its curve", async () => {
  const { pmfFromCurves } = await import("./modelFrame.js");
  // Geometric with p = 0.5 on a grid of quarter counts.
  const x = Array.from({ length: 17 }, (_, i) => i / 4);
  const ff = x.map((v) => (v < 1 ? 0 : 1 - 0.5 ** Math.floor(v)));
  assert.deepEqual(pmfFromCurves({ x, ff }), [{ k: 1, p: 0.5 }, { k: 2, p: 0.25 }, { k: 3, p: 0.125 }, { k: 4, p: 0.0625 }]);
  assert.deepEqual(pmfFromCurves(null), []);
});

// A Bayesian update (saved from the Fit dialog) says what it is on every tab: 90% credible
// intervals, never 95% confidence (UX review, Nov 2026).
const bayes = {
  ...weibull, method: "bayesian_update", credible_level: 0.9, gof: [], plot: null,
  params: [{ name: "alpha", value: 5.12, ci: [3.99, 6.6] }, { name: "beta", value: 3.03, ci: [2.33, 3.93] }],
  life: { confidence: 0.9, b_lives: [{ label: "B10", value: 2.5, lower: 1.9 }], mttf: { value: 4.6, lower: 3.9 } },
  split: { failed: 1, running: 1, other: 0 },
};

test("a Bayesian update: credible intervals at its level, Model characteristics, no Diagnostics", () => {
  assert.deepEqual(intervalLevel(bayes), { pct: 90, label: "90% credible", credible: true });
  assert.deepEqual(intervalLevel(weibull), { pct: 95, label: "95%", credible: false });
  assert.equal(intervalLevel({ method: "library" }).label, "Source's 5–95%");
  assert.deepEqual(labels(modelTabs(bayes)), ["Calculator", "Model characteristics", "Data"]);
  assert.deepEqual(labels(modelTabs({ ...bayes, plot: { scatter: {} } })),
    ["Probability plot", "Calculator", "Model characteristics", "Data"]);
  // Saved before it carried its life figures: the tab still shows (they come from the life path).
  assert.ok(labels(modelTabs({ ...bayes, life: undefined })).includes("Model characteristics"));
  const parts = answerParts(bayes);
  assert.ok(parts.includes("shape β 3.03 (2.33 to 3.93, 90% two-sided credible)"), parts.join(" | "));
  // Which of a posterior's figures the B10 is: the Calculator's curve is the average over it.
  assert.ok(parts.some((p) => /^posterior median B10 .* \(at least .*, 90% one-sided credible\)/.test(p)), parts.join(" | "));
  assert.ok(answerParts(weibull).some((p) => /^B10 /.test(p)));
});

test("the model list's n: none for a model made from parameters, data plus prior for an update", () => {
  assert.equal(listN({ n: 0, params_only: true }).text, "—");
  assert.equal(listN({ n: 1, method: "bayesian_update" }).text, "1 + prior");
  assert.equal(listN({ n: 1200 }).text, "1,200");
  assert.equal(listN({ n: 1200 }).title, undefined);
});

// SurPyval's AFT coefficient accelerates the clock: a positive β (dust)
// shortens the life. Numbers from a Weibull AFT fit to 300 conveyor idlers
// (dusty β = 0.4388; site North β = -0.2807 against East).
const aft = {
  kind: "regression", effect: "aft", ratio_label: "time ratio", ci_level: 0.9,
  coefficients: [
    { name: "dusty", value: 0.4388, ci: [0.3, 0.58], ratio: Math.exp(0.4388) },
    { name: "site[T.North]", value: -0.2807, ci: [-0.44, -0.12] },
  ],
  functions: { covariates: [{ name: "dusty", type: "number" }, { name: "site", type: "category", options: ["East", "North"] }] },
};

test("an AFT time ratio is what the life is multiplied by: dust shortens it", () => {
  const [dusty, north] = forestRows(aft);
  // The stored exp(β) of a model saved before is ignored: worked out from β.
  assert.ok(Math.abs(dusty.ratio - Math.exp(-0.4388)) < 1e-12);
  assert.ok(dusty.ratio < 1 && dusty.lo < dusty.hi && dusty.hi < 1);
  assert.ok(Math.abs(dusty.lo - Math.exp(-0.58)) < 1e-12);
  assert.equal(effectText(dusty, "time ratio"), "dusty, per +1: time ratio 0.645 (0.56 to 0.741, 90% two-sided)");
  assert.ok(north.ratio > 1);
  assert.match(effectText(north, "time ratio"), /^site = North vs East: time ratio 1\.32 \(/);
  assert.equal(north.label, "site = North vs East");
});

test("a PO odds ratio is on the odds of having failed; a hazard ratio keeps its sign", () => {
  const po = forestRows({ kind: "regression", effect: "odds", ratio_label: "odds ratio",
    coefficients: [{ name: "dusty", value: -1.26, ci: [-1.6, -0.9] }] });
  assert.ok(po[0].ratio > 1);
  assert.match(effectText(po[0], "odds ratio"), /: odds ratio 3\.53 /);
  assert.equal(ratioSign({ effect: "hazard", ratio_label: "hazard ratio" }), 1);
  // A result saved with only its label.
  assert.equal(ratioSign({ ratio_label: "time ratio" }), -1);
});

test("a category's base level is named, from the payload or the calculator's levels", () => {
  assert.deepEqual(baseLevels(aft), { site: "East" });
  assert.deepEqual(baseLevels({ base_levels: { site: "Mine" } }), { site: "Mine" });
  assert.deepEqual(termName("C(site)[T.B]"), { label: "site = B", categorical: true, variable: "site", level: "B" });
  assert.equal(termName("`belt site`[T.B]").variable, "belt site");
});

test("effects over the data's range when +1 misleads (load spans 0.5 to 0.9)", () => {
  const r = {
    kind: "regression", effect: "ph", ratio_label: "hazard ratio",
    coefficients: [{ name: "load", value: Math.log(205), ci: [Math.log(20), Math.log(2000)] },
                   { name: "dusty", value: Math.log(1.5), ci: [Math.log(1.1), Math.log(2)] }],
    functions: { covariates: [{ name: "load", type: "number", default: 0.7, min: 0.5, max: 0.9 },
                              { name: "dusty", type: "number", default: 0, min: 0, max: 1, flag: true }] },
  };
  const [load, dusty] = forestRows(r);
  assert.deepEqual(load.range, [0.5, 0.9]);
  assert.equal(dusty.range, null);
  const text = effectText(load, "hazard ratio");
  assert.match(text, /^load, per \+1: hazard ratio 205/);
  // 205 ** 0.4 = 8.41: across the data's range, not per +1.
  assert.match(text, /; across 0\.5 to 0\.9: 8\.41 \(3\.31 to 20\.9, \d+% two-sided\)/);
  assert.doesNotMatch(effectText(dusty, "hazard ratio"), /across/);
});

test("a joint model's rate-of-change effect keeps its own label and unit", () => {
  const rows = forestRows({ kind: "joint", marker: "vibration", marker_unit: "mm/s", hazard_ratios: [
    { name: "slope_effect", kind: "marker", hr: 3, lower: 2, upper: 4, text: "t", label: "Rate of change of vibration", unit: "mm/s per day" },
    { name: "marker_effect", kind: "marker", hr: 2, lower: 1.5, upper: 2.5, text: "u" },
  ] });
  assert.deepEqual(rows.map((r) => [r.name, r.unit]), [["Rate of change of vibration", "mm/s per day"], ["vibration", "mm/s"]]);
  assert.ok(answerParts({ kind: "joint", link: "slope", link_label: "Rate of change" }).includes("risk follows its rate of change"));
  assert.ok(!answerParts({ kind: "joint", link: "value", link_label: "Level" }).some((p) => String(p).includes("follows")));
});

test("a regression on one grouping column names the log-rank test in its answer line", () => {
  const g = { p_value: 0.01808, significant: true };
  assert.equal(groupTestWords(g), "log-rank test p = 0.018");
  assert.equal(groupTestWords({ p_value: 0.31, significant: false }), "log-rank test p = 0.31");
  assert.equal(groupTestWords(null), null);
  const r = { kind: "regression", distribution: "Weibull PH", ratio_label: "hazard ratio", coefficients: [], group_test: g };
  assert.ok(answerParts(r).includes("log-rank test p = 0.018"));
});

test("a parametric regression's coefficient p-value reaches the effects", () => {
  const r = { kind: "regression", ratio_label: "hazard ratio", coefficients: [{ name: "design[T.B]", value: -0.818, ci: [-1.37, -0.27], se: 0.334, p: 0.0142 }] };
  assert.equal(forestRows(r)[0].p, 0.0142);
});

test("the forest chart draws a number across its data's range, so a small per-unit effect shows", () => {
  const temp = { name: "temp_C", label: "temp_C", ratio: 1.148, lo: 1.106, hi: 1.191, unit: "°C", range: [60, 100] };
  const c = chartRow(temp);
  assert.equal(c.across, true);
  assert.ok(Math.abs(c.ratio - 1.148 ** 40) < 1e-6 * c.ratio);
  assert.ok(c.lo < c.ratio && c.ratio < c.hi);
  assert.equal(c.label, "temp_C (60 to 100 °C)");
  // A category, or a number with no range, is drawn as it is.
  assert.equal(chartRow({ name: "site[T.B]", ratio: 0.7 }).across, false);
  assert.equal(chartRow({ name: "x", ratio: 2 }).ratio, 2);
});

test("a regression with a shape says the shape is shared, beside its life figures", () => {
  const ph = { kind: "regression", params: [{ name: "alpha" }, { name: "beta" }] };
  assert.equal(sharesShape(ph), true);
  assert.equal(sharesShape({ ...ph, params: [{ name: "lambda" }] }), false);
  assert.equal(sharesShape({ ...ph, tvc: {} }), false);
  assert.equal(sharesShape({ kind: "distribution", params: ph.params }), false);
  assert.match(SHARED_SHAPE_NOTE, /can differ from a fit to one group/);
});

test("a share that can ever fail is in the headline, and a B10 past it is never reached", () => {
  const r = { kind: "distribution", distribution: "Weibull", distribution_id: "weibull", unit: "Hours", params_only: true,
    params: [{ name: "alpha", value: 150 }, { name: "beta", value: 0.7 }], extra_params: [{ name: "p (max fraction failing)", value: 0.03 }],
    life: { bounds_note: "none", b_lives: [{ label: "B1", value: 40 }, { label: "B10", value: null }] } };
  const parts = answerParts(r);
  assert.ok(parts.includes("3% can ever fail"), parts.join(" · "));
  assert.ok(parts.includes("B10 never reached"), parts.join(" · "));
});

test("a model whose life was scaled for its conditions carries the factor, and that it's assumed", async () => {
  const { lifeFactorFact } = await import("./modelFrame.js");
  assert.equal(lifeFactorFact({}), null);
  assert.equal(lifeFactorFact({ adjusted: { hazard_ratio: 1.5 } }), null); // a ratio has its own row
  assert.deepEqual(lifeFactorFact({ adjusted: { life_scale: 8, total_life_scale: 8, reason: "Rate doubles every 10 °C" } }),
    { key: "life-factor", label: "Life factor", value: "×8, assumed", bound: "Rate doubles every 10 °C" });
});

test("a plain fit made from one failure: the counts, not the shape, the B10 and the mean", () => {
  const one = { ...weibull, n: 46, split: { failed: 0, running: 45, other: 1 } };
  assert.deepEqual(answerParts(one), ["Weibull", "1 found failed, 45 running"]);
  // Two failures, or a prior beside the one: the figures as usual.
  assert.ok(answerParts({ ...one, split: { failed: 1, running: 45, other: 1 } }).length > 3);
  assert.ok(answerParts({ ...one, method: "bayesian_update" }).length > 3);
});

test("a phrase of the answer line splits into its figure and its range", () => {
  assert.deepEqual(answerFigure("B10 582 hours (at least 467, 90% one-sided)"), ["B10 582 hours", "at least 467, 90% one-sided", ""]);
  assert.deepEqual(answerFigure("mean 1,270 hours (at least 1,150, 90% one-sided), past the data's oldest age of 900 hours"),
    ["mean 1,270 hours", "at least 1,150, 90% one-sided", ", past the data's oldest age of 900 hours"]);
  // No figure before the bracket, no bracket, or several: the phrase stays whole.
  for (const p of ["Crow-AMSAA (NHPP)", "11 failed, 4 running", "record ends at the last failure (983 days): failure-terminated",
    "inland vs coastal: 0.5 (0.4 to 0.6); coastal vs inland: 2 (1.6 to 2.5)", null]) assert.equal(answerFigure(p), null);
});

test("a shared page names the lives in words, and keeps the rest for the line under them", () => {
  const { stats, rest } = sharedFigures(["Weibull", "shape β 3.62 (2.1 to 5.2, 90% two-sided)", "B10 2,810 hours (at least 2,180, 90% one-sided)",
    "mean 4,710 hours (at least 4,170, 90% one-sided)", "9 failed, 3 running"]);
  assert.deepEqual(stats, [
    { label: "1 in 10 failed by (B10 life)", value: "2,810 hours", hint: "at least 2,180, 90% one-sided" },
    { label: "Average life (mean)", value: "4,710 hours", hint: "at least 4,170, 90% one-sided" }]);
  assert.deepEqual(rest, ["Weibull", "shape β 3.62 (2.1 to 5.2, 90% two-sided)", "9 failed, 3 running"]);
  // A life that isn't a figure stays as it's said.
  assert.deepEqual(sharedFigures(["B10 never reached"]), { stats: [], rest: ["B10 never reached"] });
});
