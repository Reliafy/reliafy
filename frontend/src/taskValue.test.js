import { test } from "node:test";
import assert from "node:assert/strict";
import { layerTiles, patternText, ratioRows, valueBody, valueTiles } from "./taskValue.js";

const ROW = {
  value: 17897.04, failures_avoided: 24.62, failures_with: 3.49, failures_without: 28.11, task_cost: 4263,
  count: 87, cost_with: 7404, cost_without: 25301, range: { lower: 12000, upper: 21000, level: 0.9 },
};

test("a task's value: four labelled tiles, the range in the row form", () => {
  const tiles = valueTiles(ROW, "$");
  assert.equal(tiles.length, 4);
  assert.equal(tiles[0].label, "Value against not doing it");
  assert.equal(tiles[0].value, "$17,900");
  assert.match(tiles[0].hint, /\$12,000–\$21,000 · 90% two-sided/);
  assert.equal(tiles[1].value, "24.6");
  assert.equal(tiles[2].hint, "87 times");
  assert.deepEqual(valueTiles({ ...ROW, range: null }, "$")[0].hint, "No range: the model has no parameter bounds");
  assert.deepEqual(valueTiles(null), []);
});

test("the value's body keeps Optimise's inputs and a whole number of months", () => {
  assert.deepEqual(valueBody({ failure_mode_id: "m", unplanned_cost: 900, pf_interval: 3 }, "6"),
    { failure_mode_id: "m", unplanned_cost: 900, months: 6 });
  assert.deepEqual(valueBody({}, 500), {});
});

test("layered visits: the pattern in words, tiles and the ratio table", () => {
  assert.equal(patternText(2, "months", 4), "2 months, deep task every 4th visit");
  assert.equal(patternText(30, "days", 1), "30 days, deep task every visit");
  assert.equal(patternText(null, "days", 1), "No visits");
  const d = { unit: "days", visit_cost: 50, now: { interval: 30, ratio: 4, cost_a_year: 2100 },
    best: { interval: 29.9, ratio: 10, cost_a_year: 2131 }, run_to_failure_a_year: 6000,
    by_ratio: [{ ratio: 1, interval: 20, cost_a_year: 3000 }, { ratio: 10, interval: 29.9, cost_a_year: 2131 }] };
  const tiles = layerTiles(d, "$");
  assert.deepEqual(tiles.map((t) => t.value), ["$2,100 a year", "$2,130 a year", "$6,000 a year", "$50"]);
  assert.equal(ratioRows(d, "$")[1].best, true);
});
