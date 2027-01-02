// Run with: node --test src/
import { test } from "node:test";
import assert from "node:assert/strict";
import {
  processBLife, processLabel,
  bLives, bandLevel, bandWords, chanceText, crossingCsvRows, degradationAnswer, degradationTabs, hasResiduals, itemsWords, leftOutWords, lowerBoundWords, meanAnswer,
  lifeBoundLevel, oneSidedLevel,
  pathParams, pathRanking, reliabilityAt, resolveDegradationTab, routesCheck, scatterCheck, timeAtReliability, crossingRows, notHeading, pathChosenText, rateAtLast, rateUnit
} from "./degradationFrame.js";

// A straight-line curve from 1 at t = 0 to 0 at t = 1000, with a band 0.1
// either side (clipped), at 90%.
const x = Array.from({ length: 101 }, (_, i) => i * 10);
const sf = x.map((t) => 1 - t / 1000);
const curves = {
  x, sf, alpha_ci: 0.1,
  lower: sf.map((v) => Math.max(0, v - 0.1)),
  upper: sf.map((v) => Math.min(1, v + 0.1)),
};
const unit = (id, residuals, censored = false) => ({
  id, censored, scatter: { x: [100, 200, 300], y: [1, 2, 3] }, line: { x: [100, 300], y: [1, 3] },
  pseudo_failure_time: 800, ...(residuals ? { residuals } : {}),
});
const results = {
  kind: "degradation", threshold: 8, unit: "Hours", measurement_unit: "mm", n_units: 3, n_measurements: 9,
  path_model: { id: "linear", name: "Linear", n_params: 2, param_names: ["a", "b"] },
  path_selection: [
    { id: "linear", name: "Linear", aicc: -240 },
    { id: "quadratic", name: "Quadratic", aicc: -224 },
    { id: "power", name: "Power", aicc: -191 },
  ],
  measurement_var: 0.01,
  path_param_mean: [0.6, 0.0012],
  units: [unit("A", [0.05, -0.1, 0.05]), unit("B", [0.02, 0.01, -0.03]), unit("C", [0, 0.3, -0.3], true)],
  life_model: {
    distribution: "Weibull", distribution_id: "weibull",
    params: [{ name: "alpha", value: 6345 }, { name: "beta", value: 7.5 }], mean: 5957.8, curves,
  },
};
const labels = (tabs) => tabs.map((t) => t.label);

test("a degradation model gets the approved tabs, leaving out what has nothing to show", () => {
  assert.deepEqual(labels(degradationTabs(results, { modelId: "m1" })),
    ["Paths", "Calculator", "Model characteristics", "Diagnostics", "Data"]);
  // A shared page (no model to ask) still has the residuals and the path comparison.
  assert.deepEqual(labels(degradationTabs(results)),
    ["Paths", "Calculator", "Model characteristics", "Diagnostics", "Data"]);
  // An older fit with a chosen path, no residuals, shared: nothing to check.
  const old = { ...results, path_selection: null, units: [unit("A")] };
  assert.deepEqual(labels(degradationTabs(old)), ["Paths", "Calculator", "Model characteristics", "Data"]);
  // No curve and no mean: the paths and the data only.
  const bare = { ...old, life_model: { distribution: "Weibull", mean: null, curves: null } };
  assert.deepEqual(labels(degradationTabs(bare)), ["Paths", "Data"]);
});

test("old tab names open the tab that holds them now", () => {
  const tabs = degradationTabs(results, { modelId: "m1" });
  assert.equal(resolveDegradationTab(tabs, "rel"), "calc");
  assert.equal(resolveDegradationTab(tabs, "Induced life"), "diag");
  assert.equal(resolveDegradationTab(tabs, "chars"), "chars");
  assert.equal(resolveDegradationTab(tabs, "nonsense"), "paths");
  assert.equal(resolveDegradationTab(tabs, null), "paths");
});

