import test from "node:test";
import assert from "node:assert/strict";
import { modelChangedText, modelSummary } from "./modelChanged.js";

const was = { distribution_id: "weibull", unit: "Hours", params: [{ name: "alpha", value: 7000 }, { name: "beta", value: 2.2 }] };
const now = { distribution: "Weibull", distribution_id: "weibull", unit: "Hours",
  params: [{ name: "alpha", value: 6000 }, { name: "beta", value: 2.6 }] };

test("a model's summary names its distribution and parameters in plain words", () => {
  assert.equal(modelSummary(now), "Weibull, Scale η (hours) 6,000, Shape β 2.6");
  assert.equal(modelSummary({ name: "Pumps", params: [] }), "Pumps");
});

test("SUP-RET-01: the change, then the last figure beside today's", () => {
  const text = modelChangedText({ since: "2026-11-29T10:00:00+00:00", was, now,
    last: { expected: 2.7776, at: "2026-11-29T10:00:00+00:00", periods: 4, period_label: "months" } }, 3.73);
  assert.equal(text, "Model changed since 29 Nov 2026: Weibull, Scale η (hours) 7,000, Shape β 2.2 → "
    + "Weibull, Scale η (hours) 6,000, Shape β 2.6. Last figure ≈ 2.78 over 4 months (29 Nov 2026); now ≈ 3.73.");
});

test("what it was isn't known: only that it changed", () => {
  assert.match(modelChangedText({ since: "2026-11-29", was: null, now }), /^Model changed since 29 Nov 2026: now Weibull/);
  assert.equal(modelChangedText(null), null);
});
