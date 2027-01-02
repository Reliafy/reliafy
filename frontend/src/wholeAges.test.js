import { test } from "node:test";
import assert from "node:assert/strict";
import { ageMeanings, readAsRanges, sayAges, wholeAges } from "./wholeAges.js";

const FILE = "shipment,months,state,units\nJan,1,F,4\nJan,2,F,7\nJan,3,F,9\nJan,6,S,450\nFeb,1,F,3\nFeb,5,S,470";
const READING = { x: "months", c: "state", c_map: { F: 0, S: 1 }, n: "units", unit: "Months" };

test("failures heaped on a few whole months are seen, counts included", () => {
  const found = wholeAges(FILE, READING);
  assert.deepEqual(found, { step: "month", failures: 23, ages: 3, first: 1, last: 3, zero: false });
  assert.equal(sayAges(found), "23 failures at 3 whole ages, 1 to 3 months");
  assert.deepEqual(ageMeanings(found).map((m) => m.label),
    ["Exactly 3 months", "During month 3: between 2 and 3 months", "3 full months: between 3 and 4 months"]);
  assert.deepEqual(ageMeanings({ ...found, zero: true, first: 0 }).map((m) => m.value), ["exact", "full"]);
});

test("ages read off a meter, a few failures, or ranges already: nothing to ask", () => {
  assert.equal(wholeAges(FILE, { ...READING, unit: "Hours" }), null);
  assert.equal(wholeAges(FILE.replace("Jan,2,F", "Jan,2.4,F"), READING), null);
  assert.equal(wholeAges("months,state\n1,F\n2,F\n3,F\n6,S", { ...READING, n: "" }), null);
  for (const extra of [{ xl: "a", xr: "b" }, { tl: "a" }, { m: "a" }, { e: "a" }, { one_stream: true }, { c_map: { F: 0 } }]) {
    assert.equal(wholeAges(FILE, { ...READING, ...extra }), null, JSON.stringify(extra));
  }
});

test("each failure becomes a range; a unit still running keeps its age, with no end", () => {
  const out = readAsRanges(FILE, READING, "during");
  assert.deepEqual([out.xl, out.xr, out.n], ["months from", "months to", 23]);
  assert.deepEqual(out.text.trim().split("\n").slice(0, 5), ["shipment,months,state,units,months from,months to",
    "Jan,1,F,4,0,1", "Jan,2,F,7,1,2", "Jan,3,F,9,2,3", "Jan,6,S,450,6,"]);
  assert.equal(readAsRanges(FILE, READING, "full").text.trim().split("\n")[1], "Jan,1,F,4,1,2");
});
