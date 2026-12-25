import { test } from "node:test";
import assert from "node:assert/strict";
import { inputRows, modelText, reopenLink, savedInputs } from "./analysisInputs.js";
import { formatTarget } from "./format.js";

const weib = [{ name: "alpha", value: 4146.7 }, { name: "beta", value: 3.073 }];

test("a saved analysis lists what it was worked out from", () => {
  const rows = inputRows("optimal_replacement", {
    model_name: "SP-200 impellers", unit: "Hours", planned_cost: 2500, unplanned_cost: 14000, use_per_year: 6000,
    units: 30, distribution_id: "weibull", params: weib,
  }, "$");
  assert.deepEqual(rows.map((r) => [r.label, r.value]), [
    ["Model", "SP-200 impellers"], ["Time unit", "Hours"], ["Planned replacement cost", "$2,500"],
    ["Unplanned (failure) cost", "$14,000"], ["Use a year, per unit", "6,000 hours"], ["Units", "30"],
  ]);
  const ffi = inputRows("failure_finding", { distribution_id: "exponential", params: [{ name: "failure_rate", value: 0.002491 }],
                                             target_availability: 0.995, unit: "Months" });
  assert.equal(ffi.find((r) => r.label === "Target availability").value, "99.5%");
  assert.equal(ffi.find((r) => r.label === "Model").value, "Exponential (failure rate λ 2.491 per 1,000 months)");
  assert.equal(ffi.find((r) => r.label === "Each test").value, "renews the device");
  const cal = inputRows("calendar_replacement", {
    model_name: "Liners", unit: "Weeks", today: "2026-11-12", failure_cost: 160000,
    opportunities: [{ name: "Monthly shut", cost: 45000, every: 4, every_unit: "weeks", start: "2026-11-25" }],
  });
  assert.ok(cal.some((r) => r.value === "Monthly shut: $45,000, every 4 weeks from 2026-11-25"));
  assert.ok(cal.some((r) => r.label === "Replacing between shuts costs" && r.value === "not allowed"));
  assert.deepEqual(inputRows("compare_two", {}), []);
});

test("Open in the tool keeps the model and the figures", () => {
  assert.equal(reopenLink("optimal_replacement", { model_id: "m1", planned_cost: 2500, unplanned_cost: 14000 }).to,
               "/strategy/replacement?model=m1&planned=2500&unplanned=14000");
  assert.equal(reopenLink("failure_finding", { model_id: "m1", target_availability: 0.995 }).to,
               "/strategy/failure-finding?model=m1&target=99.5");
  assert.equal(reopenLink("calendar_replacement", { model_id: "m1" }).to, "/strategy/replacement?model=m1&mode=calendar");
  assert.equal(reopenLink("optimal_replacement", { distribution_id: "weibull", params: weib }), null);
});

test("only a saved model is kept beside the figures", () => {
  assert.deepEqual(savedInputs({ source: "saved", modelId: "m1", name: "Pumps" }), { model_id: "m1", model_name: "Pumps" });
  assert.deepEqual(savedInputs({ source: "params" }), {});
});

test("a model typed in reads by its parameters' meaning, never their raw names", () => {
  assert.equal(modelText({ distribution_id: "weibull", params: weib, unit: "Hours" }), "Weibull (scale η 4,147 hours, shape β 3.073)");
  assert.equal(modelText({ distribution_id: "weibull", params: weib }), "Weibull (scale η 4,147, shape β 3.073)");
  assert.equal(modelText({ distribution_id: "exponential", params: [{ name: "failure_rate", value: 1 / 8760 }], unit: "hours" }),
    "Exponential (failure rate λ 0.1142 per 1,000 hours)");
  assert.equal(modelText({ distribution_id: "crow_amsaa", params: [4000, 1.9], unit: "Hours" }), "Crow-AMSAA (scale α 4,000 hours, shape β 1.9)");
});

test("a target reads as typed: 99.5% is never 100%", () => {
  assert.equal(formatTarget(0.995), "99.5%");
  assert.equal(formatTarget(0.9999), "99.99%");
  assert.equal(formatTarget(0.99), "99%");
});

test("a saved sequential test lists its rule and the counts so far", () => {
  const rows = inputRows("sequential_test", {
    method: "mtbf", mtbf: 60000, good_mtbf: 120000, confidence: 0.9, producer_risk: 0.1, unit: "hours",
    failures_seen: 2, time_seen: 471168,
  });
  assert.deepEqual(rows.map((r) => [r.label, r.value]), [
    ["Test type", "MTBF (failures against test time)"], ["MTBF to demonstrate", "60,000 hours"],
    ["A good design's MTBF", "120,000 hours"], ["Confidence", "90%"], ["Producer's risk", "10%"],
    ["Failures so far", "2"], ["Total test time so far", "471,168 hours"],
  ]);
  assert.equal(reopenLink("sequential_test", {}), null);
});

