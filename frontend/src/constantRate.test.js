import test from "node:test";
import assert from "node:assert/strict";
import { countsRate, countsReading, evidenceWords, failuresProblem, modelRateReadings, rateReadings, ratesTogether, totalTime } from "./constantRate.js";

test("a total time is read as people write it", () => {
  for (const t of ["9100000", "9,100,000", "9.1e6", "9.1 million", "9.1 million hours", "9.1M"]) assert.equal(Math.round(totalTime(t, "hours")), 9100000, t);
  assert.equal(totalTime("2 years", "hours"), 17532);
  for (const t of ["", "lots", "0", "-3"]) assert.ok(Number.isNaN(totalTime(t, "hours")), t);
});

test("failures in a total time give a rate, and no failures say so", () => {
  assert.equal(countsRate({ failures: "11", time: "9.1 million" }, "hours"), 11 / 9.1e6);
  for (const c of [{ failures: "", time: "5" }, { failures: "0", time: "5" }, { failures: "2.5", time: "5" }, { failures: "2", time: "" }, undefined]) {
    assert.ok(Number.isNaN(countsRate(c, "hours")));
  }
  assert.match(failuresProblem({ failures: "0" }), /no rate to estimate/);
  assert.match(failuresProblem({ failures: "1.5" }), /whole number/);
  assert.equal(failuresProblem({ failures: "3" }), null);
  assert.equal(failuresProblem({ failures: "" }), null);
  assert.equal(countsReading({ failures: "11", time: "9100000" }, "hours"), "MTBF 827,273 hours · failure rate 1.209e-6 per hour (1,209 FIT)");
  assert.equal(countsReading({ failures: "4", time: "1000" }, "cycles"), "MTBF 250 cycles · failure rate 0.004 per cycle");
});

test("a constant rate reads per million hours and, when it's small, in FIT", () => {
  const [million, fit] = rateReadings(11 / 9.1e6, [6.7793e-7, 2.0008e-6], "hours");
  assert.deepEqual([million.value, million.ci], ["1.209", "0.6779–2.001"]);
  assert.deepEqual([fit.value, fit.ci], ["1,209", "677.9–2,001"]);
  assert.deepEqual(rateReadings(0.001, null, "hours").map((r) => r.key), ["per-million"]); // a pump: 1,000 per million hours
  assert.equal(rateReadings(0.001 * 24, null, "days")[0].value, "1,000");
  assert.deepEqual(rateReadings(0.001, null, "cycles"), []);
});

test("a constant rate with a prior: the prior's, the data's own and the two together, in one unit", () => {
  // 7 failures in 1,000 unit-days: 0.007 a day, 291.7 per million hours.
  const d = { method: "bayes", prior: [{ name: "failure_rate", median: 0.0048, lower: 0.0024, upper: 0.0096 }, { name: "B10", median: 20 }],
    posterior: [{ name: "failure_rate", median: 0.006, lower: 0.004, upper: 0.0088 }], data_rate: { value: 0.007, lower: 0.0033, upper: 0.0131 } };
  const got = ratesTogether(d, "days");
  assert.equal(got.label, "Failure rate (per million hours)");
  assert.deepEqual(got.rows.map((r) => r.name), ["The prior", "The data alone", "The two together"]);
  assert.deepEqual(got.rows.map((r) => r.text), ["200 (100–400)", "291.7 (137.5–545.8)", "250 (166.7–366.7)"]);
  // A unit that isn't time stays as it is, and data with no failures has no rate of its own.
  const cycles = ratesTogether({ ...d, data_rate: null }, "cycles", "The class's own fit");
  assert.equal(cycles.label, "Failure rate (per cycle)");
  assert.deepEqual(cycles.rows.map((r) => r.text), ["0.0048 (0.0024–0.0096)", "0.006 (0.004–0.0088)"]);
  assert.equal(ratesTogether({ ...d, posterior: [{ name: "alpha" }] }, "days"), null);
  assert.equal(ratesTogether({ ...d, method: "mle" }, "days"), null);
});

test("only a plain exponential has rate readings, and a rate from counts says what it came from", () => {
  const r = { kind: "distribution", distribution_id: "exponential", unit: "hours", params: [{ name: "failure_rate", value: 2e-6 }], rate_evidence: { r: 11, T: 9.1e6 } };
  assert.equal(modelRateReadings(r).length, 2);
  assert.deepEqual(modelRateReadings({ ...r, extras: { hr: 2 } }), []);
  assert.deepEqual(modelRateReadings({ ...r, distribution_id: "weibull" }), []);
  assert.equal(evidenceWords(r), "11 failures in 9,100,000 hours");
  assert.equal(evidenceWords({ rate_evidence: { r: 1, T: 50 } }), "1 failure in 50");
  assert.equal(evidenceWords({}), "");
});
