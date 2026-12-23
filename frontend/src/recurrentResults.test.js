import test from "node:test";
import assert from "node:assert/strict";
import {
  rateWords, trialsRange, trialsReliability, trialsShare,
  constantRateCheck, observedSteps, PLAN_LABELS, PLAN_STEPS, cvmCheck, duanePoints, fittedToData, growingCheck, logSlope, mtbfWords, planViews, recurrentAnswer, recurrentTabs,
  halvesWords, lastStep, resolveRecurrentTab, systemRates, systemsCheck, systemsCovered, trendCheck, trendMissing, poissonUpperTail, scaledParam,
  beyondDataWords, boundsWords, intervalRangeText, restoresRange, clippedPct, signedPct, dataText, fitSystemsHref, ratioCiText, familyOf, growthReading, orderedParams, paramLabel, pct, perUnit, ratioText, terminationText,
  hasSpreadBand,
} from "./recurrentResults.js";

test("paramLabel: plain names with the unit, per model", () => {
  const ca = { model: { id: "crow_amsaa" }, unit: "Hours" };
  assert.equal(paramLabel(ca, "alpha"), "Scale α (hours)");
  assert.equal(paramLabel(ca, "beta"), "Shape β");
  // Duane's alpha is its shape, not a scale.
  assert.equal(paramLabel({ model: { id: "duane" }, unit: "hours" }, "alpha"), "Growth shape α");
  assert.equal(paramLabel({ model: { id: "hpp" }, unit: "hours" }, "lambda"), "Failure rate λ (per hour)");
  const grp = { family: "renewal", model: { id: "grp_i" }, unit: "hours" };
  assert.equal(paramLabel(grp, "q"), "Share of age kept q (a repair restores 1 − q)");
  assert.equal(paramLabel({ family: "renewal", model: { id: "ari" }, baseline: { id: "crow_amsaa" } }, "rho"),
    "Repair efficiency ρ");
  assert.equal(paramLabel({ family: "regression", baseline: { id: "crow_amsaa" }, unit: "days" }, "alpha"),
    "Scale α (days)");
  assert.equal(paramLabel(ca, "mystery"), "mystery");
});

test("orderedParams: shape before scale, restoration first", () => {
  const ca = { model: { id: "crow_amsaa" }, params: [{ name: "alpha" }, { name: "beta" }] };
  assert.deepEqual(orderedParams(ca).map((p) => p.name), ["beta", "alpha"]);
  const grp = { family: "renewal", model: { id: "grp_i" }, params: [{ name: "alpha" }, { name: "beta" }, { name: "q" }] };
  assert.deepEqual(orderedParams(grp).map((p) => p.name), ["q", "beta", "alpha"]);
});

test("growthReading: the shape with its range, no verdict or reading", () => {
  const r = {
    growth: "deteriorating",
    growth_basis: { symbol: "β", no_trend: 1, ci: [1.44, 2.95], estimate: 2.06 },
  };
  assert.deepEqual(growthReading(r), {
    title: "Shape of the failure rate",
    text: "β 2.06 (1.44 to 2.95, 95% two-sided)",
  });
  const flat = { growth: "stable", growth_basis: { symbol: "β", no_trend: 1, ci: [0.8, 1.3] } };
  assert.doesNotMatch(growthReading({ ...flat, growth_basis: { ...flat.growth_basis, estimate: 1.0 } }).text, /improv|deteriorat|no clear trend/i);
  const params = { from_params: true, growth: "improving", growth_basis: { symbol: "β", no_trend: 1, ci: null, estimate: 0.7 } };
  assert.match(growthReading(params).text, /built from parameters/);
  assert.match(growthReading(params).text, /^β 0\.7 /);
  // A fit that gives no interval (Duane) says so, not "built from parameters".
  assert.match(growthReading({ ...params, from_params: false }).text, /this fit gives no range/);
  assert.equal(growthReading({ growth: null }), null);
});

test("small words", () => {
  assert.equal(perUnit("Hours"), "hour");
  assert.equal(perUnit("flights"), "flights");
  assert.equal(ratioText(2.164), "×2.2");
  assert.equal(ratioText(1.0334), "×1.03");
  assert.equal(ratioCiText([1.012, 1.056]), "1.01–1.06");
  // No good/bad colour on a covariate's effect.
  assert.equal(pct(0.793), "79%");
  assert.equal(pct(null), "—");
  assert.equal(dataText({ n_systems: 4, n_events: 30 }), "4 systems, 30 failures");
  assert.equal(dataText({ n_systems: null }), null);
  assert.equal(dataText({ n_systems: 1, n_events: 8, subset: { systems: ["CV-03"], of: 7 } }), "CV-03 alone (1 of 7 systems), 8 failures");
  assert.equal(dataText({ n_systems: 2, n_events: 9, subset: { systems: ["A", "B"], of: 7 } }), "2 of 7 systems, 9 failures");
  assert.equal(fitSystemsHref("m1", ["CV-03 GB"]), "/models/recurrent/new?from=m1&system=CV-03+GB");
  assert.equal(familyOf({}), "nhpp");
});