test("a saved comparison plan lists its inputs, with the confidence's side", () => {
  const rows = inputRows("comparison_test", { kind: "logrank", hazard_ratio: 0.6, event_probability: 0.5, power: 0.9,
    confidence: 0.95, one_sided: false, looks: 3, boundary: "obrien_fleming", futility: false });
  const by = Object.fromEntries(rows.map((r) => [r.label, r.value]));
  assert.equal(by["Drop in failure rate to detect"], "40%");
  assert.equal(by.Confidence, "95% two-sided");
  assert.equal(by["Stopping boundary"], "O'Brien-Fleming type");
  assert.equal(by["Also stop early for futility"], "No");
});

test("the interval in use now is listed with the inputs and carried back to the tool", () => {
  const inputs = { model_id: "m1", unit: "Hours", planned_cost: 300, unplanned_cost: 2400, current_interval: 1000 };
  assert.deepEqual(inputRows("optimal_replacement", inputs).find((r) => r.label === "Interval now"), { label: "Interval now", value: "1,000 hours" });
  assert.equal(new URL(reopenLink("optimal_replacement", inputs).to, "https://x").searchParams.get("now"), "1000");
  const without = { ...inputs, current_interval: null };
  assert.equal(inputRows("optimal_replacement", without).some((r) => r.label === "Interval now"), false);
  assert.doesNotMatch(reopenLink("optimal_replacement", without).to, /now=/);
});

test("a saved demonstration test lists its plan, or what a finished one saw, and opens again", () => {
  const rows = (i) => inputRows("demonstration_test", i).map((r) => [r.label, r.value]);
  assert.deepEqual(rows({ method: "attribute", reliability: 0.95, confidence: 0.9, mission_time: 5000, failures: 0,
    test_multiple: 1.5, shape: 2, unit: "Cycles" }), [
    ["Test", "Planned"], ["Test type", "Pass/fail (failures against units)"], ["Target reliability", "95%"],
    ["Mission time", "5,000 cycles"], ["Confidence", "90% one-sided"], ["Failures allowed", "0"],
    ["Test length per unit", "1.5 × the mission"], ["Weibull shape β", "2"],
  ]);
  assert.deepEqual(rows({ finished: true, method: "mtbf", mtbf: 500, confidence: 0.9, test_time: 1945, failures: 2, unit: "hours" }), [
    ["Test", "Finished"], ["Test type", "MTBF (failures against test time)"], ["Target MTBF", "500 hours"],
    ["Confidence", "90% one-sided"], ["Total test time", "1,945 hours"], ["Failures seen", "2"], ["Stops", "At a set test time"],
  ]);
  // At one mission a unit the shape plays no part, so it isn't listed as if it did.
  const shape = (i) => rows({ method: "attribute", reliability: 0.95, confidence: 0.9, shape: 2, ...i }).some(([l]) => l === "Weibull shape β");
  assert.equal(shape({ test_multiple: 1 }), false);
  assert.equal(shape({ units: 20 }), true); // solved for the time each unit runs
  assert.ok(rows({ b_life: 10, mission_time: 1000, unit: "hours", producer_risk: 0.2 }).every(([l]) => l !== "Failures allowed"));
  assert.deepEqual(reopenLink("demonstration_test", { method: "mtbf" }, "a1"),
    { to: "/strategy/test-planning?saved=a1", label: "Open in Test planning" });
});

test("a saved release time lists its costs and opens again on the model, worked out", () => {
  const inputs = { model_id: "m 1", model_name: "Firmware", unit: "Hours", data_end: 800, test_cost: 62.5, fix_cost: 400, field_cost: 4500, reliability: 0.95, mission: 24 };
  const rows = Object.fromEntries(inputRows("release_time", inputs, "$").map((r) => [r.label, r.value]));
  assert.equal(rows["Testing, per hour"], "$62.5");
  assert.equal(rows["Tested so far"], "800 hours");
  assert.equal(rows["Reliability target"], "95% over 24 hours");
  assert.equal(reopenLink("release_time", inputs).to,
    "/models/recurrent/m%201?tab=release&testing=62.5&fixing=400&in_use=4500&target=0.95&mission=24");
});
