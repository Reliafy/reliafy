import test from "node:test";
import assert from "node:assert/strict";
import { fromFirstFailure, looksLikeCounts, looksLikeGaps, madeGaps, summedGapsCsv, withSummedGaps } from "./recurrentMapping.js";

// SWR-J04: 30 gaps between failures were read as failure times ("0 faults left").
test("a gaps column that falls within a system is spotted", () => {
  const cols = ["failure", "hours_since_previous"];
  const rows = [[1, 0.4], [2, 4.0], [3, 3.5], [4, 6.1]];
  assert.equal(looksLikeGaps("hours_since_previous", "", cols, rows), true);
  // increasing: failure times, even with a gap-like name
  assert.equal(looksLikeGaps("hours_since_previous", "", cols, [[1, 0.4], [2, 4.4], [3, 7.9]]), false);
  // falling but not named like gaps: not asked
  assert.equal(looksLikeGaps("hours", "", ["failure", "hours"], [[1, 5], [2, 3]]), false);
  // not named like gaps, but the whole table is known not to run on (the dataset's same_items): asked
  assert.equal(looksLikeGaps("hours", "", ["failure", "hours"], [[1, 5], [2, 3]], true), true);
  assert.equal(looksLikeGaps("Days since the failure before", "", ["failure", "Days since the failure before"], [[1, 5], [2, 3]]), true);
  // per system: rising within each system, falling only across systems
  const fleet = [["A", 10], ["A", 20], ["B", 5], ["B", 9]];
  assert.equal(looksLikeGaps("tbf", "unit", ["unit", "tbf"], fleet), false);
  assert.equal(looksLikeGaps("tbf", "unit", ["unit", "tbf"], [...fleet, ["B", 2]]), true);
});

test("a column the app made from dates is known to hold gaps; one only named like them is asked about", () => {
  assert.equal(madeGaps("Days since the failure before"), true);
  assert.equal(madeGaps("Hours since the failure before (2)"), true);
  assert.equal(madeGaps("Days since the failure before summed"), false);
  assert.equal(madeGaps("tbf"), false);
  // Added up, they count from the first failure, whose own row was left out.
  assert.equal(fromFirstFailure("Days since the failure before summed"), true);
  assert.equal(fromFirstFailure("Days since the failure before (2) summed 2"), true);
  assert.equal(fromFirstFailure("tbf summed"), false);
});

test("the gaps are summed within each system, in row order, into a new column", () => {
  const out = withSummedGaps(["unit", "gap"], [["A", 0.1], ["A", 0.2], ["B", 5], ["A", ""], ["B", 2]], "gap", "unit");
  assert.equal(out.column, "gap summed");
  assert.deepEqual(out.rows.map((r) => r[2]), [0.1, 0.3, 5, "", 7]);
  assert.deepEqual(out.columns, ["unit", "gap", "gap summed"]);
  // a taken name gets a number
  assert.equal(withSummedGaps(["gap", "gap summed"], [[1, 0]], "gap", "").column, "gap summed 2");
  const csv = summedGapsCsv(["name", "gap"], [["a, b", 1], ["a, b", 2]], "gap", "");
  assert.equal(csv.text, 'name,gap,gap summed\n"a, b",1,1\n"a, b",2,3');
});

// SWR-J07: weekly crash counts (0s too) were fitted as "Each failure's time" by default.
test("counts at inspections are recognised from 0 counts or a count's name", () => {
  const m = { i: "meter", x: "week", n: "crashes_since_last_upload" };
  assert.equal(looksLikeCounts(m, {}), true);
  assert.equal(looksLikeCounts({ ...m, n: "n" }, { n: { lowRows: { zero: 12 } } }), true);
  assert.equal(looksLikeCounts({ ...m, n: "n" }, { n: { lowRows: { zero: 0 }, nonpositive: 0 } }), false);
  // a status or end of record: each failure's time, not counts
  assert.equal(looksLikeCounts({ i: "igniter", x: "trials", n: "failures" }, {}), true);
  assert.equal(looksLikeCounts({ ...m, c: "status" }, {}), false);
  assert.equal(looksLikeCounts({ ...m, tr: "end" }, {}), false);
  assert.equal(looksLikeCounts({ i: "meter", x: "week" }, {}), false);
});
