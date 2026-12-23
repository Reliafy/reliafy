import { test } from "node:test";
import assert from "node:assert/strict";
import { positionChoices } from "./positionChoices.js";

test("position choices: the tree's rows flattened, A to Z at each level, with depth and the names above", () => {
  const rows = [
    { id: "s", name: "seal", parent_id: "p" },
    { id: "p", name: "Pump", parent_id: null, tag: "P-101" },
    { id: "m", name: "Motor", parent_id: "p" },
    { id: "f", name: "Fan", parent_id: null },
  ];
  assert.deepEqual(positionChoices(rows), [
    { id: "f", name: "Fan", depth: 0, tag: "", path: [] },
    { id: "p", name: "Pump", depth: 0, tag: "P-101", path: [] },
    { id: "m", name: "Motor", depth: 1, tag: "", path: ["Pump"] },
    { id: "s", name: "seal", depth: 1, tag: "", path: ["Pump"] },
  ]);
});

test("position choices: a row whose parent isn't among them (inside an item) is still offered; no rows is none", () => {
  assert.deepEqual(positionChoices([{ id: "t", name: "Turbo", parent_id: "gone" }]).map((p) => [p.id, p.depth]), [["t", 0]]);
  assert.deepEqual(positionChoices(null), []);
});
