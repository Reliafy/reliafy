import { test } from "node:test";
import assert from "node:assert/strict";
import { intervalPlans, intervalWords, planOf, recordEndMarker, recordEndWords, repairsOnlyWords } from "./overhaulAnswer.js";
import { horizonWords } from "./recurrentResults.js";

test("one system's record against its interval, either side of it", () => {
  assert.deepEqual(recordEndWords({ t: 983, cost_rate: 155 }, 945, "days"),
    { label: "Past the interval at the end of its record", value: "38 days", hint: "its record ends at 983 days" });
  assert.equal(recordEndWords({ t: 600 }, 945, "days").label, "From the end of its record to the interval");
  // The record's end as the headline has it, not rounded again.
  assert.equal(recordEndWords({ t: 1031 }, 1123.6, "days").hint, "its record ends at 1,031 days");
  // The end, the time left and the interval add up as they're shown.
  assert.equal(recordEndWords({ t: 1031 }, 1123.6, "days").value, "93 days");
  assert.equal(intervalWords(1123.6, { t: 1031 }, "days"), "1,124 days");
  assert.equal(recordEndWords({ t: 8.25 }, 9.314, "years").value, "1.06 years");
  assert.equal(intervalWords(1123.6, null, "days"), "1,120 days");
  assert.equal(recordEndWords(null, 945), null);
  assert.equal(recordEndWords({ t: 983 }, null), null);
});

test("the record's end is marked on the cost curve at its own cost rate", () => {
  const m = recordEndMarker({ t: 983, cost_rate: 155 }, 945);
  assert.deepEqual([m.x, m.y, m.text], [[983], [155], ["Record ends<br>983"]]);
  // On the side away from the optimum's own label.
  assert.equal(m.textposition, "bottom right");
  assert.equal(recordEndMarker({ t: 983, cost_rate: 155 }, 1120).textposition, "bottom left");
});

test("the change against repairs alone names what it's costed over", () => {
  assert.deepEqual(repairsOnlyWords(16.1, 3360, 1120, "days"), {
    label: "Cost rate change against repairs only", value: "−16%", hint: "repairs only, costed over 3 intervals (3,360 days)" });
  assert.equal(repairsOnlyWords(null, 3360, 1120), null);
});

test("the best interval stands beside the other ways to run the system, each with its cost rate", () => {
  const answer = { optimal: { interval: 1123.6, cost_rate: 147.1 }, failure_limit: { failure_count: 25, cost_rate: 144.1, expected_time: 1082 },
    never_overhaul: { horizon: 3370.8, cost_rate: 175.3 } };
  const rows = intervalPlans(answer, { end: { t: 1031, cost_rate: 147.4 }, ut: "days", had: "23 after the first" });
  assert.deepEqual(rows.map((r) => [r.label, r.interval ?? null]), [
    ["Best interval", "1,124"],
    ["Best number of failures: renew at the 25th (its record has 23 after the first)", null],
    ["Renewed at the end of its record", "1,031"],
    ["Repairs only, over 3 intervals (3,370 days)", null]]);
  assert.deepEqual(rows.map((r) => r.against && Number(r.against.toFixed(2))), [null, -2.04, 0.2, 19.17]);
  // A fleet has no one record to end, and its interval keeps three figures.
  assert.deepEqual(intervalPlans(answer, { ut: "days" }).map((r) => r.id), ["best", "failures", "never"]);
  assert.equal(intervalPlans(answer)[0].interval, "1,120");
  assert.deepEqual(intervalPlans(null), []);
});

test("a plan names the failure it replaces at", () => {
  assert.equal(planOf({ label: "Run to failure: repair, then replace at a failure", failure_count: 13 }),
    "Run to failure: repair, then replace at the 13th failure");
  assert.equal(planOf({ label: "Run to failure: repair, then replace at a failure", failure_count: 21 }, true),
    "Best number of failures: renew at the 21st");
  assert.equal(planOf({ label: "Run to failure: repair, then replace at a failure", failure_count: 25 }, true, 23),
    "Best number of failures: renew at the 25th (its record has 23)");
  assert.equal(planOf({ label: "Replace at the interval now" }), "Replace at the interval now");
});

test("a unit never renewed is costed over so many intervals", () => {
  assert.equal(horizonWords(2835, 945, "days"), "3 intervals (2,840 days)");
  assert.equal(horizonWords(1000, 945, "days"), "1,000 days");
});
