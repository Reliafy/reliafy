import test from "node:test";
import assert from "node:assert/strict";
import {
  ANY_MODE, anyAt, causesAt, eliminatedRows, effectSentence, effectsByMode, firstReach, incidenceRows, leadSentence, modeSupport, pct,
  stepAt, timeToChance, widestBand, incidenceCsv, bLives, livesCsv,
} from "./competingRisks.js";

// A fit payload's shape (backend/competing_risks.py), with round numbers.
const RESULT = {
  causes: [{ name: "bearing wear", failures: 29 }, { name: "seal leak", failures: 15 }],
  curves: {
    x: [0, 100, 1000, 3000, 5000],
    cif: { "bearing wear": [0, 0, 0.1, 0.3, 0.4], "seal leak": [0, 0.05, 0.1, 0.2, 0.2] },
    lower: { "bearing wear": [null, null, 0.05, 0.2, 0.28], "seal leak": [null, 0.01, 0.05, 0.12, 0.12] },
    upper: { "bearing wear": [null, null, 0.2, 0.41, 0.52], "seal leak": [null, 0.15, 0.2, 0.3, 0.31] },
  },
  leads: [{ cause: "seal leak", from: 100 }, { cause: "bearing wear", from: 2810 }],
};

test("stepAt reads a right-continuous step curve", () => {
  const x = [0, 10, 20];
  const y = [0, 0.5, 0.8];
  assert.equal(stepAt(x, y, 0), 0);
  assert.equal(stepAt(x, y, 9.99), 0);
  assert.equal(stepAt(x, y, 10), 0.5);
  assert.equal(stepAt(x, y, 15), 0.5);
  assert.equal(stepAt(x, y, 1e6), 0.8);
  assert.equal(stepAt(x, y, -1), 0);
  assert.equal(stepAt([], [], 3), null);
  assert.equal(stepAt(x, y, Number.NaN), null);
});

test("causesAt gives each mode's incidence, bounds and share of the failures", () => {
  const rows = causesAt(RESULT, 4000);
  assert.deepEqual(rows.map((r) => r.name), ["bearing wear", "seal leak"]);
  assert.equal(rows[0].cif, 0.3);
  assert.equal(rows[0].lower, 0.2);
  assert.ok(Math.abs(rows[0].share - 0.6) < 1e-12);
  assert.ok(Math.abs(rows[1].share - 0.4) < 1e-12);
  assert.equal(causesAt(RESULT, 0)[0].share, null);
});

test("pct: a probability as a percentage", () => {
  assert.equal(pct(0.062), "6.2%");
  assert.equal(pct(null), "—");
});

test("leadSentence labels a change of the highest mode, and nothing when one mode is highest", () => {
  assert.equal(leadSentence(RESULT.leads, "hours"), "Seal leak to 2,810 hours, then bearing wear");
  assert.equal(leadSentence([RESULT.leads[0]]), "");
});

test("effectSentence labels the ratio by its name", () => {
  const c = { cause: "bearing wear", covariate: "duty_pct", ratio: 1.1335 };
  assert.equal(effectSentence(c, "hazard ratio"), "duty_pct, per +1: hazard ratio 1.13");
  assert.equal(effectSentence(c, "subdistribution hazard ratio"), "duty_pct, per +1: subdistribution hazard ratio 1.13");
});

// The calculator and the checks read the same stored curves.
const FULL = {
  ...RESULT,
  horizon: 5000,
  causes: [
    { name: "bearing wear", failures: 29, at: { cif: 0.4, lower: 0.28, upper: 0.52 } },
    { name: "seal leak", failures: 3, at: { cif: 0.2, lower: 0.12, upper: 0.31 } },
  ],
  curves: { ...RESULT.curves, all: [0, 0.05, 0.2, 0.5, 0.6], all_lower: [0, 0.01, 0.1, 0.4, 0.5],
            all_upper: [0, 0.1, 0.3, 0.6, 0.7] },
};

test("anyAt reads the chance of failing from any mode, with its band", () => {
  assert.deepEqual(anyAt(FULL, 3000), { cif: 0.5, lower: 0.4, upper: 0.6 });
  assert.deepEqual(anyAt({}, 3000), { cif: null, lower: null, upper: null });
});

