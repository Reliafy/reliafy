import test from "node:test";
import assert from "node:assert/strict";
import {
  bestFitSentence, boundSideFor, boundWords, checkTime, compareRows, exponentialMean, medianLife, perUnit, precisePercent, startingTime, stretchTo,
  timeAtValue, timeInWords,
} from "./lifeResults.js";

const CANDIDATES = [
  { id: "rayleigh", name: "Rayleigh", aic: 100.0 },
  { id: "weibull", name: "Weibull", aic: 101.3 },
  { id: "gamma", name: "Gamma", aic: 101.6 },
  { id: "lognormal", name: "Lognormal", aic: 101.0 },
  { id: "normal", name: "Normal", aic: 104.0 },
  { id: "exponential", name: "Exponential", aic: 131.2 },
  { id: "logistic", name: "Logistic", aic: Number.NaN },
];

test("compareRows: sorted by the criterion, with ΔAIC and no grading", () => {
  const rows = compareRows(CANDIDATES, "aic", "weibull");
  assert.deepEqual(rows.map((r) => r.id), ["rayleigh", "lognormal", "weibull", "gamma", "normal", "exponential"]);
  assert.ok(rows.every((r) => !("verdict" in r) && !("verdictLabel" in r)));
  assert.equal(rows[0].delta, 0);
  assert.ok(Math.abs(rows[2].delta - 1.3) < 1e-9);
  assert.equal(rows.find((r) => r.current).id, "weibull");
});

test("compareRows: nothing to rank", () => {
  assert.deepEqual(compareRows(null), []);
  assert.deepEqual(compareRows([{ id: "x", name: "X" }]), []);
});

test("bestFitSentence: the lowest one named, its gloss, no grading of the rest", () => {
  assert.match(bestFitSentence(compareRows(CANDIDATES)), /^Lowest AIC: /);
  assert.equal(bestFitSentence(compareRows([{ id: "weibull", name: "Weibull", aic: 1 }, { id: "exponential", name: "Exponential", aic: 30 }])),
    "Lowest AIC: Weibull.");
  assert.equal(bestFitSentence(compareRows([{ id: "weibull", name: "Weibull", aic_c: 1 }], "aic_c"), "AICc"), "Lowest AICc: Weibull.");
  assert.doesNotMatch(bestFitSentence(compareRows(CANDIDATES)), /worse|about as good|fits best/);
  assert.equal(bestFitSentence([]), "");
});

test("boundWords: one-sided and two-sided bounds as labels", () => {
  const pct = (v) => `${Math.round(v * 100)}%`;
  assert.equal(boundWords(90, "lower", 0.38, null, pct), "at least 38% (90% one-sided)");
  assert.equal(boundWords(95, "upper", null, 0.6, pct), "at most 60% (95% one-sided)");
  // A fit with a prior: its bounds are credible ones, and say so.
  assert.equal(boundWords(95, "upper", null, 0.6, pct, "", true), "at most 60% (95% one-sided credible)");
  assert.equal(boundWords(95, "two-sided", 0.29, 0.57, pct), "29% to 57% (95% two-sided)");
  assert.equal(boundWords(90, "lower", null, null, pct), "");
  assert.equal(boundWords(97.5, "lower", 3, null, String, "B10"), "B10: at least 3 (97.5% one-sided)");
  // Below what a percentage shows, or exactly 0: named as the bound, never "at least under …" or "at least 0%".
  assert.equal(boundWords(90, "lower", 1e-12, null, precisePercent), "lower bound under 0.0000001% (90% one-sided)");
  assert.equal(boundWords(90, "lower", 0, null, precisePercent), "lower bound 0% (90% one-sided)");
  assert.equal(boundWords(90, "upper", null, 1e-12, precisePercent), "at most 0.0000001% (90% one-sided)");
});


test("timeAtValue: interpolates where a falling curve crosses the target", () => {
  const x = [0, 10, 20, 30];
  const y = [1, 0.8, 0.4, 0.1];
  assert.equal(timeAtValue(x, y, 0.8), 10);
  assert.ok(Math.abs(timeAtValue(x, y, 0.6) - 15) < 1e-9);
  assert.equal(timeAtValue(x, y, 0.05), null);
  assert.equal(timeAtValue(x, [1, null, 0.4, 0.1], 0.6), null);
});

