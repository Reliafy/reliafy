import { test } from "node:test";
import assert from "node:assert/strict";
import { chartNote, failedPct, halfFailedAt, pointsRange, pointsText, rangeMethod, weibullTraces, windowText } from "./compareWindow.js";

test("the age compared up to says it is the last time of the group whose data ends first", () => {
  const t = windowText({ tau_source: "auto", tau_group: "A" }, "1,233 cycles");
  assert.match(t, /^Compared up to 1,233 cycles, set automatically: the last time seen in group A, whose data ends first\./);
  assert.doesNotMatch(t, /[Ww]indow/);
});

test("a typed age says so, and a capped one says why it was cut", () => {
  assert.equal(windowText({ tau_source: "given", tau_group: "A" }, "500 h"),
    "Compared up to 500 h, as you set it. Average lives count time up to it only.");
  assert.match(windowText({ tau_source: "capped", tau_group: "B" }, "900 h"), /was longer, so it was cut to the last time seen in group B/);
});

test("the age half of all the units had failed by, weighted by each group's units", () => {
  const groups = [
    { units: 30, curve: { x: [0, 100, 200, 300], R: [1, 0.8, 0.4, 0.1] } },
    { units: 10, curve: { x: [0, 150, 300], R: [1, 0.9, 0.5] } },
  ];
  // At 150: (30 × 0.8 + 10 × 0.9) / 40 = 0.825; at 200: (30 × 0.4 + 9) / 40 = 0.525; at 300: 0.2.
  assert.equal(halfFailedAt({ groups, tau: 1000 }), 300);
  assert.equal(halfFailedAt({ groups, tau: 300 }), null, "already compared there");
  assert.equal(halfFailedAt({ groups: [groups[0], { units: 10, curve: { x: [0, 250], R: [1, 0.9] } }], tau: 250 }), null,
    "past the last age every group has data");
  assert.equal(halfFailedAt({ groups: [{ units: 5, curve: { x: [0, 10], R: [1, 0.9] } }], tau: 10 }), null, "half never failed");
  assert.equal(halfFailedAt(null), null);
});

test("each group's Weibull is drawn over its curve, in its colour, for up to four groups", () => {
  const g = (group) => ({ group, units: 5, curve: { x: [0, 100], R: [1, 0.5] }, weibull: { alpha: 100, beta: 2 } });
  const t = weibullTraces({ groups: [g("a"), { ...g("b"), weibull: { reason: "too few" } }] }, { a: "red", b: "blue" });
  assert.equal(t.length, 1);
  assert.deepEqual([t[0].line.color, t[0].line.dash, t[0].showlegend, t[0].y[0]], ["red", "dash", false, 1]);
  assert.ok(Math.abs(t[0].y[100] - Math.exp(-1)) < 1e-12);
  assert.deepEqual(weibullTraces({ groups: ["a", "b", "c", "d", "e"].map(g) }, {}), []);
});

test("the fraction failed by an age, in percent and percentage points", () => {
  assert.equal(failedPct(0.18383665993276022), "18.4%");
  assert.equal(failedPct(0.2744954763380848), "27.4%");
  assert.equal(failedPct(null), "—");
  assert.equal(pointsText(0.09065881640532458), "+9.07 points");
  assert.equal(pointsText(-0.0123), "−1.23 points");
  assert.equal(pointsRange(0.01594010997630277, 0.1653775228343464), "1.59 to 16.5 points");
  assert.equal(pointsRange(-0.02, 0.1), "−2 to 10 points");
});

test("each pair's log-rank with Holm's adjustment, and the unadjusted note (ANA-NRP-31)", async () => {
  const { UNADJUSTED_NOTE, pairwiseRows } = await import("./compareWindow.js");
  const result = { pairwise: { method: "Holm", count: 3, pairs: [
    { a: "Low duty", b: "Medium duty", statistic: 2.5, p_value: 0.11, p_adjusted: 0.11 },
    { a: "Low duty", b: "High duty", statistic: 30, p_value: 0.0001, p_adjusted: 0.0003 },
  ] } };
  const rows = pairwiseRows(result, (p) => String(p), (v) => String(v));
  assert.deepEqual(rows[1], { key: "Low duty|High duty", pair: "Low duty vs High duty", chi2: "30", p: "0.0001", adjusted: "0.0003", swap: "—" });
  assert.deepEqual(pairwiseRows({}, String, String), []);
  assert.match(UNADJUSTED_NOTE, /not adjusted for multiple comparisons/);
});