test("firstReach finds the first stored time at or above a chance", () => {
  assert.equal(firstReach([0, 10, 20], [0, 0.1, 0.3], 0.1), 10);
  assert.equal(firstReach([0, 10, 20], [null, 0.1, 0.3], 0.2), 20);
  assert.equal(firstReach([0, 10, 20], [0, 0.1, 0.3], 0.5), null);
});

test("timeToChance gives the time to a share failed, its 95% range, or how far it gets", () => {
  // Bearing wear: 30% at 3,000 (the upper band reaches 30% at 3,000 too, the
  // lower one at... never: 28% at most).
  assert.deepEqual(timeToChance(FULL, "bearing wear", 0.1),
    { bound: "two-sided", time: 1000, lower: 1000, upper: 3000, top: 0.4, last: 5000 });
  assert.deepEqual(timeToChance(FULL, ANY_MODE, 0.5),
    { bound: "two-sided", time: 3000, lower: 3000, upper: 5000, top: 0.6, last: 5000 });
  const never = timeToChance(FULL, "seal leak", 0.5);
  assert.equal(never.time, null);
  assert.equal(never.top, 0.2);
  assert.equal(never.last, 5000);
});

test("timeToChance is a life: a 90% one-sided lower bound where the fit gives one-sided bounds", () => {
  // The one-sided upper bound on the chance reaches 10% at 1,000 and 50% (any
  // mode) at 3,000: those are the times we're 90% sure it's at least.
  const one = {
    ...FULL,
    one_sided: {
      level: 0.9,
      upper: { "bearing wear": FULL.curves.upper["bearing wear"] },
      all_upper: FULL.curves.all_upper,
    },
  };
  const r = timeToChance(one, "bearing wear", 0.1);
  assert.equal(r.bound, "lower");
  assert.equal(r.time, 1000);
  assert.equal(r.lower, 1000);
  assert.equal(r.upper, null);
  assert.equal(r.level, 0.9);
  assert.equal(timeToChance(one, ANY_MODE, 0.5).bound, "lower");
});

test("modeSupport flags a mode resting on few failures; widestBand names the least certain", () => {
  const s = modeSupport(FULL);
  assert.equal(s.words, "Fewer than 5 failures: Seal leak.");
  assert.equal(s.rows[0].few, false);
  assert.ok(Math.abs(s.rows[0].width - 0.24) < 1e-9);
  const ok = modeSupport({ causes: [{ name: "a", failures: 12, at: {} }] });
  assert.equal(ok.words, "Fewest failures in a mode: 12.");
  assert.equal(widestBand(FULL, "hours"), "Widest band by 5,000 hours: bearing wear, 28% to 52% of units.");
  assert.equal(widestBand({ causes: [{ name: "a", failures: 1, at: { cif: 0.1 } }] }), "");
});

test("incidenceRows keeps the times where a curve steps", () => {
  const rows = incidenceRows(FULL);
  assert.deepEqual(rows.map((r) => r.x), [100, 1000, 3000, 5000]);
  assert.deepEqual(rows[0], { x: 100, modes: [0, 0.05], any: 0.05 });
});

test("effectsByMode words each mode's coefficients, with the interval", () => {
  const out = effectsByMode({
    ratio_label: "hazard ratio",
    coefficients: [
      { cause: "bearing wear", covariate: "duty_pct", ratio: 1.14, ratio_ci: [1.08, 1.21], p_value: 0.0001 },
      { cause: "seal leak", covariate: "duty_pct", ratio: 0.973, ratio_ci: [0.932, 1.02], p_value: 0.22 },
    ],
  });
  assert.equal(out.length, 2);
  assert.equal(out[0].lines[0].text,
    "Bearing wear: duty_pct, per +1: hazard ratio 1.14 (1.08 to 1.21, 90% two-sided)");
  // A fit saved before the 90% rule says its own level.
  assert.match(effectsByMode({ ratio_label: "hazard ratio", coefficients: [
    { cause: "bearing wear", covariate: "duty_pct", ratio: 1.14, ratio_ci: [1.08, 1.21], p_value: 0.0001 }] }, "95%")[0]
    .lines[0].text, /\(1\.08 to 1\.21, 95% two-sided\)/);
  assert.doesNotMatch(out[1].lines[0].text, /rule out|means/);
  assert.deepEqual(effectsByMode(null), []);
});

