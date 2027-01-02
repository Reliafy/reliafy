import { test } from "node:test";
import assert from "node:assert/strict";
import { countStart, dayOfTime, timeOfDay } from "./recordDates.js";

const COLUMNS = ["Item", "Failed on", "Days"];
const ROWS = [["K-101", "2024-01-11", 10], ["K-101", "2024-02-26", 56], ["K-101", "2024-07-20", 201]];

test("dates that run beside the days give the day the count started", () => {
  const start = countStart(COLUMNS, ROWS, "Days", "Days");
  assert.equal(dayOfTime(0, start), "2024-01-01");
  assert.equal(timeOfDay("2024-12-31", start), "365");
  assert.equal(dayOfTime("365", start), "2024-12-31");
});

test("no start: gaps between failures, hours, or no dates", () => {
  assert.equal(countStart(COLUMNS, ROWS.map(([i, d], k) => [i, d, [10, 46, 145][k]]), "Days", "Days"), null);
  assert.equal(countStart(COLUMNS, ROWS, "Days", "Hours"), null);
  assert.equal(countStart(["Item", "Days"], ROWS.map((r) => [r[0], r[2]]), "Days", "Days"), null);
  assert.equal(dayOfTime("", 100), "");
  assert.equal(timeOfDay("", 100), "");
});
