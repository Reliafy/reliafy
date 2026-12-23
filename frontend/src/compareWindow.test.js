import { test } from "node:test";
import assert from "node:assert/strict";
import { failedPct, pointsRange, pointsText, windowText } from "./compareWindow.js";

test("the automatic window says it is the last time of the group whose data ends first", () => {
  const t = windowText({ tau_source: "auto", tau_group: "A" }, "1,233 cycles");
  assert.match(t, /^Window 1,233 cycles, set automatically: the last time seen in group A, whose data ends first\./);
  assert.match(t, /Type a shorter Window/);
});

test("a typed window says so, and a capped one says why it was cut", () => {
  assert.equal(windowText({ tau_source: "given", tau_group: "A" }, "500 h"),
    "Window 500 h, as you set it. Average lives count time up to it only.");
  assert.match(windowText({ tau_source: "capped", tau_group: "B" }, "900 h"), /was longer, so it was cut to the last time seen in group B/);
});

test("the fraction failed by the window, in percent and percentage points", () => {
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
  assert.deepEqual(rows[1], { key: "Low duty|High duty", pair: "Low duty vs High duty", chi2: "30", p: "0.0001", adjusted: "0.0003" });
  assert.deepEqual(pairwiseRows({}, String, String), []);
  assert.match(UNADJUSTED_NOTE, /not adjusted for multiple comparisons/);
});

test("a comparison downloads as one row per group, with its Weibull, then the tests", async () => {
  const { comparisonRows } = await import("./compareWindow.js");
  const [head, a, b, gap, tests, first] = comparisonRows({
    group_column: "supplier", unit: "months", tau: 24, ci_level: 0.9, reference: "A",
    groups: [
      { group: "A", units: 400, failures: 40, median: null, rmst: 22.1, rmst_lower: 21.8, rmst_upper: 22.4, failed_by_tau: 0.184,
        failed_by_tau_upper: 0.226, weibull: { beta: 1.57, beta_ci: [1.26, 1.96], alpha: 64.4, alpha_ci: [50, 80], b10: 15.3, b10_lower: 13.4 } },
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
  assert.equal(b[head.indexOf("Difference from A")], 0.09);
  assert.deepEqual(gap, []);
  assert.equal(tests[0], "Test");
  assert.deepEqual(first, ["Log-rank", 4.53, 1, 0.033]);
});
