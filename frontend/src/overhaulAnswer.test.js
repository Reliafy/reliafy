import { test } from "node:test";
import assert from "node:assert/strict";
import { cheaperLimitWords, planOf, recordEndMarker, recordEndWords } from "./overhaulAnswer.js";
import { horizonWords } from "./recurrentResults.js";

test("one system's record against its interval, either side of it", () => {
  assert.deepEqual(recordEndWords({ t: 983, cost_rate: 155 }, 945, "days"),
    { label: "Past the interval at the end of its record", value: "38 days", hint: "its record ends at 983 days" });
  assert.equal(recordEndWords({ t: 600 }, 945, "days").label, "From the end of its record to the interval");
  assert.equal(recordEndWords(null, 945), null);
  assert.equal(recordEndWords({ t: 983 }, null), null);
});

test("the record's end is marked on the cost curve at its own cost rate", () => {
  const m = recordEndMarker({ t: 983, cost_rate: 155 });
  assert.deepEqual([m.x, m.y, m.text], [[983], [155], ["Record ends 983"]]);
  assert.equal(m.textposition, "bottom right");
});

test("a cheaper plan that counts failures says which one, when, and by how much", () => {
  const limit = { failure_count: 21, cost_rate: 98, expected_time: 930 };
  assert.equal(cheaperLimitWords(limit, 100, { currency: "$", unit: "Days", ut: "days" }),
    "A plan with a lower cost rate: repair, then renew at the 21st failure, about 930 days in. $98 a day, 2.0% less than this plan.");
  assert.equal(cheaperLimitWords({ ...limit, cost_rate: 101 }, 100, { currency: "$" }), null);
  assert.equal(cheaperLimitWords(null, 100, { currency: "$" }), null);
});

test("a plan names the failure it replaces at", () => {
  assert.equal(planOf({ label: "Run to failure: repair, then replace at a failure", failure_count: 13 }),
    "Run to failure: repair, then replace at the 13th failure");
  assert.equal(planOf({ label: "Run to failure: repair, then replace at a failure", failure_count: 21 }, true),
    "Run to failure: repair, then renew at the 21st failure");
  assert.equal(planOf({ label: "Replace at the interval now" }), "Replace at the interval now");
});

test("a unit never renewed is costed over so many intervals", () => {
  assert.equal(horizonWords(2835, 945, "days"), "3 intervals (2,840 days)");
  assert.equal(horizonWords(1000, 945, "days"), "1,000 days");
});