test("precisePercent: never rounds the answer to 100% or 0%", () => {
  // The reported case: reliability 99.82% read "100%", its bound "99%".
  assert.equal(precisePercent(0.99823), "99.82%");
  assert.equal(precisePercent(0.9996), "99.96%");
  assert.equal(precisePercent(0.99952), "99.952%");
  assert.equal(precisePercent(0.986), "98.6%");
  assert.equal(precisePercent(0.9999977), "99.99977%");
  // Only exactly 1 and 0 read 100% and 0%.
  assert.equal(precisePercent(1), "100%");
  assert.equal(precisePercent(0), "0%");
  assert.notEqual(precisePercent(1 - 1e-13), "100%");
  assert.equal(precisePercent(1 - 1e-13), ">99.99999999%");
  // The low end keeps three figures, as before.
  assert.equal(precisePercent(0.00177), "0.177%");
  assert.equal(precisePercent(0.000331), "0.0331%");
  assert.equal(precisePercent(0.0532), "5.32%");
  // The middle: three figures, no padding zeros.
  assert.equal(precisePercent(0.5714), "57.1%");
  assert.equal(precisePercent(0.57), "57%");
  assert.equal(precisePercent(0.896), "89.6%");
  assert.equal(precisePercent(0.904), "90.4%");
  assert.equal(precisePercent(null), "—");
  assert.equal(precisePercent(Number.NaN), "—");
  // A value that isn't a proper probability is shown, not hidden.
  assert.equal(precisePercent(1.2), "120%");
});

test("timeInWords: the typed time with a unit that agrees with it", () => {
  assert.equal(timeInWords(1, "Months"), "1 month");
  assert.equal(timeInWords("1", "months"), "1 month");
  assert.equal(timeInWords(0.5, "Months"), "0.5 months");
  assert.equal(timeInWords(3000, "Hours"), "3,000 hours");
  assert.equal(timeInWords(1, "kWh"), "1 kWh");
  assert.equal(timeInWords(1234.5, ""), "1,234.5");
  assert.equal(timeInWords("", "Hours"), "—");
});

test("perUnit: the unit of a hazard or a density", () => {
  assert.equal(perUnit("Months"), "per month");
  assert.equal(perUnit("flight hours"), "per flight hour");
  assert.equal(perUnit("kWh"), "per kWh");
  assert.equal(perUnit(""), "");
  assert.equal(perUnit(null), "");
});

test("checkTime: every refused value says what to type", () => {
  assert.deepEqual(checkTime("100"), { ok: true, value: 100, message: null });
  assert.deepEqual(checkTime("0"), { ok: true, value: 0, message: null });
  assert.deepEqual(checkTime("1,500"), { ok: true, value: 1500, message: null });
  // Blank is not zero.
  assert.equal(checkTime("").ok, false);
  assert.equal(checkTime("", { example: 40 }).message, "Enter a time, e.g. 40.");
  assert.equal(checkTime("").message, "Enter a time.");
  // Negative is refused as typed.
  assert.equal(checkTime("-100").ok, false);
  assert.equal(checkTime("-100").message, "Time can't be negative. Enter 0 or more.");
  assert.equal(checkTime("abc", { example: 40 }).message, "Enter a number, e.g. 40.");
  // The optional box: blank is fine (nothing survived yet); negative is not.
  assert.deepEqual(checkTime("", { optional: true }), { ok: true, value: 0, message: null });
  assert.equal(checkTime("-5", { optional: true }).message,
               "Time can't be negative. Enter 0 or more, or leave this empty.");
});