// ---- The model frame ---------------------------------------------------------

const observed = { x: [100, 200, 300, 400], mcf: [1, 1.5, 2, 2.25] };
const crow = {
  family: "nhpp", model: { id: "crow_amsaa", name: "Crow-AMSAA (NHPP)" }, unit: "Hours",
  n_systems: 4, n_events: 30, growth: "deteriorating",
  growth_basis: { parameter: "beta", symbol: "β", estimate: 2.06, no_trend: 1, ci: [1.44, 2.95] },
  params: [{ name: "alpha", value: 1881 }, { name: "beta", value: 2.06, ci: [1.44, 2.95] }],
  mtbf: 323.4, demonstrated_mtbf: { lower: 229.9, confidence: 0.9 },
  mcf: { observed, fitted: { x: [0, 50, 100, 400], mcf: [0, 0.2, 1, 2.25] } },
  trend_tests: [{ id: "laplace", test: "Laplace", statistic: 3.31, p_value: 0.0009, significant: true, trend: "increasing" }],
};
const names = (tabs) => tabs.map((t) => t.label);

test("recurrentTabs: only the tabs that apply, in order", () => {
  assert.deepEqual(names(recurrentTabs(crow, { modelId: "m1" })),
    ["Failures over time", "Calculator", "Plan ahead", "Diagnostics", "Data"]);
  // Not saved (the fit wizard, a share page): no server tools, so no Plan ahead.
  assert.deepEqual(names(recurrentTabs(crow)), ["Failures over time", "Calculator", "Diagnostics", "Data"]);
  const pi = { ...crow, family: "regression", coefficients: [{ name: "site: B", ratio: 2 }] };
  assert.deepEqual(names(recurrentTabs(pi, { modelId: "m1" })),
    ["Failures over time", "Effects", "Calculator", "Plan ahead", "Diagnostics", "Data"]);
  const params = { from_params: true, model: { id: "crow_amsaa" }, mcf: { observed: null, fitted: {} } };
  assert.equal(fittedToData(params), false);
  assert.deepEqual(names(recurrentTabs(params, { modelId: "m1", paramsOnly: true })),
    ["Failures over time", "Calculator", "Plan ahead", "Data"]);
});

test("planViews: next failure, growth projection, overhaul where each applies", () => {
  // Deteriorating: the overhaul first; a growth test: the projection first.
  assert.deepEqual(planViews(crow, { modelId: "m1" }).map((v) => v.value), ["overhaul", "replace", "projection", "reach"]);
  assert.deepEqual(planViews({ ...crow, growth: "improving" }, { modelId: "m1" }).map((v) => v.value),
    ["reach", "projection", "overhaul", "replace"]);
  // A constant rate gets to no target, and blocks of trials have nothing to overhaul.
  assert.ok(!planViews({ ...crow, model: { id: "hpp" } }, { modelId: "m1" }).some((v) => v.value === "reach"));
  assert.deepEqual(planViews({ ...crow, unit: "Trials", growth: "improving", trials: { blocks: [] } }, { modelId: "m1" }),
    [{ value: "reach", label: "Reliability and target" }]);
  // Too few failures to be sure (its range includes 1), but a shape above 1: the overhaul still comes first.
  const unsure = (estimate) => planViews({ ...crow, growth: "stable", growth_basis: { estimate, no_trend: 1 } }, { modelId: "m1" })[0].value;
  assert.equal(unsure(1.83), "overhaul");
  assert.equal(unsure(0.9), "reach");
  const grp = { ...crow, family: "renewal", next_failure: { units: [{ system: "A" }] } };
  assert.deepEqual(planViews(grp, { modelId: "m1" }).map((v) => v.value), ["next", "projection"]);
  assert.deepEqual(planViews(grp).map((v) => v.value), ["next"]);
  assert.deepEqual(planViews({ ...crow, from_params: true }, { modelId: "m1", paramsOnly: true }).map((v) => v.value),
    ["overhaul", "replace", "reach"]);
});

test("resolveRecurrentTab: ids, names and the old tab ids", () => {
  const tabs = recurrentTabs(crow, { modelId: "m1" });
  assert.deepEqual(resolveRecurrentTab(tabs, null), { tab: "failures", view: null });
  assert.deepEqual(resolveRecurrentTab(tabs, "diag"), { tab: "diag", view: null });
  assert.deepEqual(resolveRecurrentTab(tabs, "Plan ahead"), { tab: "plan", view: null });
  assert.deepEqual(resolveRecurrentTab(tabs, "cause"), { tab: "failures", view: "cause" });
  assert.deepEqual(resolveRecurrentTab(tabs, "overhaul"), { tab: "plan", view: "overhaul" });
  // A tab this model doesn't have opens the first.
  assert.deepEqual(resolveRecurrentTab(tabs, "cov"), { tab: "failures", view: null });
});

