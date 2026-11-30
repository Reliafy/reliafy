import { test } from "node:test";
import assert from "node:assert/strict";
import { blockConversion, echoUnits, needsUsageRate, rateWords, unitFactor, usageRate } from "./unitConvert.js";

test("same-kind units convert with the app's calendar convention", () => {
  assert.equal(unitFactor("Days", "Hours"), 24);
  assert.equal(unitFactor("Months", "Hours"), (365.25 / 12) * 24);
  assert.equal(unitFactor("Years", "Days"), 365.25);
  assert.ok(Math.abs(unitFactor("Miles", "km") - 1.609344) < 1e-12);
});

test("other kinds, blank, unknown and equal units don't convert", () => {
  for (const [a, b] of [["Cycles", "Hours"], ["km", "Hours"], ["", "Hours"], ["Days", ""], ["hrs", "Hours"],
    ["flight hours", "Hours"]]) {
    assert.equal(unitFactor(a, b), null, `${a} → ${b}`);
  }
});

test("a block says what was converted", () => {
  const c = blockConversion({ unit: "Days", distribution_id: "weibull" }, "Hours");
  assert.equal(c.text, "Fitted in days, shown in hours");
  assert.equal(blockConversion({ unit: "Days", kind: "joint" }, "Hours"), null);
  assert.equal(blockConversion({ unit: "Cycles" }, "Hours"), null);
  assert.equal(blockConversion(null, "Hours"), null);
});

// #904: a model in another kind of unit (cycles in an hours diagram) needs the block's usage rate.
test("a cycles model in an hours diagram needs a usage rate, then converts by it", () => {
  const cycles = { source: "saved", kind: "distribution", unit: "Cycles", modelId: "m1" };
  assert.equal(needsUsageRate(cycles, "Hours"), true);
  assert.equal(blockConversion(cycles, "Hours"), null);
  assert.deepEqual(rateWords("Cycles", "Hours"), { from: "cycles", to: "hours", per: "hour", label: "Cycles per hour" });
  const at30 = { ...cycles, usage_rate: 30 };
  assert.equal(needsUsageRate(at30, "Hours"), false);
  assert.equal(needsUsageRate(at30, "Hours", { withRate: true }), true);
  const conv = blockConversion(at30, "Hours");
  assert.equal(conv.factor, 1 / 30);
  assert.equal(conv.text, "Fitted in cycles, used at 30 cycles per hour");
  // 3,000 cycles is 100 hours at 30 an hour.
  assert.deepEqual(echoUnits(at30, "Hours"), { own: "Cycles", other: "Hours", factor: 1 / 30 });
  // Not for days (the calendar converts), a blank unit, running time of the diagram's own unit,
  // a bad rate, or a life on two clocks (it has its own rate).
  assert.equal(needsUsageRate({ ...cycles, unit: "Days" }, "Hours"), false);
  assert.equal(needsUsageRate({ ...cycles, unit: "" }, "Hours"), false);
  assert.equal(needsUsageRate({ ...cycles, unit: "flight hours" }, "Hours"), false);
  assert.equal(usageRate({ ...cycles, usage_rate: -1 }), null);
  assert.equal(usageRate({ ...cycles, usage_rate: "abc" }), null);
  assert.equal(usageRate({ kind: "two_clock", usage_rate: 3 }), null);
});