test("boundSideFor: the side follows the function's direction", () => {
  // A lower bound on reliability is an upper bound on failure probability.
  assert.equal(boundSideFor("sf", "ff", "lower"), "upper");
  assert.equal(boundSideFor("sf", "hf", "lower"), "upper");
  assert.equal(boundSideFor("sf", "Hf", "lower"), "upper");
  assert.equal(boundSideFor("ff", "sf", "upper"), "lower");
  // The same direction keeps the side; so does going there and back.
  assert.equal(boundSideFor("ff", "hf", "upper"), "upper");
  assert.equal(boundSideFor("sf", "df", "lower"), "lower");
  assert.equal(boundSideFor("df", "ff", boundSideFor("sf", "df", "lower")), "upper");
  assert.equal(boundSideFor("ff", "sf", boundSideFor("sf", "ff", "upper")), "upper");
  // Two-sided and none have no side to flip.
  assert.equal(boundSideFor("sf", "ff", "two-sided"), "two-sided");
  assert.equal(boundSideFor("sf", "ff", "none"), "none");
});

test("stretchTo: the next 1-2-5 value comfortably past the time asked for", () => {
  assert.equal(stretchTo(100), 200);
  assert.equal(stretchTo(76), 100);
  assert.equal(stretchTo(470), 1000);
  assert.equal(stretchTo(0.3), 0.5);
  assert.equal(stretchTo(1800), 2000);
  assert.equal(stretchTo(1900), 5000);
  assert.equal(stretchTo(0), null);
  assert.equal(stretchTo(-4), null);
  // Always past the time itself.
  for (const r of [0.07, 1, 9.2, 99, 12345]) assert.ok(stretchTo(r) > r);
});

test("precisePercent: a tiny chance in plain decimals, never e-notation", () => {
  assert.equal(precisePercent(9.64e-6), "0.000964%");
  assert.equal(precisePercent(1e-12), "under 0.0000001%");
  assert.equal(precisePercent(0.00177), "0.177%");
});

test("checkTime: a time with a unit, converted by the app's calendar convention", () => {
  // A year is 365.25 days of 24 hours: 8,766 hours.
  const y = checkTime("1 year", { unit: "hours" });
  assert.equal(y.ok, true);
  assert.equal(y.value, 8766);
  assert.equal(y.note, "1 year = 8,766 hours, counting 365.25 days a year.");
  assert.equal(checkTime("2 years", { unit: "Hours" }).value, 17532);
  assert.equal(checkTime("36 hours", { unit: "days" }).value, 1.5);
  assert.ok(Math.abs(checkTime("6 months", { unit: "days" }).value - 182.625) < 1e-9);
  assert.equal(checkTime("1 wk", { unit: "days" }).value, 7);
  // The model's own unit, in any spelling, is the number as typed (no note).
  assert.deepEqual(checkTime("1,500 hours", { unit: "hours" }), { ok: true, value: 1500, message: null });
  assert.deepEqual(checkTime("500 cycles", { unit: "cycles" }), { ok: true, value: 500, message: null });
  assert.deepEqual(checkTime("1 cycle", { unit: "cycles" }), { ok: true, value: 1, message: null });
  assert.deepEqual(checkTime("12 h", { unit: "hours" }), { ok: true, value: 12, message: null });
  // A bare number stays in the model's unit.
  assert.deepEqual(checkTime("1", { unit: "hours" }), { ok: true, value: 1, message: null });
});

test("checkTime: a unit that can't be converted is refused with what to type", () => {
  assert.equal(checkTime("1 year", { unit: "cycles" }).message,
               "This model's times are in cycles, which can't be converted from year. Enter a number of cycles.");
  assert.equal(checkTime("1 year", { unit: "" }).message,
               "This model has no time unit, so a time with a unit can't be converted. Enter a number.");
  assert.equal(checkTime("3 fortnights", { unit: "hours" }).message,
               "Enter a number of hours, or a time in hours, days, weeks, months or years.");
  assert.equal(checkTime("-1 year", { unit: "hours" }).ok, false);
  assert.equal(checkTime("year", { unit: "hours" }).ok, false);
});

test("startingTime: inside the data, and says where it came from", () => {
  // The middle failure time, rounded to two figures.
  assert.deepEqual(startingTime({ x: [0, 5000], sf: [1, 0] }, [120, 307.4, 980]), { t: 310, from: "median" });
  assert.deepEqual(startingTime(null, [100, 200, 300, 400]), { t: 250, from: "median" });
  // No failures carried: the B10 life off the reliability curve.
  assert.deepEqual(startingTime({ x: [0, 100, 200], sf: [1, 0.95, 0.85] }, null), { t: 150, from: "b10" });
  // Nothing better: the middle of the grid, as before.
  assert.deepEqual(startingTime({ x: [0, 10, 20], sf: [1, 1, 1] }, []), { t: 10, from: "grid" });
});

