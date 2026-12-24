import { test } from "node:test";
import assert from "node:assert/strict";
import { countIsOld, countedText, dayText, demandText, holdBasis, orderLines, splitText, usableWhere } from "./sparesYear.js";

test("a count says how old it is", () => {
  assert.equal(countedText({ counted_on: "2026-11-13" }, "2026-11-23"), "counted 10 days ago");
  assert.equal(countedText({ counted_on: "2026-08-17" }, "2026-11-23"), "counted 14 weeks ago");
  assert.equal(countedText({ counted_on: "2025-11-23" }, "2026-11-23"), "counted 12 months ago");
  assert.equal(countedText({ counted_on: null }, "2026-11-23"), "never counted");
  assert.equal(countIsOld({ counted_on: "2026-11-13" }, "2026-11-23"), false);
  assert.equal(countIsOld({ counted_on: "2026-08-17" }, "2026-11-23"), true);
  assert.equal(countIsOld({}, "2026-11-23"), true);
});

test("the demand, the order and the hold read plainly", () => {
  const d = { mean: 5.397, low: 4, high: 7, level: 0.9, failures: 4.483, planned: 0.914 };
  // SPC-J02: the range is 90% two-sided and says so (it was the 10th–90th, "likely").
  assert.equal(demandText(d), "≈ 5.4 (4–7 · 90% two-sided)");
  assert.equal(demandText({ mean: 5.397, p10: 4, p90: 7 }), "≈ 5.4 (4–7 · 80% two-sided)"); // an answer from before
  assert.equal(splitText(d), "4.5 failures + 0.91 planned");
  assert.equal(splitText({ mean: 3, planned: 3, failures: 0 }), "3 planned");
  assert.equal(splitText({ mean: 1.7, planned: 0, failures: 1.7 }), "all failures");
  assert.equal(dayText("2027-10-25"), "25 Oct 2027");
  assert.deepEqual(orderLines({ order_now: 2, arrives: "2027-03-15", order_by: [{ qty: 1, by: "2027-10-25" }] }),
    ["2 now (lands 15 Mar 2027)", "1 by 25 Oct 2027"]);
  assert.deepEqual(orderLines({ order_now: 0, order_by: [] }), []);
  // One line per order day: three jobs on 22 Aug 2027 are "3 by", not three "1 by" lines.
  assert.deepEqual(orderLines({ order_now: 0, order_by: [{ qty: 1, by: "2027-08-22" }, { qty: 1, by: "2027-08-22" },
    { qty: 1, by: "2027-08-22" }, { qty: 2, by: "2027-11-01" }] }), ["3 by 22 Aug 2027", "2 by 1 Nov 2027"]);
  assert.equal(holdBasis({ service_level: 0.95, lead_time_days: 112, lead_time_basis: "part" }), "95% over 112 days");
  assert.equal(holdBasis({ service_level: 0.995, lead_time_days: 30, lead_time_basis: "assumed" }), "99.5% over 30 days (assumed)");
});

test("a package's usable stock says which store it's in, where there's more than one", () => {
  const main = (quantity) => ({ location: { id: "a", name: "Main store" }, quantity });
  assert.equal(usableWhere({ usable_now: 4, draws_on: [main(4)] }, 1), "");
  assert.equal(usableWhere({ usable_now: 4, draws_on: [main(4)] }, 2), "in Main store, the store this visit uses");
  assert.equal(usableWhere({ usable_now: 21, draws_on: [main(1)] }, 2), "in all stores, 1 in Main store, the one this visit uses");
  assert.equal(usableWhere({ usable_now: 3, draws_on: [main(0)] }, 2), "in all stores, none in Main store, the one this visit uses");
  assert.equal(usableWhere({ usable_now: 0, draws_on: [main(0)] }, 2), "in all stores, none in Main store, the one this visit uses");
  assert.equal(usableWhere({ usable_now: 3, draws_on: [] }, 2), "in all stores; none is set for this visit");
  assert.equal(usableWhere({ usable_now: 9, draws_on: [main(1), { location: { id: "b", name: "Depot" }, quantity: 2 }] }, 3),
    "in all stores: 1 in Main store, 2 in Depot, which this visit uses");
  assert.equal(usableWhere({ usable_now: 3 }), ""); // an answer with no stores in it
});