test("the curve is read at a time and at a reliability, with the band's ends", () => {
  const r = reliabilityAt(curves, 250);
  assert.ok(Math.abs(r.value - 0.75) < 1e-9);
  assert.ok(Math.abs(r.lower - 0.65) < 1e-9);
  assert.ok(Math.abs(r.upper - 0.85) < 1e-9);
  assert.equal(r.bound, null); // curves from before the rule: no one-sided curve
  // With the one-sided curve, the stated bound is read off it (between the band's lower end and the value).
  const one = reliabilityAt({ ...curves, life_lower: curves.lower.map((v, i) => (v + curves.sf[i]) / 2), life_level: 0.9 }, 250);
  assert.ok(Math.abs(one.bound - 0.7) < 1e-9 && one.bound > one.lower && one.bound < one.value);
  assert.deepEqual(reliabilityAt(curves, 5000), { value: null, lower: null, upper: null, beyond: true });
  assert.equal(reliabilityAt(curves, -1), null);
  assert.equal(reliabilityAt(curves, "x"), null);

  const t = timeAtReliability(curves, 0.9);
  assert.ok(Math.abs(t.value - 100) < 1e-9);
  assert.ok(Math.abs(t.lower - 0) < 1e-9); // the lower curve starts at 0.9
  assert.ok(Math.abs(t.upper - 200) < 1e-9);
  assert.equal(timeAtReliability(curves, 1), null);

  const b = bLives(curves);
  assert.deepEqual(b.map((r) => r.label), ["B1", "B5", "B10", "B50"]);
  assert.ok(Math.abs(b[3].value - 500) < 1e-9);
  assert.equal(bandLevel(curves), 90);
  assert.equal(bandLevel({}), 90);
  assert.equal(bandWords({ value: 500, lower: 400, upper: 600 }, 90), "90% band 400–600");
  assert.equal(bandWords({ value: 500, lower: 400, upper: null }, 95), "≥ 400 · 97.5% one-sided");
  // The lower end of a two-sided band is a one-sided bound at the higher level.
  assert.equal(oneSidedLevel(90), 95);
  // lowerBoundWords takes the one-sided level itself.
  assert.equal(lowerBoundWords({ value: 500, lower: 400, upper: 600 }, 90), "≥ 400 · 90% one-sided");
  assert.equal(lifeBoundLevel(curves), 95); // no one-sided curve: the 90% band's lower end

  assert.equal(lowerBoundWords({ value: 500, lower: null, upper: 600 }, 90), "");
});

test("the answer line: the path, the life, B10 with its band, the mean and the data", () => {
  const parts = degradationAnswer(results, { saved: "saved just now" });
  assert.deepEqual(parts, [
    "Linear path to 8 mm",
    "first item, A: 800 hours",
    "Weibull life",
    "a new item's B10 100 hours (at least 0, 95% one-sided)",
    "mean 5,960 hours",
    "3 items, 9 readings, 1 not heading to the threshold",
    "saved just now",
  ]);
  assert.equal(itemsWords({ n_units: 1, units: [] }), "1 item");
  // No finite mean: left out of the line.
  const noMean = { ...results, life_model: { ...results.life_model, mean: null } };
  assert.ok(!degradationAnswer(noMean).some((p) => p.startsWith("mean")));
  assert.equal(meanAnswer(noMean).kind, "none");
  // SurPyval warned the between-unit covariance is on its boundary (CMA-J08): B10's bound is marked.
  const clipped = degradationAnswer({ ...results, bounds_caveat: "…" });
  assert.equal(clipped[4], "life bounds unreliable: the readings scatter too much");
  assert.equal(clipped[3], "a new item's B10 100 hours (at least 0, 95% one-sided)");
});

test("the life-bound caveat sits beside every life bound on the page (CMA-J08)", async () => {
  const { readFileSync } = await import("node:fs");
  const view = readFileSync(new URL("./components/DegradationResultView.jsx", import.meta.url), "utf8");
  const tab = (from, to) => view.slice(view.indexOf(from), view.indexOf(to));
  assert.match(tab("function PathsTab", "function DesignLife"), /<BoundsCaveat r=\{r\} \/>/);
  assert.match(tab("function CalculatorTab", "function BandInput"), /<BoundsCaveat r=\{r\} \/>/);
  assert.match(tab("function CharsTab", "// ---- Diagnostics"), /<BoundsCaveat r=\{r\} \/>/);
  assert.match(view, /r\.against_wear/);
});

test("the path's parameters by name, falling back to letters", () => {
  assert.deepEqual(pathParams(results), [{ name: "a", value: 0.6 }, { name: "b", value: 0.0012 }]);
  assert.deepEqual(pathParams({ path_param_mean: [1, 2, 3] }).map((p) => p.name), ["a", "b", "c"]);
});