test("pairs whose failure rates swap with age say where, beside their p-value and in the file", async () => {
  const { comparisonRows, pairwiseRows, swapText } = await import("./compareWindow.js");
  const swaps = [{ a: "HX-8", b: "TS-12", at: 837, faster_before: "HX-8", faster_after: "TS-12" }];
  const pairs = [{ a: "HX-8", b: "KV-10", statistic: 20, p_value: 1e-5, p_adjusted: 2e-5 }, { a: "HX-8", b: "TS-12", statistic: 0.02, p_value: 0.87, p_adjusted: 0.87 }];
  const result = { unit: "Days", tau: 900, groups: [], swaps, pairwise: { method: "Holm", count: 3, pairs } };
  assert.equal(swapText(swaps[0], "days"), "HX-8 vs TS-12: HX-8 fails faster up to 837 days, TS-12 after");
  assert.deepEqual(pairwiseRows(result, String, String).map((r) => r.swap), ["—", "at 837 days: HX-8 before, TS-12 after"]);
  const rows = comparisonRows(result);
  assert.deepEqual(rows.find((r) => r[0] === "HX-8 vs TS-12"), ["HX-8 vs TS-12", 0.02, 0.87, 0.87]);
  assert.deepEqual(rows.at(-1), ["HX-8 vs TS-12", 837, "HX-8", "TS-12"]);
});

test("an age typed in reads back as typed", async () => {
  const { tauNumber } = await import("./compareWindow.js");
  assert.equal(tauNumber({ tau: 1826, tau_source: "given" }), "1,826");
  assert.equal(tauNumber({ tau: 1233.4, tau_source: "auto" }), "1,230");
});

test("a comparison downloads as one row per group, with its Weibull, then the tests", async () => {
  const { comparisonRows } = await import("./compareWindow.js");
  const [head, a, b, gap, tests, first] = comparisonRows({
    group_column: "supplier", unit: "months", tau: 24, ci_level: 0.9, reference: "A",
    groups: [
      { group: "A", units: 400, failures: 40, median: null, rmst: 22.1, rmst_lower: 21.8, rmst_upper: 22.4, failed_by_tau: 0.184,
        failed_by_tau_upper: 0.226, rate: { value: 0.0021, ci: [0.0016, 0.0027] }, weibull: { beta: 1.57, beta_ci: [1.26, 1.96], alpha: 64.4, alpha_ci: [50, 80], b10: 15.3, b10_lower: 13.4 } },
      { group: "B", units: 400, failures: 1, rmst: 21.2, weibull: { reason: "needs at least 2 failures" } },
    ],
    rmst_differences: [{ group: "B", difference: -0.9, lower: -1.5, upper: -0.3 }],
    failed_by_tau_differences: [{ group: "B", difference: 0.09, lower: 0.016, upper: 0.165 }],
    tests: [{ label: "Log-rank", statistic: 4.53, dof: 1, p_value: 0.033 }],
  });
  assert.equal(head.length, a.length);
  assert.equal(head.length, b.length);
  assert.equal(a[head.indexOf("Weibull shape β")], 1.57);
  assert.equal(b[head.indexOf("Weibull shape β")], "");
  assert.equal(a[head.indexOf("Failures a year (% of units): 90% upper")], 0.0027 * 1200); // as the page quotes it
  assert.equal(b[head.indexOf("Failed by 24 (months), difference from A: 90% lower")], 0.016);
  assert.equal(new Set(head).size, head.length); // no two columns share a name
  assert.deepEqual(gap, []);
  assert.equal(tests[0], "Test");
  assert.deepEqual(first, ["Log-rank", 4.53, 1, 0.033]);
});

test("a group's failure rate is quoted the way its time unit is: a year's share, per million hours, or per 1,000", async () => {
  const { rateScale, rateText } = await import("./compareWindow.js");
  const said = (unit, value, ci) => {
    const result = { unit, groups: [{ rate: { value, ci } }] };
    const scale = rateScale(result);
    return [scale.label, rateText(result.groups[0].rate, scale)];
  };
  // 1,206 failures over 25.45 million drive-days: 1.73% a year.
  assert.deepEqual(said("days", 1206 / 25454528, [4.5162e-5, 4.9649e-5]), ["Failures a year", { value: "1.73%", range: "1.65–1.81%" }]);
  assert.equal(said("hours", 2e-6, [1e-6, 3e-6])[0], "Failures per million hours");
  assert.equal(said("hours", 2e-6, [1e-6, 3e-6])[1].value, "2");
  assert.equal(said("cycles", 0.002, [0.001, 0.003])[0], "Failures per 1,000 cycles");
  assert.equal(said("km", 2e-6, [1e-6, 3e-6])[0], "Failures per 1,000,000 km");
  assert.equal(rateScale({ unit: "days", groups: [{ rate: { value: 0 } }, {}] }), null);
  assert.equal(rateText({ value: null }, { factor: 1 }), null);
});

