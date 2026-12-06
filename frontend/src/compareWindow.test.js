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
