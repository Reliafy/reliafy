import { test } from "node:test";
import assert from "node:assert/strict";
import { currentInterval, savingsAYear, ffiCsvRows, optimumInterval, pythonBody, replacementCsvRows, sensitivityRange } from "./strategyExport.js";

test("the optimum's interval reads as a 90% two-sided range, with run to failure at an end", () => {
  assert.equal(optimumInterval({ lower: 317.2, upper: 438.9 }, "hours"), "317–439 hours · 90% two-sided");
  assert.equal(optimumInterval({ lower: 3000, upper: null, upper_run_to_failure: true }, "h"),
    "3,000 h up to run to failure · 90% two-sided");
  assert.equal(optimumInterval({ lower: null, upper: null, lower_run_to_failure: true, upper_run_to_failure: true }),
    "run to failure at both ends · 90% two-sided");
  assert.equal(optimumInterval(null), "");
});

test("the sensitivity check is a bare range, never labelled as an interval", () => {
  assert.equal(sensitivityRange({ lower: 1764, upper: 2266 }, "h"), "1,760–2,270 h");
  assert.equal(sensitivityRange({ lower: null, upper: 3 }), "");
});

test("the replacement CSV is the curve drawn", () => {
  const rows = replacementCsvRows({ unit: "hours", run_to_failure_cost_rate: 3.5, curve: { t: [10, 20], cost_rate: [5, null] } });
  assert.deepEqual(rows, [["replacement_age (hours)", "age_replacement_cost_rate", "run_to_failure_cost_rate"],
    [10, 5, 3.5], [20, "", 3.5]]);
});

test("the failure-finding CSV lists its figures with the interval's ends", () => {
  const rows = ffiCsvRows({ unit: "months", target_availability: 0.99, interval: 8.08, interval_ci: { lower: 5.6, upper: 11.6 },
    mttf: 401, renewed_at_test: true, shortcut_interval: 8.03, other_interval: null });
  assert.deepEqual(rows.slice(0, 5), [["quantity", "value", "unit"], ["target_availability", 0.99, ""],
    ["test_interval", 8.08, "months"], ["test_interval_lower_90_two_sided", 5.6, "months"],
    ["test_interval_upper_90_two_sided", 11.6, "months"]]);
});

test("the Python download takes only the fields its route knows", () => {
  assert.deepEqual(pythonBody("optimal-replacement", { distribution_id: "weibull", params: [], planned_cost: 1,
    unplanned_cost: 2, current_interval: 1000, position_id: "p", model_id: "m", extras: null }),
  { distribution_id: "weibull", params: [], planned_cost: 1, unplanned_cost: 2, current_interval: 1000, model_id: "m" });
});

test("a year's saving is against run to failure, and against the interval in use now when there is one", () => {
  const result = { yearly: { saving_per_year: 680, cost_per_year: 3927 } };
  assert.deepEqual(savingsAYear(result, 60), { rtf: 40800, now: null });
  assert.deepEqual(savingsAYear({ ...result, current: { cost_per_year: 4287 } }, 60), { rtf: 40800, now: 21600 });
  assert.deepEqual(savingsAYear({}), { rtf: null, now: null });
});

test("the interval in use now reads as its cost rate and its share above the lowest", () => {
  const at1000 = { interval: 1000, cost_rate: 1.4338, minimum: "optimum", above_minimum: 0.1399 };
  const now = currentInterval(at1000, "hours", "$");
  assert.deepEqual(now.stat, { label: "Cost rate now vs the optimum", value: "+14%", hint: "$1.43 per hour at 1,000 hours" });
  assert.deepEqual(now.row, { label: "Cost rate now, at 1,000 hours", value: "$1.434 per hour" });
  // At the optimum, what the arithmetic leaves is nothing: no sign, no "+5.2e-11%". A small real one still shows.
  for (const share of [0, 5.2e-13, -5.2e-13, 4e-5]) assert.equal(currentInterval({ ...at1000, above_minimum: share }, "hours", "$").stat.value, "0%");
  assert.equal(currentInterval({ ...at1000, above_minimum: 0.0012 }, "hours", "$").stat.value, "+0.12%");
  assert.equal(currentInterval({ ...at1000, above_minimum: -0.05 }, "hours", "$").stat.value, "−5%");
  // A task planned in days on a model in hours: as it's planned, then as it's read.
  assert.equal(currentInterval({ ...at1000, interval: 240, task_interval: 10, task_unit: "days" }, "hours", "$").stat.hint,
    "$1.43 per hour at 10 days (240 hours)");
  assert.equal(currentInterval({ ...at1000, task_interval: 1000, task_unit: "hours" }, "hours", "$").stat.hint, "$1.43 per hour at 1,000 hours");
  // Where no age pays, the lowest cost rate is run to failure's; where that is 0 there is no share of it.
  assert.equal(currentInterval({ ...at1000, minimum: "run_to_failure" }, "hours", "$").stat.label, "Cost rate now vs run to failure");
  assert.deepEqual(currentInterval({ ...at1000, above_minimum: null }, "hours", "€").stat,
    { label: "Cost rate now", value: "€1.43 per hour", hint: "at 1,000 hours" });
  assert.equal(currentInterval(undefined), null);
});
