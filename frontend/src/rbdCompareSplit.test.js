import { test } from "node:test";
import assert from "node:assert/strict";
import { downtimeSplitRows } from "./rbdCompareSplit.js";

const Y = 8766;
const cmp = {
  designs: {
    a: { downtime: { unplanned: 48 / Y, planned: 102 / Y, total: 150 / Y, units_per_year: Y } },
    b: { downtime: { unplanned: 45.8 / Y, planned: 487 / Y, total: 532.8 / Y, units_per_year: Y } },
  },
};

test("each design's planned and unplanned downtime with hours a year (MNE-AVL-01)", () => {
  const r = downtimeSplitRows(cmp, "hours");
  assert.equal(r.b.planned, "5.56% · 487 hours a year");
  assert.equal(r.a.unplanned, "0.548% · 48 hours a year");
  assert.equal(r.diff.planned, "+4.392 points · +385 hours a year");
  assert.equal(r.diff.unplanned, "−0.025 points · −2.2 hours a year");
});

test("no table unless both designs have an exact long-run split", () => {
  assert.equal(downtimeSplitRows({ designs: { a: cmp.designs.a, b: {} } }, "hours"), null);
});
