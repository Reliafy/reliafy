import { test } from "node:test";
import assert from "node:assert/strict";
import { FEW_ROWS, firstSight, openDown } from "./explorerOpenDown.js";
import { TASK_TYPE } from "./explorerTasks.js";

// {key: [type, ...kids]}
const tree = (spec) => ({ rows: new Map(Object.entries(spec).map(([key, [type, ...kids]]) => [key, { key, type, kids }])) });
const SKID = {
  skid: ["pos", "panel", "pump"], panel: ["pos"],
  pump: ["pos", "fn", "t1", "motor"], motor: ["pos"], t1: [TASK_TYPE, "mf"], mf: ["mf"],
  fn: ["fn", "fail"], fail: ["fail", "m1", "m2"], m1: ["mode", "x"], m2: ["mode"], x: ["task"],
};

test("the way down to the tab's rows opens, and nothing beside or inside them", () => {
  assert.deepEqual([...openDown(tree(SKID), "skid", "modes")].sort(), ["fail", "fn", "pump", "skid"]);
  assert.deepEqual([...openDown(tree(SKID), "skid", "tasks")].sort(), ["pump", "skid"]);
});

test("nothing to show, or more than a screenful, and the tree stays as it was", () => {
  assert.equal(openDown(tree(SKID), "panel", "tasks"), null);
  assert.equal(openDown(tree(SKID), "gone", "tasks"), null);
  assert.equal(openDown(tree(SKID), "skid", "modes", 7), null); // 9 rows: the skid, 2 in it, 3 in the pump, 1 and 2 below
  const many = { plant: ["pos", ...Array.from({ length: FEW_ROWS }, (_, i) => `t${i}`)] };
  for (let i = 0; i < FEW_ROWS; i += 1) many[`t${i}`] = [TASK_TYPE];
  assert.equal(openDown(tree(many), "plant", "tasks"), null);
});

test("once for each row and tab, so what's closed after that stays closed", () => {
  const kept = {};
  const storage = { getItem: (k) => kept[k] ?? null, setItem: (k, v) => { kept[k] = v; } };
  assert.equal(firstSight("rcm", "skid", storage), true);
  assert.equal(firstSight("rcm", "skid", storage), false);
  assert.equal(firstSight("maintenance", "skid", storage), true);
  assert.equal(firstSight("rcm", "pump", storage), true);
  // Blocked storage: it opens, and nothing breaks.
  const none = { getItem() { throw new Error("blocked"); }, setItem() { throw new Error("blocked"); } };
  assert.equal(firstSight("rcm", "skid", none), true);
});