test("do the two routes to a life agree?", () => {
  const close = routesCheck({ available: true, median: 5000, life_median: 5200 }, "Hours");
  assert.ok(!("tone" in close));
  assert.match(close.words, /^Median by the path model: 5,000 hours · by the crossing times: 5,200 hours · gap: /);
  const far = routesCheck({ available: true, median: 5000, life_median: 8000 }, "Hours");
  assert.doesNotMatch(far.words, /Yes|Not closely|Check/);
  assert.equal(routesCheck({ available: false }), null);
  assert.equal(routesCheck({ available: true, median: 5000, life_median: null }), null);
});

test("which path shape fits best?", () => {
  const r = pathRanking(results);
  assert.equal(r.rows[0].name, "Linear");
  assert.ok(r.rows[0].current);
  assert.equal(r.words, "Lowest AICc: Linear.");
  assert.equal(pathRanking({ ...results, path_selection: [results.path_selection[0]] }), null);
});

test("do the readings scatter evenly about each path?", () => {
  assert.ok(hasResiduals(results));
  const s = scatterCheck(results); // σ = 0.1: two readings at ±0.3 are beyond 2.5 σ
  assert.equal(s.odd, 2);
  assert.equal(s.n, 9);
  assert.ok(!("tone" in s));
  assert.equal(s.words, "Readings beyond 2.5 σ of their item's path: 2 of 9 (σ = 0.1 mm).");
  const tidy = { ...results, units: results.units.slice(0, 2) };
  assert.equal(scatterCheck({ ...results, units: [unit("A")] }), null);
  assert.equal(scatterCheck({ ...tidy, measurement_var: 0 }).odd, 0);
});

test("life bounds come off the 90% one-sided curve where the curves carry it", () => {
  const withLife = { ...curves, life_lower: curves.x.map((x, i) => Math.max(0, curves.lower[i] + 0.05)), life_level: 0.9 };
  assert.equal(lifeBoundLevel(withLife), 90);
  const t = timeAtReliability(withLife, 0.9);
  const plain = timeAtReliability(curves, 0.9);
  assert.ok(t.lower >= plain.lower); // a one-sided 90% bound sits inside the two-sided band's lower end
  assert.equal(t.bandLower, plain.lower);
  assert.match(degradationAnswer({ life_model: { curves: withLife } }).join(" "), /, 90% one-sided\)/);
});


