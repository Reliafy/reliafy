import { test } from "node:test";
import assert from "node:assert/strict";
import { datable, dateText, dayAt, keepBy, keptBy, timeAt, yearTicks } from "./degradationDates.js";

test("a time is a date, and a date a time", () => {
  assert.equal(dayAt(17.5, "2012-01-01", "Years"), "2029-07-02");
  assert.equal(dateText(17.5, "2012-01-01", "Years"), "Jul 2029");
  assert.equal(dateText(48, "2012-03-05", "Hours"), "7 Mar 2012");
  assert.ok(Math.abs(timeAt("2028-07-01", "2012-01-01", "Years") - 16.5) < 0.01);
  // No day to count from, or a unit that isn't calendar time: nothing said.
  assert.equal(dateText(17.5, "", "Years"), "");
  assert.equal(dateText(17.5, "2012-01-01", "Cycles"), "");
  assert.equal(dayAt(1e9, "2012-01-01", "Years"), null);
  assert.equal(datable("km"), false);
  assert.equal(datable("Years"), true);
});

test("the chart's axis is marked at new years, never more than nine", () => {
  const t = yearTicks(4, 30, "2012-01-01", "Years");
  assert.deepEqual(t.ticktext, ["2020", "2025", "2030", "2035", "2040"]);
  assert.ok(Math.abs(t.tickvals[0] - 8) < 0.01);
  assert.deepEqual(yearTicks(0, 900, "2012-01-01", "Days").ticktext, ["2012", "2013", "2014"]);
  assert.equal(yearTicks(0, 20, "2012-01-01", "Days"), null);
  assert.equal(yearTicks(4, 30, "", "Years"), null);
});

test("the time asked about is kept for its model, for the last fifty", () => {
  const store = new Map();
  globalThis.localStorage = { getItem: (k) => store.get(k) ?? null, setItem: (k, v) => store.set(k, v) };
  keepBy("m1", { day: "2028-06-30" });
  keepBy("m2", { time: "16.5" });
  assert.deepEqual(keptBy("m1"), { day: "2028-06-30" });
  assert.deepEqual(keptBy("m2"), { time: "16.5" });
  assert.deepEqual(keptBy("m3"), {});
  for (let i = 0; i < 60; i += 1) keepBy(`x${i}`, {});
  assert.equal(Object.keys(JSON.parse(store.get("reliafy.degradationBy"))).length, 50);
  delete globalThis.localStorage;
  assert.deepEqual(keptBy("m1"), {});
});
