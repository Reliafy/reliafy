import assert from "node:assert/strict";
import { test } from "node:test";
import { pairsIn } from "./pastedPairs.js";

test("two columns from a spreadsheet become rows; one value is left to its own box", () => {
  const rows = [{ t: "4", y: "11.66" }, { t: "8", y: "10.62" }];
  assert.deepEqual(pairsIn("4\t11.66\r\n8\t10.62\r\n"), rows);
  assert.deepEqual(pairsIn("years,thickness_mm\n4,11.66\n8,10.62"), rows);
  assert.deepEqual(pairsIn("4 11.66\n\n8 10.62"), rows);
  for (const not of ["11.66", "", null, "4\t11.66\t1", "4\tabc", "4\n8"]) assert.equal(pairsIn(not), null);
});