test("processAnswer: a wear process to its limit, B10 with its 90% one-sided lower bound, the mean", () => {
  const r = {
    model_type: "process", process: "gamma", threshold: 6, measurement_unit: "mm", unit: "landings",
    life: { mean: 7181.6, b_lives: [{ p: 0.5, value: 7177 }, { p: 0.1, value: 6647.4, lower: 6395.7, level: 0.9 }] },
  };
  const parts = degradationAnswer(r, { saved: "saved just now" });
  assert.equal(parts[0].startsWith("Gamma wear to "), true);
  assert.match(parts[1], /^a new item's B10 6,650 landings \(at least 6,400, 90% one-sided\)$/);
  assert.match(parts[2], /^mean 7,180 landings$/);
  assert.equal(parts[3], "saved just now");
  assert.equal(processLabel({ process: "wiener" }), "Wiener wear");
  assert.equal(processBLife(r, 0.5).value, 7177);
});

test("unfitted path shapes aren't ranked as 0, and Best's rule is said (CMA-J01, J03, J06)", async () => {
  const { pathChosenText } = await import("./degradationFrame.js");
  // The tank-floor plates (CMA-J06): readings at t = 0, so Power and friends have no AICc (null).
  const plates = {
    path_model: { id: "exponential", name: "Exponential" },
    path_selection: [
      { id: "exponential", name: "Exponential", aicc: 58.63 },
      { id: "linear", name: "Linear", aicc: 59.54 },
      { id: "power", name: "Power", aicc: null, not_fitted: "not defined at time 0, and there are readings there" },
    ],
  };
  const r = pathRanking(plates);
  assert.equal(r.words, "Lowest AICc: Exponential.");
  assert.deepEqual(r.rows.map((x) => [x.name, x.delta == null ? null : Math.round(x.delta * 100) / 100]),
    [["Exponential", 0], ["Linear", 0.91], ["Power", null]]);
  assert.equal(r.rows[2].notFitted, "not defined at time 0, and there are readings there");
  assert.equal(pathChosenText(plates), "the lowest AICc of the path shapes");
  // The quadratic turned back for S0 (CMA-J01): left out, and the line and the rule say so.
  const walls = {
    path_model: { id: "offset-exponential", name: "Offset Exponential" },
    path_selection: [{ id: "quadratic", name: "Quadratic", aicc: -376.4 }, { id: "offset-exponential", name: "Offset Exponential", aicc: -360.7 }],
    path_choice: { left_out: [{ id: "quadratic", name: "Quadratic", items: ["S0"] }], flagged: [] },
  };
  const w = pathRanking(walls);
  assert.equal(w.words, "Lowest AICc: Quadratic. Used: Offset Exponential, the lowest whose paths keep heading to the threshold.");
  assert.deepEqual(w.rows[0].turnsBack, ["S0"]);
  assert.match(pathChosenText(walls), /^the lowest AICc of the path shapes whose paths keep heading to the threshold \(Quadratic left out: its path turns back before the threshold for S0\)$/);
});

test("each B-life's lower bound is the 90% one-sided one, the same as the design life (REN-J02, MNE-J03)", () => {
  // Straight-line curves on 0..200: the estimate falls 1 → 0, the two-sided band's lower end
  // 1 → 0 by 100, the one-sided 90% curve 1 → 0 by 125. R = 0.9 (B10): estimate 20,
  // band's lower end 10, one-sided 12.5. The B-lives table gives 12.5 (≥ 12.5 · 90% one-sided),
  // never the band's 10, so B10 carries one lower bound on the whole page.
  const x = [0, 100, 125, 200];
  const c = {
    x, sf: x.map((t) => 1 - t / 200), lower: x.map((t) => Math.max(0, 1 - t / 100)),
    upper: x.map(() => 1), life_lower: x.map((t) => Math.max(0, 1 - t / 125)), life_level: 0.9, alpha_ci: 0.1,
  };
  const b10 = bLives(c).find((b) => b.label === "B10");
  assert.ok(Math.abs(b10.value - 20) < 1e-9);
  assert.ok(Math.abs(b10.lower - 12.5) < 1e-9);
  assert.ok(Math.abs(b10.bandLower - 10) < 1e-9);
  assert.equal(lifeBoundLevel(c), 90);
  assert.equal(lowerBoundWords(b10, lifeBoundLevel(c)), "≥ 12.5 · 90% one-sided");
});

test("the Model characteristics tab shows no two-sided B-life band", async () => {
  const { readFileSync } = await import("node:fs");
  const view = readFileSync(new URL("./components/DegradationResultView.jsx", import.meta.url), "utf8");
  const chars = view.slice(view.indexOf("function CharsTab"), view.indexOf("// ---- Diagnostics"));
  assert.doesNotMatch(chars, /bandLower|band's lower end is the/);
  assert.match(chars, /side: "lower", level: os/);
});

test("the two crossing figures say what each is based on (CMA-J01)", async () => {
  const { readFileSync } = await import("node:fs");
  const view = readFileSync(new URL("./components/DegradationCrossings.jsx", import.meta.url), "utf8");
  const tracking = readFileSync(new URL("./views/StrategyTracking.jsx", import.meta.url), "utf8");
  assert.match(view, />Best estimate <ColumnTip about="Best estimate">\{BEST\}<.*>At least \(90%\)<\/th>/);
  assert.match(view, />Its own line <ColumnTip about="Its own line">\{OWN\}</);
  assert.match(view, /Where the item's fitted line alone reaches the threshold/);
  assert.match(tracking, /\{TRACKED_BASIS\}/);
  assert.match(tracking, /readings registered here, starting from the spread of the model's/);
});

test("each item's time to the threshold, soonest first, with its lower bound; one that never gets there is last", () => {
  const unit = (id, own, ahead, censored = false) => ({ id, censored, pseudo_failure_time: own, ahead, scatter: { x: [4, 12, 8], y: [1, 2, 3] } });
  const r = { units: [unit("A", 22.4, { time: 24.7, lower: 22, level: 0.9 }), unit("B", 12, null, true), unit("C", 17.4, { time: 19.1, lower: 17.4, level: 0.9 })] };
  assert.deepEqual(crossingRows(r).map((x) => [x.id, x.own, x.time, x.lower, x.last]),
    [["C", 17.4, 19.1, 17.4, 12], ["A", 22.4, 24.7, 22, 12], ["B", null, null, null, 12]]);
  assert.equal(notHeading(r), 1);
  // Two readings an item: no range, so its own line orders them.
  assert.deepEqual(crossingRows({ units: [unit("A", 22, null), unit("C", 17, null)] }).map((x) => x.id), ["C", "A"]);
  assert.match(pathChosenText({ path_choice: { too_few: 2 }, path_selection: null }), /^the only shape two readings an item can settle/);
});

test("the items' own first date comes before a new item's life", () => {
  const r = { ...results, units: [{ ...unit("SP-28"), ahead: { time: 19.03, lower: 18.4, level: 0.9 } }, { ...unit("SP-24"), ahead: { time: 17.49, lower: 17.01, level: 0.9 } }], unit: "Years" };
  assert.equal(degradationAnswer(r)[1], "first item, SP-24: 17.5 years (at least 17, 90% one-sided)");
  assert.equal(degradationAnswer(r, { timeZero: "2012-01-01" })[1], "first item, SP-24: 17.5 years (at least 17, 90% one-sided), Jun 2029");
});

test("a chance is shown by one rule, and no finer than it was drawn", () => {
  assert.deepEqual([null, 0, 0.0022, 0.0131, 0.413, 0.9985, 0.9991, 0.9996, 1].map(chanceText),
    ["—", "< 0.1%", "0.22%", "1.3%", "41.3%", "99.9%", "99.9%", "> 99.9%", "> 99.9%"]);
});

test("an item's rate is its own line's slope at its last reading", () => {
  assert.equal(rateAtLast({ scatter: { x: [4, 12] }, line: { x: [4, 8, 12, 16], y: [12, 11, 10, 9] } }), -0.25);
  // A curve: over the step that ends at the last reading, not the stretch run on to the threshold.
  assert.equal(rateAtLast({ scatter: { x: [0, 2] }, line: { x: [0, 1, 2, 3], y: [0, 1, 4, 9] } }), 3);
  assert.equal(rateAtLast({ scatter: { x: [4] }, line: {} }), null);
  assert.equal(rateUnit({ unit: "Years", measurement_unit: "mm" }), "mm per year");
  assert.equal(rateUnit({ unit: "Hours" }), "per hour");
  assert.equal(rateUnit({}), "");
});

test("the items' times as CSV, soonest first, and the readings left out in words", () => {
  const r = { unit: "Years", measurement_unit: "mm", left_out: [{ item: "S1", time: 8, value: 12.28 }], units: [
    { id: "S1", scatter: { x: [4, 12] }, pseudo_failure_time: 20.1, ahead: { time: 19.2, lower: 18.6, level: 0.9 } },
    { id: "S2", scatter: { x: [4, 8, 12] }, censored: true },
    { id: "S3", scatter: { x: [4, 8, 12] }, pseudo_failure_time: 17.5, ahead: { time: 17.49, lower: 17.01, level: 0.9 } }] };
  assert.deepEqual(crossingCsvRows(r), [
    ["Item", "Best estimate (years)", "At least (90% one-sided) (years)", "Its own line (years)", "Last read at (years)", "Readings",
      "Rate at the last reading (mm per year)"],
    ["S3", 17.49, 17.01, 17.5, 12, 3, ""], ["S1", 19.2, 18.6, 20.1, 12, 2, ""], ["S2", "", "", "never reaches it", 12, 3, ""]]);
  // With the day the times count from and a time asked about: dates and chances on the end.
  const rows = crossingCsvRows(r, { start: "2012-01-01", chances: { S3: 0.04, S1: 0 }, when: "30 Jun 2028" });
  assert.deepEqual(rows[0].slice(7), ["Best estimate (date)", "At least (90% one-sided) (date)", "Chance by 30 Jun 2028"]);
  assert.deepEqual(rows[1].slice(7), ["2029-06-28", "2029-01-04", 0.04]);
  assert.deepEqual([rows[2][9], rows[3][9]], [0, ""]);
  assert.equal(leftOutWords(r), "S1 at 8 years (12.28 mm)");
  assert.equal(leftOutWords({}), "");
  assert.match(itemsWords({ ...r, n_measurements: 8 }), /^3 items, 8 readings, 1 left out, 1 not heading/);
});
