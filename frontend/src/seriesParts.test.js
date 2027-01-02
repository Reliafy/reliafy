import { test } from "node:test";
import assert from "node:assert/strict";
import { partNeed, seriesPartRows } from "./seriesParts.js";

const RESULT = {
  time: [0, 1000, 2000],
  nodes: ["a", "b", "c", "d1", "d2", "d3"].map((id) => ({ id, label: id.toUpperCase() })),
  parts: [
    { blocks: ["a"], name: "", sf: [1, 0.904837, 0.818731] },
    { blocks: ["b", "c"], name: "", need: 1, of: 2, sf: [1, 0.845182, 0.6], unit_sf: [1, 0.606531, 0.367879] },
    { blocks: ["d1", "d2", "d3"], name: "Sensors", need: 2, of: 3, sf: [1, 0.913337, 0.7] },
  ],
};

test("each part at the time asked: its blocks or its vote's name, how many must work, its reliability", () => {
  assert.deepEqual(seriesPartRows(RESULT, 1000).map(({ name, need, r }) => [name, need, r]), [
    ["A", "1 of 1", 0.904837], ["B, C", "1 of 2", 0.845182], ["Sensors", "2 of 3", 0.913337]]);
  // What one of two alike would do alone, where the answer has it.
  assert.deepEqual(seriesPartRows(RESULT, 1000).map((r) => r.unit), [null, 0.606531, null]);
});

test("nothing at a time the answer wasn't worked out at, or for a diagram with no parts", () => {
  assert.equal(seriesPartRows(RESULT, 1500), null);
  assert.equal(seriesPartRows(RESULT, null), null);
  assert.equal(seriesPartRows({ ...RESULT, parts: undefined }, 1000), null);
});

test("one-shot blocks alone have one chance, whatever the time", () => {
  assert.equal(seriesPartRows(RESULT, null, { anyTime: true })[0].r, 1);
});

test("a long part names three blocks and counts the rest; a bridge has no number needed", () => {
  const blocks = ["a", "b", "c", "d1", "d2", "d3"];
  const [row] = seriesPartRows({ ...RESULT, parts: [{ blocks, name: "", sf: [1, 0.5, 0.2] }] }, 1000);
  assert.equal(row.name, "A, B, C and 3 more");
  assert.equal(partNeed({ blocks }), "One path through");
});
