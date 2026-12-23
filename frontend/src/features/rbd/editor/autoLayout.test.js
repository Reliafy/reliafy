// A diagram still where Auto-arrange put it can be placed again when it's made a network; one somebody
// has moved can't.
import test from "node:test";
import assert from "node:assert/strict";
import { autoLayoutNodes, isAutoLaid } from "./autoLayout.js";

const nodes = [{ id: "input", type: "input" }, { id: "a", type: "component" }, { id: "b", type: "component" }, { id: "output", type: "output" }]
  .map((n) => ({ ...n, position: { x: 0, y: 0 } }));
const edges = [["input", "a"], ["input", "b"], ["a", "output"], ["b", "output"]].map(([source, target]) => ({ source, target }));

test("the layout's own positions are recognised, wherever the drawing starts", () => {
  const laid = autoLayoutNodes(nodes, edges);
  assert.equal(isAutoLaid(laid, edges), true);
  assert.equal(isAutoLaid(laid.map((n) => ({ ...n, position: { x: n.position.x + 40, y: n.position.y - 15 } })), edges), true);
});

test("a block somebody moved, or one with no place yet, isn't", () => {
  const laid = autoLayoutNodes(nodes, edges);
  assert.equal(isAutoLaid(laid.map((n) => (n.id === "a" ? { ...n, position: { x: n.position.x, y: n.position.y - 60 } } : n)), edges), false);
  assert.equal(isAutoLaid([...laid, { id: "c", type: "component" }], edges), false);
});