test("recurrentAnswer: the verdict, the shape, MTBF now and the data", () => {
  assert.deepEqual(recurrentAnswer(crow, { saved: "saved now" }), [
    "Crow-AMSAA (NHPP)", "shape β 2.06 (1.44 to 2.95, 95% two-sided)", "MTBF now 323 hours (at least 230, 90% one-sided)", "4 systems, 30 failures", "saved now",
  ]);
  assert.equal(mtbfWords({ ...crow, demonstrated_mtbf: null, mtbf_ci: [195, 577], rates_at: "x" }),
    "MTBF now 323 hours (195 to 577, 95% two-sided), at the fleet's average covariates");
  // A covariate model with levels: each level's MTBF, not an average system.
  assert.equal(mtbfWords({ ...crow, rates_at: "x", rates_by_group: [
    { label: "site Coastal", mtbf: 627.2 }, { label: "site Inland", mtbf: 263.2 }] }),
  "MTBF now site Coastal 627 hours, site Inland 263 hours");
  // No bounds from the fit (Duane): the value alone, never "—–—".
  assert.equal(mtbfWords({ ...crow, demonstrated_mtbf: { lower: null }, mtbf_ci: [null, null] }), "MTBF now 323 hours");
  const grp = {
    family: "renewal", unit: "hours", n_systems: 4, n_events: 30, repair_test: { verdict: "partial" },
    restoration: { effectiveness: 0.79, effectiveness_ci: [0.78, 0.81] },
    next_failure: { units: [{ system: "CMP-4", median: 91.3 }] },
  };
  assert.deepEqual(recurrentAnswer(grp), [
    "repairs restore 79% of the age gained (78% to 81%, 95% two-sided)",
    "next failure: CMP-4 in about 91.3 hours (median)", "4 systems, 30 failures",
  ]);
  // No verdict on the repair: the restored share and its range only.
  const maybe = { ...grp, ci_level: 0.9, repair_test: { verdict: "maybe_minimal" },
    restoration: { effectiveness: 0.52, effectiveness_ci: [-0.14, 0.7] } };
  const words = recurrentAnswer(maybe);
  assert.ok(!words.some((w) => /Partial repair|can't rule out/.test(w)));
  // A share can't be below 0% (as bad as old): the range stops there and says it reaches it.
  assert.equal(words[0], "repairs restore 52% of the age gained (0% to 70%, 90% two-sided), reaching as bad as old");
  const both = recurrentAnswer({ ...maybe, restoration: { effectiveness: 0.6, effectiveness_ci: [-0.2, 1.3] } });
  assert.equal(both[0], "repairs restore 60% of the age gained (0% to 100%, 90% two-sided), from as bad as old to as good as new");
  const hpp = { model: { id: "hpp" }, from_params: true, mtbf: 500, unit: "hours" };
  assert.deepEqual(recurrentAnswer(hpp), ["Constant failure rate", "MTBF at the horizon 500 hours", "made from parameters"]);
});

test("the data's step runs on to the end of the record", () => {
  const r = { end_of_observation: 30650, mcf: { observed: { x: [1100, 13900], mcf: [1, 6] } } };
  assert.deepEqual(observedSteps(r), { x: [1100, 13900, 30650], y: [1, 6, 6], sizes: [5, 5, 0] });
  assert.deepEqual(observedSteps({ ...r, end_of_observation: 13900 }).x, [1100, 13900]); // stopped at a failure
  assert.deepEqual(observedSteps({ end_of_observation: 10 }), { x: [], y: [], sizes: [] });
});

test("a constant rate's interval is said to be exact, never Wald too", () => {
  const words = boundsWords({ model: { id: "hpp" }, bounds_method: "chi_square", params: [{ name: "lambda", ci: [1, 2] }],
    demonstrated_mtbf: { lower: 3050, confidence: 0.9, method: "chi_square" } }).join(" ");
  assert.match(words, /exact \(chi-square\)/);
  assert.doesNotMatch(words, /Wald/);
});

test("trendCheck: each test's statistic and p-value, no verdict or tone", () => {
  const c = trendCheck(crow);
  assert.equal(c.tone, undefined);
  assert.match(c.words, /^Laplace trend test: U = 3\.31, p < 0\.001/);
  assert.match(c.words, /Null hypothesis: a constant failure rate\.$/);
  assert.doesNotMatch(c.words, /accelerat|slowing|rising|No clear change|constant-rate model/);
  const hpp = trendCheck({ ...crow, model: { id: "hpp" } });
  assert.equal(hpp.tone, undefined);
  assert.equal(trendCheck({ trend_tests: [] }), null);
  // With none, why: both tests need the time of each failure.
  assert.match(trendMissing({ panel: {}, trials: {} }), /need the time of each failure, and these are counted a block of trials at a time\.$/);
  assert.match(trendMissing({ panel: {} }), /counted between inspections\.$/);
  assert.match(trendMissing({ from_params: true }), /made from parameters/);
  // Which way, as numbers: the failures in each half of the record.
  const radar = { n_systems: 1, model: { id: "hpp" }, trend_tests: [{ id: "laplace", test: "Laplace", statistic: -2.49, p_value: 0.013, halves: [6, 0] }] };
  assert.equal(trendCheck(radar).words, "Laplace trend test: U = −2.49, p = 0.013. Null hypothesis: a constant failure rate. "
    + "Failures in the first half of the record: 6; in the second half: 0.");
  assert.match(trendCheck({ ...radar, n_systems: 44 }).words, /first half of each record: 6;/);
  // The same test beside a constant-rate model's figures; no other model assumes one.
  assert.equal(constantRateCheck(radar), "p = 0.013");
  assert.equal(constantRateCheck({ ...radar, model: { id: "crow_amsaa" } }), null);
  assert.equal(constantRateCheck({ model: { id: "hpp" } }), null);
});

test("the Duane plot: cumulative MTBF over the data's span, and its slope", () => {
  const d = duanePoints(crow);
  assert.deepEqual(d.observed.x, [100, 200, 300, 400]);
  assert.deepEqual(d.observed.y, [100, 400 / 3, 150, 400 / 2.25]);
  // The fitted curve starts at the first failure, not at 0.
  assert.deepEqual(d.fitted.x, [100, 400]);
  assert.ok(logSlope(d.observed) > 0);
  assert.equal(logSlope({ x: [1, 2], y: [1, 2] }), null);
  assert.match(growingCheck(crow).words, /^β 2\.06 \(1\.44 to 2\.95, 95% two-sided\)\. Slope of this plot: [−\d.]+ through the data/);
  assert.doesNotMatch(growingCheck(crow).words, /means|rises|falls/);
  assert.doesNotMatch(growingCheck(crow).words, /getting worse|Yes|No,/);
  assert.match(growingCheck({ mcf: crow.mcf }).words, /^Slope of this plot: /);
});

test("cvmCheck and systemsCheck", () => {
  // The card's head: the statistic and the p-value only, never a pass or fail.
  assert.equal(cvmCheck({ gof_test: { statistic: 0.0412, p_value: 0.9, adequate: true, n_boot: 40 } }).figure, "W² 0.0412 · p = 0.9");
  assert.equal(cvmCheck({ gof_test: { p_value: 0.01, adequate: false } }).figure, "p = 0.01");
  assert.ok(!("tone" in cvmCheck({ gof_test: { p_value: 0.01, adequate: false } })));
  assert.equal(cvmCheck({ gof_test: { p_value: 0.9, adequate: true, n_boot: 40 } }).words, "Cramér-von Mises p = 0.9, 40 bootstrap samples.");
  assert.equal(cvmCheck({ gof_test: { p_value: null, reason: "Skipped" } }).words, "Skipped");
  assert.equal(cvmCheck({}), null);
  const rows = [{ system: "P-06", failures: 13, expected: 8.84, excess: 4.16 }, { system: "P-01", failures: 4, expected: 3.5, excess: 0.5 }];
  // The counts against expectation and the p-value; never whether anything stands out.
  assert.match(systemsCheck({ system_residuals: rows }).words, /^Largest excess: P-06, 13 failures where the model expects 8\.8 \(p = 0\.11; /);
  const bad = [{ system: "HT-11", failures: 30, expected: 12, excess: 18 }, rows[1]];
  assert.match(systemsCheck({ system_residuals: bad, n_systems: 12 }).words, /^Largest excess: HT-11, 30 failures where the model expects 12 \(p < 0\.001; Bonferroni 5% level for 12 systems: 0\.0042\)/);
  for (const t of [rows, bad, [{ ...rows[1] }, rows[1]]]) {
    assert.doesNotMatch(systemsCheck({ system_residuals: t }).words, /bad actor|stands? out|Worth a look/);
  }
  assert.equal(systemsCheck({ system_residuals: [rows[0]] }), null);
});

test("which systems a repairable fit counts, and each one's own rate", () => {
  const rows = [{ system: "412", failures: 5, expected: 1.4 }, { system: "0407", failures: 1, expected: 1.4 }];
  // A failure log: only the systems that failed are in it.
  assert.equal(systemsCheck({ system_residuals: rows, n_systems: 2 }).covers.missing, true);
  assert.match(systemsCovered({ system_residuals: rows }).text, /only the 2 systems that failed/);
  // One named with none, a chosen few, or a number of them given: nothing is missing.
  assert.equal(systemsCovered({ system_residuals: [...rows, { system: "0410", failures: 0, expected: 1.4 }] }), null);
  assert.equal(systemsCovered({ system_residuals: rows, subset: { systems: ["412", "0407"], of: 9 } }), null);
  assert.deepEqual(systemsCovered({ system_residuals: rows, event_free: { n: 34, expected: 0.32 } }),
    { missing: false, text: "2 systems with a row in the data and 34 more with no failures." });

  // One scale down the column, so the rates compare.
  const r = { unit: "Flight hours", system_rates: [
    { system: "fuel pump", failures: 14, time: 61299.9, rate: 14 / 61299.9, ci: [0.000138, 0.000357], p_value: 0.789, halves: [8, 6] },
    { system: "radar", failures: 1, time: 30649.9, rate: 1 / 30649.9, ci: [0.0000017, 0.000155], p_value: null, halves: null }] };
  const s = systemRates(r);
  assert.deepEqual([s.per, s.unit, s.free], ["per 1,000 flight hours", "flight hours", 0]);
  assert.deepEqual(s.rows.map((x) => x.rate), ["0.228", "0.0326"]);
  assert.equal(s.rows[0].range, "0.138–0.357");
  assert.deepEqual([s.rows[0].halves, s.rows[1].p], [[8, 6], null]);
  assert.equal(systemRates({}), null);
  // Units of one kind: the highest rate first, wherever it was in the file. The chart keeps the file's order.
  const units = { unit: "hours", system_rates: ["P1", "P2", "P3"].map((system, i) => ({ system, failures: [1, 4, 0][i], time: 1000, rate: [0.001, 0.004, 0][i],
    ci: [0, 0.01], p_value: null, halves: null })) };
  assert.deepEqual(systemRates(units).rows.map((x) => x.system), ["P2", "P1", "P3"]);
  assert.deepEqual(units.system_rates.map((x) => x.system), ["P1", "P2", "P3"]);
});

test("poissonUpperTail", () => {
  assert.ok(Math.abs(poissonUpperTail(1, 2) - (1 - Math.exp(-2))) < 1e-12);
  assert.equal(poissonUpperTail(0, 3), 1);
  assert.ok(poissonUpperTail(30, 12) < 1e-4);
});

test("scaledParam: a small rate reads per 1,000 units, never in scientific notation", () => {
  const hpp = { model: { id: "hpp" }, unit: "Hours" };
  const d = scaledParam(hpp, { name: "lambda", value: 9.81e-4, ci: [8e-4, 1.2e-3] });
  assert.equal(d.label, "Failure rate λ (per 1,000 hours)");
  assert.ok(Math.abs(d.value - 0.981) < 1e-9);
  assert.ok(Math.abs(d.ci[0] - 0.8) < 1e-9);
  const cl = scaledParam({ model: { id: "cox_lewis" }, unit: "hours" }, { name: "beta", value: 8.65e-5 });
  assert.equal(cl.label, "Log-linear slope β (per 10,000 hours)");
  // A rate that isn't small, and a parameter that isn't a rate, stay as they are.
  assert.equal(scaledParam(hpp, { name: "lambda", value: 0.5 }).scale, 1);
  assert.equal(scaledParam({ model: { id: "crow_amsaa" } }, { name: "beta", value: 1e-5 }).scale, 1);
});

test("terminationText: says how the record ends", () => {
  const one = { unit: "hours", n_systems: 1, n_events: 12 };
  assert.equal(terminationText({ ...one, termination: { kind: "time", end: 1000 } }), "time-terminated at 1,000 hours");
  assert.equal(terminationText({ ...one, termination: { kind: "failure", end: 940 } }),
    "record ends at the last failure (940 hours): failure-terminated");
  assert.equal(terminationText({ ...one, n_systems: 4, termination: { kind: "failure", end: 940 } }),
    "each system's record ends at its last failure: failure-terminated");
  assert.equal(terminationText({ ...one, n_systems: 4, termination: { kind: "time", end: 1000 } }),
    "time-terminated: each system to its end of record (the latest 1,000 hours)");
  // A fit saved before: from its warning, else nothing.
  assert.equal(terminationText({ ...one, end_of_observation: 940, warnings: [{ id: "no_record_end" }] }),
    "record ends at the last failure (940 hours): failure-terminated");
  assert.equal(terminationText(one), null);
  // Never rounded to before the last event: 215,270 stays 215,270, not "215,000".
  assert.equal(terminationText({ ...one, termination: { kind: "failure", end: 215270 } }),
    "record ends at the last failure (215,270 hours): failure-terminated");
  assert.equal(terminationText({ ...one, termination: { kind: "time", end: 216000.5 } }), "time-terminated at 216,000.5 hours");
  assert.equal(terminationText({ ...one, unit: "hours", n_systems: 2, termination: { kind: "time", end: 1234567, ends: [{ end: 1234567, systems: ["A", "B"] }] } }),
    "time-terminated: every system to 1,234,567 hours");
  // Each system's own end of record, so a record cut short is seen.
  const ends = [{ end: 1096, systems: ["CV-01", "CV-02", "CV-04", "CV-05", "CV-06", "CV-08"] }, { end: 995, systems: ["CV-03"] }];
  assert.equal(terminationText({ ...one, unit: "days", n_systems: 7, termination: { kind: "time", end: 1096, ends } }),
    "time-terminated: 6 systems to 1,096 days; CV-03 to 995 days");
  assert.equal(terminationText({ ...one, unit: "days", n_systems: 7, termination: { kind: "time", end: 1096, ends: [ends[0]] } }),
    "time-terminated: every system to 1,096 days");
  assert.equal(terminationText({ ...one, unit: "days", termination: { kind: "time", end: 995, ends: [ends[1]] } }),
    "time-terminated: CV-03 to 995 days");
  const many = [1, 2, 3, 4].map((k) => ({ end: k * 100, systems: [`S${k}`] }));
  assert.equal(terminationText({ ...one, n_systems: 4, termination: { kind: "time", end: 400, ends: many } }),
    "time-terminated: each system to its own end of record, from 100 hours to 400 hours");
  assert.equal(terminationText({ from_params: true, termination: { kind: "time", end: 1 } }), null);
  // On the answer line, after the data.
  const words = recurrentAnswer({ ...one, model: { id: "crow_amsaa" }, termination: { kind: "time", end: 1000 } });
  assert.deepEqual(words.slice(-2), ["1 system, 12 failures", "time-terminated at 1,000 hours"]);
});

test("restoresRange keeps a restored share inside 0%–100% and names the end it reaches", () => {
  // A clipped end says so, with the unclipped value the Python export prints.
  assert.equal(restoresRange({ effectiveness_ci: [-0.14, 0.7] }).words,
    "0% (clipped; unclipped −14%) to 70%, reaching as bad as old");
  assert.equal(restoresRange({ effectiveness_ci: [0.3, 1.2] }).words,
    "30% to 100% (clipped; unclipped 120%), reaching as good as new");
  assert.equal(restoresRange({ effectiveness_ci: [0.3, 0.7] }).words, "30% to 70%");
  assert.equal(restoresRange({}), null);
});

test("beyondDataWords: an answer past the longest record says how far past", () => {
  assert.equal(beyondDataWords({ data_end: 11800, times: 1.711 }, "hours"),
    "This is 1.7× the longest record in the data (11,800 hours). The data stop there, so the answer assumes the "
    + "fitted trend carries on unchanged past them.");
  assert.match(beyondDataWords({ data_end: 1040, times: 1.038 }, "days"), /^This is just past the longest record in the data \(1,040 days\)\./);
  assert.equal(beyondDataWords(null), null);
});

test("boundsWords: every bound on the page says its side and method", () => {
  const w = boundsWords({ ci_level: 0.9, params: [{ name: "beta", value: 0.5, ci: [0.3, 0.8] }],
    demonstrated_mtbf: { lower: 94.5, confidence: 0.9, method: "crow" } });
  assert.match(w[0], /90% two-sided, from the fit's information \(Wald/);
  assert.match(w[1], /one-sided lower bound \(the demonstrated MTBF\), by Crow's exact method \(MIL-HDBK-189C\)/);
  const k = boundsWords({ ci_level: 0.9, family: "renewal", model: { id: "grp_i" },
    params: [{ name: "q", value: 0.48, ci: [0.3, 1.14], ci_method: "lr" }] });
  assert.match(k[1], /^Share of age kept q's interval is a profile-likelihood one, so it can run past 0 or 1/);
});

test("rateWords: a small rate per 1,000 hours, never in scientific notation", () => {
  assert.deepEqual(rateWords(9.821e-4, "hours"), { value: "0.9821", per: "per 1,000 hours", k: 1000 });
  assert.deepEqual(rateWords(0.25, "hours"), { value: "0.25", per: "per hour", k: 1 });
  assert.equal(rateWords(2e-6, "hours").per, "per 100,000 hours");
  assert.equal(rateWords(null, "hours").value, "—");
});

test("a renewal model's answer gives its mean time between failures with the one-sided bound, and names its distribution's parameters", async () => {
  const { recurrentAnswer, paramLabel } = await import("./recurrentResults.js");
  const r = { family: "renewal", unit: "Hours", model: { id: "renewal", name: "Renewal (as good as new), gamma gaps" },
    renewal: { dist: "gamma", mean_gap: 417.8, mean_gap_lower: 359.0, level: 0.9 }, n_systems: 6, n_events: 82 };
  const parts = recurrentAnswer(r);
  assert.equal(parts[0], "Renewal (as good as new), gamma gaps");
  assert.equal(parts[1], "mean time between failures 418 hours (at least 359, 90% one-sided)");
  assert.equal(paramLabel(r, "beta"), "Rate β (per hour)");
  assert.equal(paramLabel({ ...r, renewal: { dist: "lognormal" } }, "sigma"), "Log-spread σ");
});

test("a Fit best result says it was chosen, and by what", async () => {
  const { recurrentAnswer } = await import("./recurrentResults.js");
  const r = { family: "nhpp", model: { id: "crow_amsaa", name: "Crow-AMSAA (NHPP)" }, n_systems: 1, n_events: 40,
    selection: { criterion: "aic", criterion_label: "AIC", candidates: [{ id: "crow_amsaa" }, { id: "hpp" }, { id: "cox_lewis" }] } };
  assert.ok(recurrentAnswer(r).includes("chosen by Fit best: lowest AIC of 3 models"));
});

test("clippedPct: a restored share outside 0%–100% is shown clipped and labelled", () => {
  assert.equal(clippedPct(0.52), "52%");
  assert.equal(clippedPct(0), "0%");
  assert.equal(clippedPct(-0.005), "0% (clipped; unclipped −0.5%)");
  assert.equal(clippedPct(1.14), "100% (clipped; unclipped 114%)");
  assert.equal(signedPct(-0.14), "−14%");
});

test("an unsaved Goel-Okumoto fit offers Plan ahead › Release time, asking for the save (SWR-J03)", () => {
  const go = { family: "nhpp", model: { id: "goel_okumoto" }, mcf: { observed: { x: [1, 2] } } };
  assert.deepEqual(planViews(go).map((v) => v.value), []);
  assert.ok(!recurrentTabs(go).some((t) => t.id === "plan"));
  const unsaved = planViews(go, { unsaved: true }).map((v) => v.value);
  assert.deepEqual(unsaved, planViews(go, { modelId: "m1" }).map((v) => v.value));
  assert.ok(unsaved.includes("release"));
  assert.ok(recurrentTabs(go, { unsaved: true }).some((t) => t.id === "plan"));
  // The save opens the saved model at that view: ?tab=release.
  assert.deepEqual(resolveRecurrentTab(recurrentTabs(go, { modelId: "m1" }), "release"), { tab: "plan", view: "release" });
});

test("a covariate model's curve keeps the chosen values' ratio past the last failure (ANA-RCE-10)", async () => {
  const { covariateScale } = await import("./recurrentResults.js");
  // Inland at t = 7,000 h: N = 18.336 against the fleet average's 14.02 (exp(0.5 γ) apart). The
  // saved curve ends at 6,990 h, so the average at 7,000 isn't on it (null): the server's ratio
  // 18.336 / 14.02 = 1.3078 still scales the whole curve, never 1 (the fleet average).
  assert.ok(Math.abs(covariateScale({ curve_ratio: 18.336 / 14.02, expected: { value: 18.336 } }, null) - 1.3078) < 1e-4);
  // A server answer without the ratio: N(t) over the curve's own value at t, inside the curve.
  assert.equal(covariateScale({ expected: { value: 6 } }, 4), 1.5);
  assert.equal(covariateScale({ expected: { value: 6 } }, null), 1);
  assert.equal(covariateScale(null, 4), 1);
});

test("the growth projection labels the demonstrated MTBF by its basis and marks upper limits (TQE-J09)", async () => {
  const { projectionStats } = await import("./recurrentResults.js");
  const f = (v) => String(v);
  const crow = projectionStats({ demonstrated_basis: "crow_amsaa", demonstrated: { mtbf: 313.6 },
    projected: { mtbf: 736, at_most: true }, growth_potential: { mtbf: 888.9, at_most: true } }, "hours", f, 291);
  assert.equal(crow[0].label, "Demonstrated at T, shape corrected for bias (hours)");
  assert.match(crow[0].hint, /Crow-AMSAA at T.* The model’s MTBF now, 291, uses the shape as fitted\.$/); // why the two differ
  assert.equal(crow[1].label, "Projected MTBF, at most (hours)");
  assert.equal(crow[2].label, "Growth potential, at most (hours)");
  const plain = projectionStats({ demonstrated_basis: "average", demonstrated: { mtbf: 36.36 },
    projected: { mtbf: 62.8 }, growth_potential: { mtbf: 78.43 } }, "", f);
  assert.deepEqual(plain.map((s) => s.label), ["Average over the test", "Projected MTBF", "Growth potential"]);
  assert.equal(plain[0].hint, "Test time ÷ failures");
});

test("the Duane plot names both slopes, the data's and the model's (−0.24 beside β 1.4)", () => {
  const x = [100, 200, 400, 800, 1600];
  const r = { model: { id: "crow_amsaa" }, mcf: { observed: { x, mcf: x.map((t) => (t / 100) ** 1.2) }, fitted: { x, mcf: x.map((t) => (t / 100) ** 1.4) } } };
  assert.equal(growingCheck(r).words, "Slope of this plot: −0.2 through the data, −0.4 on the model's line (1 − β).");
  assert.match(growingCheck({ ...r, model: { id: "cox_lewis" } }).words, /on the model's line\.$/);
});

test("the strongest effect carries its level, rounded as on the Effects tab", () => {
  const line = recurrentAnswer({ kind: "recurrent_regression", family: "regression", ci_level: 0.9, model: { id: "pi", name: "Proportional intensity", family: "regression" },
    coefficients: [{ name: "depot: West", ratio: 1.03, ratio_ci: [0.775, 1.37] }] });
  assert.ok(line.some((p) => /×1\.03 \(0\.775 to 1\.37, 90% two-sided\)/.test(p)), line.join(" | "));
});

test("a cause was last seen at its curve's last step, not where the record ends", () => {
  assert.equal(lastStep({ x: [118.4, 423, 3400], mcf: [1, 2, 2] }), 423);
  assert.equal(lastStep({ x: [10], mcf: [1] }), 10);
  assert.equal(lastStep({ x: [100], mcf: [0] }), null);
  assert.equal(lastStep(null), null);
});

test("trials one block a row are said as blocks, with their own first tab", () => {
  const r = { unit: "Trials", n_systems: 1, n_events: 21, end_of_observation: 100, rocof: 0.12, mtbf: 8.4, model: { id: "crow_amsaa", name: "Crow-AMSAA (NHPP)" },
    termination: { kind: "time", end: 100, source: "inspections" }, trials: { blocks: [{}, {}, {}, {}, {}], ahead: [] },
    faults: { finite: true, remaining: 3 } };
  assert.equal(recurrentAnswer(r).join(" · "), "Crow-AMSAA (NHPP) · reliability now 88.0% a trial · 21 failures in 100 trials, 5 blocks");
  assert.equal(recurrentTabs(r)[0].label, "Reliability by block");
  assert.equal(recurrentTabs({ ...r, trials: undefined })[0].label, "Failures over time");
});

test("on success or failure trials the rate is said as the reliability of a trial", () => {
  const now = trialsReliability("Trials", 0.11942, 1, [0.0668, 0.214]);
  assert.equal(trialsShare(now), "88.1%");
  assert.equal(trialsRange(now), "78.6%–93.3%");
  // Twenty trials ahead, 2.008 failures expected.
  const next = trialsReliability("trials", 2.008, 20, [0.895, 3.28]);
  assert.equal(trialsShare(next), "90.0%");
  assert.equal(trialsRange(next), "83.6%–95.5%");
  assert.equal(trialsReliability("hours", 0.12), null); // a rate per hour isn't a chance
  assert.equal(trialsReliability("trials", 1.4), null); // nor is more than one failure a trial
  assert.equal(trialsReliability("trials", null), null);
  assert.equal(mtbfWords({ unit: "Trials", mtbf: 8.37, rocof: 0.11942, rocof_ci: [0.0668, 0.214], ci_level: 0.9 }),
    "reliability now 88.1% a trial (78.6% to 93.3%, 90% two-sided)");
});

test("intervalRangeText: both ends, or no upper limit; nothing without a range", () => {
  assert.equal(intervalRangeText({ ci: [18512, null] }, "hours"), "18,500 hours to no upper limit");
  assert.equal(intervalRangeText({ ci: [18512, 60210] }, "hours"), "18,500 hours to 60,200 hours");
  assert.equal(intervalRangeText({ ci: null, reason: "No range: built from parameters." }), null);
  assert.equal(intervalRangeText(undefined), null);
});

test("one system has no spread between systems, so no band is drawn or named", () => {
  const mcf = { x: [1, 2], mcf: [1, 2], lower: [1, 2], upper: [1, 2] };
  assert.equal(hasSpreadBand({ n_systems: 1 }, mcf), false);
  assert.equal(hasSpreadBand({ n_systems: 5 }, mcf), true);
  assert.equal(hasSpreadBand({ n_systems: 5 }, { x: [1], mcf: [1] }), false);
});

test("every Plan ahead view has a line for Use this model", () => {
  assert.deepEqual(Object.keys(PLAN_STEPS).sort(), Object.keys(PLAN_LABELS).sort());
});

test("one system's headline counts the failures in each half of its record; a fleet's doesn't", () => {
  const one = { n_systems: 1, trend_tests: [{ id: "laplace", halves: [8, 15] }] };
  assert.equal(halvesWords(one), "8 failures in the first half of the record, 15 in the second");
  assert.equal(halvesWords({ ...one, trend_tests: [{ id: "laplace", halves: [1, 4] }] }), "1 failure in the first half of the record, 4 in the second");
  assert.equal(halvesWords({ ...one, n_systems: 4 }), null);
  assert.equal(halvesWords({ n_systems: 1 }), null);
  assert.ok(recurrentAnswer(one).includes("8 failures in the first half of the record, 15 in the second"));
  // Counted from the first failure: the count agrees with a list that has that one too.
  assert.ok(recurrentAnswer({ ...one, n_events: 23 }, { afterFirst: true }).includes("1 system, 23 failures after the first"));
});