test("the failure-mode curves download as a table that names its band", () => {
  const withAll = { ...RESULT, unit: "hours", ci_level: 0.9,
    curves: { ...RESULT.curves, all: [0, 0.05, 0.2, 0.5, 0.6], all_lower: [null, 0.01, 0.1, 0.4, 0.5], all_upper: [null, 0.1, 0.3, 0.6, 0.7] } };
  const rows = incidenceCsv(withAll);
  assert.equal(rows[0][0], "Time (hours)");
  assert.equal(rows[0][1], "bearing wear: chance of failing from it");
  assert.equal(rows[0][2], "bearing wear: lower, 90% two-sided");
  assert.equal(rows[0].at(-3), "Any mode: chance of failing");
  assert.equal(rows.length, 1 + 5);
  assert.deepEqual(rows[3], [1000, 0.1, 0.05, 0.2, 0.1, 0.05, 0.2, 0.2, 0.1, 0.3]);
  const noisy = incidenceCsv({ causes: [], curves: { x: [104250.5], all: [0.30000000000000004] } });
  assert.deepEqual(noisy[1], [104251, 0.3, "", ""]);
});

test("B10 from any mode and from each, as the Calculator reads them", () => {
  const withAll = { ...RESULT, curves: { ...RESULT.curves, all: [0, 0.05, 0.2, 0.5, 0.6] } };
  const lives = bLives(withAll);
  assert.deepEqual(lives.map((l) => l.mode), [ANY_MODE, "bearing wear", "seal leak"]);
  assert.equal(lives[0].time, 1000);
  assert.equal(lives[1].time, 1000);
  assert.equal(lives[2].time, 1000);
  const low = bLives(withAll, 0.35);
  assert.equal(low[2].time, null); // seal leak never reaches 35%
});

test("the life with each mode eliminated, the longest first, beside the life now", () => {
  const result = {
    eliminated_now: { b_life: 900, lower: 700, confidence: 0.9 },
    eliminated: [{ cause: "Bearing wear", b_life: 1000 }, { cause: "Seal leak", b_life: 2100 }, { cause: "Other", reason: "Fewer than two" }],
  };
  assert.deepEqual(eliminatedRows(result).map((r) => [r.label, r.cause, r.b_life]),
    [["No seal leak", "Seal leak", 2100], ["No bearing wear", "Bearing wear", 1000], ["As now", null, 900]]);
  assert.deepEqual(eliminatedRows({}), []);
});

test("life by mode as a table: each mode's own Weibull with its bounds, as now, and each mode eliminated", () => {
  const rows = livesCsv({
    unit: "months",
    own_lives: [
      { cause: "seal leak", failures: 15, b_life: 18.9, lower: 14.9, confidence: 0.9,
        params: [{ name: "alpha", value: 344, ci: [190, 620] }, { name: "beta", value: 0.776, ci: [0.63, 0.96] }] },
      { cause: "crack", failures: 1, reason: "One failure: too few to fit a life to." }],
    eliminated_now: { failures: 44, alpha: 56.5, beta: 1.37, b_life: 11, lower: 9.81, confidence: 0.9 },
    eliminated: [{ cause: "seal leak", failures: 29, alpha: 36.8, beta: 3.79, b_life: 20.3, lower: 19.3, confidence: 0.9 }],
  });
  assert.equal(rows[0][1], "Failures");
  assert.equal(rows[0][2], "Scale (months)");
  assert.equal(rows[0][9], "B10: lower, 90% one-sided");
  assert.deepEqual(rows[1], ["Seal leak, as if the only mode", 15, 344, 190, 620, 0.776, 0.63, 0.96, 18.9, 14.9, ""]);
  assert.equal(rows[2][10], "One failure: too few to fit a life to.");
  assert.deepEqual(rows[3].slice(0, 6), ["As now, every mode", 44, 56.5, "", "", 1.37]);
  assert.deepEqual(rows[4].slice(0, 3), ["No seal leak", 29, 36.8]);
  assert.ok(rows.every((r) => r.length === rows[0].length));
});