test("fit statistics say which n BIC and AICc use: the failures, beside the rows", async () => {
  const { fitStatsCounts } = await import("./lifeResults.js");
  const gof = [
    { id: "log_likelihood", label: "Log-likelihood", value: -90.678 },
    { id: "aic", label: "AIC", value: 185.356 },
    { id: "aic_c", label: "AICc", value: 187.07, n: 10 },
    { id: "bic", label: "BIC", value: 185.96, n: 10 },
  ];
  const c = fitStatsCounts(gof, 30);
  assert.deepEqual(c.facts.map((f) => [f.label, f.value]), [["Failures", "10"], ["Observations", "30"]]);
  assert.equal(c.note, "BIC and AICc use n = failures (10).");
  // A model saved before its entries carried n: the rows only, and nothing claimed.
  const old = fitStatsCounts(gof.map(({ n, ...g }) => g), 30);
  assert.deepEqual(old.facts.map((f) => f.label), ["Observations"]);
  assert.equal(old.note, null);
});

test("precisePercent: never rounds up to a round threshold (98.97% is not 99%)", () => {
  // A 170 h burn-in left 98.973% reliability, which read "99%".
  assert.equal(precisePercent(0.98973), "98.97%");
  assert.equal(precisePercent(0.9895), "98.95%");
  assert.equal(precisePercent(0.98995), "99.00%");
  assert.notEqual(precisePercent(0.98999), "99%");
  assert.equal(precisePercent(0.9902), "99.02%");
  assert.equal(precisePercent(0.99), "99%");
  assert.equal(precisePercent(0.9504), "95.04%");
  // The low end too: just under 10% never reads "10%".
  assert.equal(precisePercent(0.09996), "10.00%");
  assert.equal(precisePercent(0.1), "10%");
});

test("a missing score is no score, never 0: the rows LifeSummary, Diagnostics and the path ranking share (CMA-J03)", async () => {
  const { compareRows } = await import("./lifeResults.js");
  const rows = compareRows([{ id: "a", name: "A", aic: 58.6 }, { id: "b", name: "B", aic: null }, { id: "c", name: "C", aic: "" },
    { id: "d", name: "D", aic: 60 }], "aic", "a");
  assert.deepEqual(rows.map((r) => r.id), ["a", "d"]);
  assert.equal(rows[0].delta, 0);
  assert.ok(rows[0].current);
});

test("exponentialMean: an offset exponential's mean is γ + 1/λ, not 1/λ", () => {
  // ANA-FIT-07: γ 1,764 h, 1/λ 1,810 h → mean 3,574 h (the header's 3,570), not 1,810.
  const params = [{ name: "failure_rate", value: 1 / 1810 }];
  assert.equal(Math.round(exponentialMean({ params, extras: { gamma: 1764 } })), 3574);
  assert.equal(Math.round(exponentialMean({ params })), 1810);
  assert.equal(exponentialMean({ params: [] }), null);
  // An updated model's λ is a middle value; its mean life is its own, as the heading quotes it.
  assert.equal(exponentialMean({ method: "bayesian_update", params, metrics: { mttf: 1900 } }), 1900);
});

test("medianLife: the model's own B50, an inspection interval, never the drawn curve when B-lives exist", () => {
  const curve = () => 5020;  // a line through the grid
  assert.deepEqual(medianLife({ life: { b_lives: [{ label: "B50", value: 278 }] } }, () => 277.29), { value: 278 });
  assert.deepEqual(medianLife({ life: { b_lives: [{ label: "B50", value: null, between: [4000, 5000] }] } }, curve),
    { between: [4000, 5000] });
  assert.equal(medianLife({ life: { b_lives: [{ label: "B50", value: null }] } }, curve), null);
  assert.deepEqual(medianLife({}, curve), { value: 5020 });  // no B-lives at all: the curve is all there is
});
