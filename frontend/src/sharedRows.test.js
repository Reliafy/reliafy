import { test } from "node:test";
import assert from "node:assert/strict";
import { sharedRowsHeading } from "./sharedRows.js";

test("a shared dataset with every row says how many, else how many of how many", () => {
  assert.equal(sharedRowsHeading(20, 20), "20 rows");
  assert.equal(sharedRowsHeading(1, 1), "1 row");
  assert.equal(sharedRowsHeading(8, null), "8 rows");
  assert.equal(sharedRowsHeading(1000, 2500), "First 1,000 of 2,500 rows shown");
  assert.equal(sharedRowsHeading(30, 30, "readings"), "30 readings");
});
