import { test } from "node:test";
import assert from "node:assert/strict";
import { partUnit } from "./partUnits.js";

test("a unit that's an English word takes its plural; anything else stays as typed", () => {
  assert.deepEqual([24, 0, 1.5, 1].map((n) => partUnit(n, "bottle")), ["bottles", "bottles", "bottles", "bottle"]);
  assert.deepEqual(["box", "Box", " Tube ", "litre"].map((u) => partUnit(2, u)), ["boxes", "Boxes", "Tubes", "litres"]);
  for (const u of ["L", "kg", "m", "pcs", "ea", "bottles", "Flasche", "200 mL can", ""]) assert.equal(partUnit(2, u), u);
  assert.equal(partUnit(2, null), "");
});
