import test from "node:test";
import assert from "node:assert/strict";
import { droppedText, medianText, readingWindows, windowsAside } from "./compareInspections.js";
import { comparisonRows, readAsText } from "./compareWindow.js";

test("a dataset of inspections is compared by its two ages, never by one of them alone", () => {
  assert.deepEqual(readingWindows({ xl: "last clear", xr: "found" }), { from: "last clear", to: "found" });
  assert.equal(readingWindows({ x: "hours" }), null);
  assert.equal(readingWindows({ i: "pump", xl: "start", xr: "stop" }), null, "an item's own start and stop rows");
  const mixed = { x: "age", xl: "last clear", xr: "found" };
  assert.equal(readingWindows(mixed), null);
  assert.equal(windowsAside(mixed, "age"), true, "exact ages beside windows: the server reads both");
  assert.equal(windowsAside(mixed, "km"), false);
  assert.equal(windowsAside(null, "age"), false);
});

test("half the group lies between two inspections, or isn't reached", () => {
  assert.equal(medianText({ median: 720000, median_from: 600000 }), "600,000–720,000");
  assert.equal(medianText({ median: 1560 }), "1,560");
  assert.equal(medianText({ median: null, median_from: null }), "not reached");
});

test("rows left out are said beside the answer", () => {
  assert.equal(droppedText({ rows_dropped: 0 }), null);
  assert.match(droppedText({ rows_dropped: 9 }), /^9 rows left out: no time, or no group\. A unit still running needs/);
  assert.match(droppedText({ rows_dropped: 1, windows: {} }), /^1 row left out: no group/);
});

test("how the rows were read names both columns, and the file gives the median's two ends", () => {
  const read = { failed: 151, running: 9, last_working_column: "km_last_clear", found_failed_column: "km_found_cracked" };
  assert.equal(readAsText(read), "Read as 151 found failed between “km_last_clear” and “km_found_cracked”, 9 still running.");
  assert.match(readAsText({ ...read, exact_column: "age" }), /9 still running; an age in “age” is exact\.$/);
  const rows = comparisonRows({
    unit: "km", group_column: "route", reference: "coastal", tau: 1200000, ci_level: 0.9, windows: {}, tests: [],
    groups: [{ group: "coastal", units: 80, failures: 80, failed_by_tau: 0.99, median: 720000, median_from: 600000, weibull: {} }],
  });
  const at = rows[0].indexOf("Median, from (km)");
  assert.deepEqual([rows[0][at + 1], rows[1][at], rows[1][at + 1]], ["Median, to (km)", 600000, 720000]);
  assert.equal(rows[0].length, rows[1].length);
});