test("the line under the answer says every column the rows were read by", async () => {
  const { readAsText } = await import("./compareWindow.js");
  assert.equal(readAsText({ failed: 3396, running: 116604, status_column: "failed", entry_column: "entry_age_days", entered_late: 84067, count_column: "count" }),
    "Read as 3,396 failed, 116,604 still running (from “failed”), with “count” units a row, each watched from “entry_age_days” (84,067 entered late).");
  assert.equal(readAsText({ failed: 3, running: 0 }), "Read as 3 failed, 0 still running: every row counted as a failure.");
  assert.equal(readAsText(null), "");
});

test("the chart starts at 0 unless every curve stays well above a half", async () => {
  const { chartFloor } = await import("./compareWindow.js");
  assert.equal(chartFloor([{ curve: { R: [1, 0.865] } }, { curve: { R: [1, 0.91] } }]), 0.8);
  assert.equal(chartFloor([{ curve: { R: [1, 0.3] } }]), 0);
  assert.equal(chartFloor([{ curve: { R: [1, 0.55] } }]), 0.5);
  // With the band drawn, low enough for it.
  assert.equal(chartFloor([{ curve: { x: [0, 5], R: [1, 0.865], lower: [1, 0.74], upper: [1, 0.93] } }]), 0.7);
});

test("two or three groups' curves carry their band, on the points that have one", async () => {
  const { curveBand } = await import("./compareWindow.js");
  const g = { curve: { x: [0, 5, 9], R: [1, 0.8, 0], lower: [1, 0.7, null], upper: [1, 0.9, null] } };
  assert.deepEqual(curveBand(g, 2), { x: [0, 5], lower: [1, 0.7], upper: [1, 0.9] });
  assert.equal(curveBand(g, 4), null);
  assert.equal(curveBand({ curve: { x: [0, 5], R: [1, 0.8] } }, 2), null); // inspection windows: no band
});

test("a p-value keeps a third place while it matters", async () => {
  const { pText } = await import("./compareWindow.js");
  assert.deepEqual([0.0331, 0.004, 0.00004, 0.4249, null].map(pText), ["0.033", "0.004", "< 0.001", "0.42", "—"]);
});

test("what was compared, in a line", async () => {
  const { askedText } = await import("./compareWindow.js");
  assert.equal(askedText({ timeCol: "months", groupCol: "supplier", censorCol: "running" }), "months by supplier, failed or running from running");
  assert.equal(askedText({ timeCol: "seen", endCol: "found", groupCol: "route" }), "seen to found by route");
});

test("late entry switched off is said beside the answer, with how many units it changes", async () => {
  const { fromNewText } = await import("./compareWindow.js");
  assert.equal(fromNewText({ entry_column: "entry" }), null);
  assert.equal(fromNewText(null), null);
  assert.match(fromNewText({ entry_set_aside: { column: "entry_age_days", entered_late: 84067 } }),
    /^84,067 units entered late in this data \(“entry_age_days”\) and are counted here from new/);
});

test("the settings count units where a row stands for many, and say rows where the units aren't known", async () => {
  const { statusCounts } = await import("./compareWindow.js");
  const values = [{ label: "1", rows: 3294 }, { label: "0", rows: 83301 }];
  const meaning = (label) => (label === "1" ? 0 : 1);
  assert.deepEqual(statusCounts(values, meaning), { failed: 3294, running: 83301, units: true });
  assert.deepEqual(statusCounts(values, meaning, { 1: 3396, 0: 116604 }, true), { failed: 3396, running: 116604, units: true });
  assert.equal(statusCounts(values, meaning, null, true).units, false);
  assert.equal(statusCounts(values, () => null), null);
});

test("the ranges' method names the groups at 0% or 100%, whose bounds are exact", () => {
  assert.equal(rangeMethod({ groups: [{ group: "A" }, { group: "B", failed_by_tau_exact: false }] }), "interval from Greenwood's variances.");
  assert.equal(rangeMethod({ groups: [{ group: "new", failed_by_tau_exact: true }, { group: "old" }] }),
    "interval from Greenwood's variances; new: none or all failed by then, so exact binomial (Clopper–Pearson) bounds.");
});

test("the line under the chart says what is drawn: steps, bands and Weibulls, whichever are there", () => {
  const steps = "Steps: each group’s own data, no distribution assumed (Kaplan–Meier)";
  assert.equal(chartNote({ ci_level: 0.9 }, 2, 2), `${steps}, with its 90% two-sided band. Dashes: a Weibull fitted to that group alone, hidden where it follows the steps.`);
  assert.equal(chartNote({ ci_level: 0.9 }, 2, 0), `${steps}, with its 90% two-sided band.`);
  assert.equal(chartNote({ windows: true }, 0, 2), "Steps: each group’s own data, no distribution assumed (Turnbull). Dashes: a Weibull fitted to that group alone, hidden where it follows the steps.");
  assert.equal(chartNote({}, 0, 0), "");
});
