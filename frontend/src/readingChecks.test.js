import test from "node:test";
import assert from "node:assert/strict";
import { csvWithoutRepeats, inchesToMm, partRoles, pastedAsCsv, lifeRepeatsChecked, suspectReadings, withoutRows } from "./readingChecks.js";

// CMA-J06: FP-3's 2024 reading in inches (0.328 among mm) and FP-4's 2026 row twice went in silently.
const PLATES = [
  "plate,years,thickness_mm",
  "FP-3,0,9.6", "FP-3,2,9.0", "FP-3,4,8.7", "FP-3,6,0.328", "FP-3,8,7.9",
  "FP-4,0,9.5", "FP-4,2,9.2", "FP-4,4,8.9", "FP-4,8,8.4", "FP-4,8,8.4",
].join("\n");

test("an exact repeated row and a reading about 25 times off its plate's are flagged", () => {
  const s = suspectReadings(PLATES, { i: "plate", m: "thickness_mm" });
  assert.deepEqual(s.duplicates, [10]);
  assert.equal(s.scale.length, 1);
  const [odd] = s.scale;
  assert.equal(odd.row, 4);
  assert.equal(odd.item, "FP-3");
  assert.equal(odd.inches, true);
  assert.ok(odd.factor > 20 && odd.factor < 30);
});

test("ordinary thinning isn't flagged, and nothing is flagged without a readings column", () => {
  const clean = "plate,years,mm\nA,0,10\nA,5,8\nA,10,6\nA,15,4";
  assert.deepEqual(suspectReadings(clean, { i: "plate", m: "mm" }), { duplicates: [], repeated: [], scale: [] });
  assert.deepEqual(suspectReadings(PLATES, {}).scale, []);
});

test("the rows are left out, or the inch value converted, only when asked", () => {
  const out = withoutRows(PLATES, [10]);
  assert.equal(out.left, 1);
  assert.equal(out.text.split("\n").length, 10);
  const mm = inchesToMm(PLATES, [4], "thickness_mm");
  assert.equal(mm.changed, 1);
  assert.match(mm.text, /FP-3,6,8\.3312/);
});

test("a measurements part with no reading is checked on its unit and last value column", () => {
  assert.deepEqual(partRoles("pump,age_days,vibration_mm_s\nP-01,0,2.1\nP-01,10,2.4"), { i: "pump", m: "vibration_mm_s" });
  assert.deepEqual(partRoles("a,b\n1,2"), { i: "", m: "" });
});

test("life data with an item column: exact repeated rows are flagged on upload (NEW-J14)", () => {
  const log = "Seal,Life,Unit,Status\nS07,1200,hrs,failed\nS08,3400,hrs,still fitted\nS08,3400,hrs,still fitted\nS09,40,days,failed\n";
  const reading = { x: "Life", c: "Status", i: "Seal" };
  assert.equal(lifeRepeatsChecked(reading), true);
  const got = suspectReadings(log, { i: reading.i, m: "" });
  assert.deepEqual(got.duplicates, [3]);
  assert.deepEqual(got.repeated, ["S08"]);
  assert.deepEqual(got.scale, []);
  assert.equal(withoutRows(log, got.duplicates).left, 1);
  // No item column: two identical rows are two units, not flagged; readings keep their own check.
  assert.equal(lifeRepeatsChecked({ x: "Life", c: "Status" }), false);
  assert.equal(lifeRepeatsChecked({ x: "age", i: "unit", m: "wear" }), false);
});

test("a saved table's copy without its repeated rows (NEW-J14)", () => {
  const out = csvWithoutRepeats(["Seal", "Life"], [["S1", 10], ["S2", 20], ["S1", 10], ["S3", null]]);
  assert.equal(out.left, 1);
  assert.equal(out.text, "Seal,Life\nS1,10\nS2,20\nS3,");
});

test("a spreadsheet's copy as the CSV the upload form reads", () => {
  assert.equal(pastedAsCsv("Tag\tFitted\tNote\nP-1\t14/03/2024\tseal, inner\n\n"), 'Tag,Fitted,Note\nP-1,14/03/2024,"seal, inner"');
  assert.equal(pastedAsCsv("2024-01-05\n2024-02-01\n"), "2024-01-05\n2024-02-01");
});
