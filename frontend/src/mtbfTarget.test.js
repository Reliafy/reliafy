import test from "node:test";
import assert from "node:assert/strict";
import { besideTable, chartTop, rangeName, targetCsvRows, targetMtbf, targetStats, targetText, targetValue, targetWords, timeRange } from "./mtbfTarget.js";

test("a target is an MTBF in the clock's unit, or on trials a reliability in %", () => {
  assert.equal(targetMtbf("Hours", "570"), 570);
  assert.ok(Math.abs(targetMtbf("Trials", "95") - 20) < 1e-9);
  for (const bad of ["", " ", "0", "-3", "x"]) assert.equal(targetMtbf("Hours", bad), null);
  assert.equal(targetMtbf("Trials", "100"), null); // no number of trials gets there
  assert.equal(targetValue("trials", 20), 0.95);
  assert.equal(targetText("trials", 20), "95.0%");
  assert.equal(targetText("Hours", 570), "570 hours");
  assert.equal(targetText("Hours", 569.63), "570 hours"); // as the page's own heading rounds it
  assert.equal(targetStats({ ...fit, reach: { ...fit.reach, target: 1234 } }, "Hours")[0].label, "Reaches 1,234 hours at");
  assert.equal(targetText("Hours", null), "—");
  assert.equal(targetWords("Trials").axis, "Trials");
  assert.equal(targetWords("Hours").axis, "Time (hours)");
});

const fit = { level: 0.9, fitted: true, end: 1500, mtbf_at_end: 380,
  reach: { target: 570, at: 6070, ci: [3120, null], rising: true, more: 4570, more_ci: [1620, null] },
  curve: { t: [1000, 2000], mtbf: [320, 410], lower: [200, 250], upper: [500, 9000] } };

test("when it gets there, how much more test time that is, and where it is now", () => {
  const [at, more, now] = targetStats(fit, "Hours");
  assert.deepEqual([at.label, at.value], ["Reaches 570 hours at", "6,070 hours"]);
  assert.equal(at.hint, "from 3,120 hours, with no upper end · 90% two-sided");
  assert.deepEqual([more.label, more.value], ["More test time than the data", "4,570 hours"]);
  assert.deepEqual([now.label, now.value, now.hint], ["MTBF at the end of the data", "380 hours", "at 1,500 hours"]);
  assert.equal(timeRange([10, 20], fit, "hours"), "10–20 hours · 90% two-sided");
  assert.equal(timeRange([1800, 1.23e7], fit, "hours"), "1,800–12,300,000 hours · 90% two-sided");
  assert.equal(targetStats({ ...fit, reach: undefined }, "Hours").length, 1);
});

test("a plan has no range or data, and a constant rate never gets there", () => {
  const plan = { ...fit, fitted: false, reach: { target: 570, at: 6070, ci: null, rising: true } };
  assert.deepEqual(targetStats(plan, "Hours").map((s) => s.label), ["Reaches 570 hours at", "MTBF at the end of the plan"]);
  assert.equal(targetStats(plan, "Hours")[0].hint, "from the start");
  const flat = { ...fit, reach: { target: 570, at: null, reason: "A constant failure rate: its MTBF is 125 at every time." } };
  assert.deepEqual(targetStats(flat, "Hours")[0], { label: "Reaches 570 hours", value: "Never", hint: flat.reach.reason });
  const worse = { ...fit, reach: { ...fit.reach, target: 100, rising: false } };
  assert.equal(targetStats(worse, "Hours")[0].label, "Falls to 100 hours at");
});

test("beside another model, both at the end of this one's data and at the target", () => {
  const plan = { mtbf_at: 402.1, reach: { target: 570, at: 5210 }, curve: { t: [1000, 2000], mtbf: [330, 430] } };
  assert.deepEqual(besideTable(fit, plan, "Hours", ["Test", "Plan"]), { heads: ["Test", "Plan"], rows: [
    { label: "MTBF at 1,500 hours", values: ["380 hours", "402 hours"] },
    { label: "570 hours at", values: ["6,070 hours", "5,210 hours"] }] });
  assert.equal(besideTable(fit, null, "Hours", []), null);
  assert.deepEqual(targetCsvRows(fit, "Hours", { name: "Test", other: plan, otherName: "Plan" })[0],
    ["Time (hours)", "MTBF (hours): Test", "Lower", "Upper", "MTBF (hours): Plan"]);
  assert.deepEqual(targetCsvRows(fit, "Hours", { other: plan })[1], [1000, 320, 200, 500, 330]);
});

test("an upper bound that runs away doesn't squash the curve, and the legend says the range goes on", () => {
  assert.ok(Math.abs(chartTop(fit, "Hours") - 1254) < 1e-9);
  assert.equal(rangeName(fit, "Hours"), "90% range, continues above the chart");
  const near = { ...fit, curve: { ...fit.curve, upper: [500, 1100] } };
  assert.ok(chartTop(near, "Hours") > 1100); // the whole range is on the chart
  assert.equal(rangeName(near, "Hours"), "90% range");
  assert.equal(rangeName(fit, "Trials"), "90% range");
  assert.equal(chartTop(fit, "Trials"), 1.02);
  assert.equal(chartTop({ curve: { mtbf: [100] } }, "Hours"), 108);
});
