import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync, readdirSync, statSync } from "node:fs";
import { join } from "node:path";
import { fileURLToPath } from "node:url";
import { allRows, openToLevel, rowKey, treeKeyAction, visibleRows } from "./nestedList.js";

// pump ─ seal
//      └ bearing ─ race
// motor
const tree = [
  { id: "pump", name: "Pump", children: [{ id: "seal", name: "Seal" }, { id: "brg", name: "Bearing", children: [{ id: "race", name: "Race" }] }] },
  { id: "motor", name: "Motor", children: [] },
];
const keys = (rows) => rows.map((r) => r.key);

test("a row's key is its path, so one node can sit in two places", () => {
  assert.equal(rowKey("", "pump"), "pump");
  assert.equal(rowKey("pump/brg", "race"), "pump/brg/race");
  assert.deepEqual(keys(allRows(tree)), ["pump", "pump/seal", "pump/brg", "pump/brg/race", "motor"]);
  assert.deepEqual(allRows(tree).map((r) => r.depth), [1, 2, 2, 3, 1]);
});

test("open to a level: 1 shows the top only, 2 opens the top, all opens every parent", () => {
  assert.deepEqual([...openToLevel(tree, 0)], []);
  assert.deepEqual([...openToLevel(tree, 1)], []);
  assert.deepEqual([...openToLevel(tree, 2)], ["pump"]);
  assert.deepEqual([...openToLevel(tree, "all")], ["pump", "pump/brg"]);
});

test("only open rows show their children", () => {
  assert.deepEqual(keys(visibleRows(tree, new Set())), ["pump", "motor"]);
  assert.deepEqual(keys(visibleRows(tree, new Set(["pump"]))), ["pump", "pump/seal", "pump/brg", "motor"]);
  // A closed parent hides an open child's rows.
  assert.deepEqual(keys(visibleRows(tree, new Set(["pump/brg"]))), ["pump", "motor"]);
  const [pump, motor] = visibleRows(tree, new Set());
  assert.equal(pump.hasKids, true);
  assert.equal(motor.hasKids, false); // an empty children list is a leaf
});

test("the keyboard follows the tree view pattern", () => {
  const open = visibleRows(tree, new Set(["pump"]));
  const text = (n) => n.name;
  assert.deepEqual(treeKeyAction("ArrowDown", "pump", open, text), { focus: "pump/seal" });
  assert.deepEqual(treeKeyAction("ArrowDown", "motor", open, text), { focus: "motor" });
  assert.deepEqual(treeKeyAction("ArrowUp", "pump/seal", open, text), { focus: "pump" });
  assert.deepEqual(treeKeyAction("Home", "motor", open, text), { focus: "pump" });
  assert.deepEqual(treeKeyAction("End", "pump", open, text), { focus: "motor" });
  // → opens a closed parent, then moves to its first child; on a leaf it stays.
  assert.deepEqual(treeKeyAction("ArrowRight", "pump/brg", open, text), { toggle: "pump/brg" });
  assert.deepEqual(treeKeyAction("ArrowRight", "pump", open, text), { focus: "pump/seal" });
  assert.deepEqual(treeKeyAction("ArrowRight", "pump/seal", open, text), { focus: "pump/seal" });
  // ← closes an open row, else goes to the parent.
  assert.deepEqual(treeKeyAction("ArrowLeft", "pump", open, text), { toggle: "pump" });
  assert.deepEqual(treeKeyAction("ArrowLeft", "pump/seal", open, text), { focus: "pump" });
  assert.deepEqual(treeKeyAction("ArrowLeft", "motor", open, text), { focus: "motor" });
  assert.deepEqual(treeKeyAction("Enter", "pump/brg", open, text), { activate: "pump/brg" });
  // * opens the closed parents beside the row.
  assert.deepEqual(treeKeyAction("*", "pump/seal", open, text), { expandSiblings: ["pump/brg"] });
  // A letter jumps to the next row starting with it, wrapping round.
  assert.deepEqual(treeKeyAction("m", "pump", open, text), { focus: "motor" });
  assert.deepEqual(treeKeyAction("P", "motor", open, text), { focus: "pump" });
  assert.deepEqual(treeKeyAction("z", "pump", open, text), { focus: "pump" });
  // Not ours: other keys pass through.
  assert.equal(treeKeyAction("Tab", "pump", open, text), null);
  assert.equal(treeKeyAction(" ", "pump", open, text), null);
  assert.equal(treeKeyAction("Escape", "pump", open, text), null);
});

// Guard (design-system consolidation, role 9): the plain trees are NestedList. The hand-copied
// maint-node trees and their ▸/▾ toggle are gone and can't come back.
const src = fileURLToPath(new URL("../..", import.meta.url));
const read = (rel) => readFileSync(join(src, rel), "utf8");
const walk = (dir, out = []) => {
  for (const f of readdirSync(dir)) {
    const p = join(dir, f);
    if (statSync(p).isDirectory()) walk(p, out);
    else if (/\.(jsx?|css)$/.test(f) && !f.endsWith(".test.js")) out.push(p);
  }
  return out;
};

test("no hand-made maint-node tree left anywhere", () => {
  for (const file of walk(src)) {
    const text = readFileSync(file, "utf8");
    assert.doesNotMatch(text, /\bmaint-(tree|toggle|node-item)\b/, file);
    assert.doesNotMatch(text, /\bmaint-node\b(?!-)/, file);
  }
});

test("item classes, conditions and the product structure draw their trees with NestedList", () => {
  for (const f of ["components/MaintenanceItemClasses.jsx", "components/MaintenanceConditions.jsx", "components/MaintenanceStructure.jsx"]) {
    const text = read(f);
    assert.match(text, /import NestedList from "\.\/ui\/NestedList\.jsx"/, f);
    assert.match(text, /<NestedList\b/, f);
    assert.doesNotMatch(text, /function (ClassNode|ConditionNode|StructureNode)\b/, f);
    assert.doesNotMatch(text, /[▸▾]/, f);
  }
});
