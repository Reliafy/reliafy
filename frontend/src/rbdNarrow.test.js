import assert from "node:assert/strict";
import { test } from "node:test";

import { closeColumns } from "./rbdNarrow.js";

const at = (id, x, y = 0, type = "component") => ({ id, type, position: { x, y } });
const xs = (nodes) => Object.fromEntries(nodes.map((n) => [n.id, n.position.x]));

test("the empty columns between blocks are closed to an arrow's width, and a column stays a column", () => {
  const nodes = [at("in", 0, 0, "input"), at("a", 200), at("b", 200, 120), at("c", 500), at("out", 760, 0, "output")];
  assert.deepEqual(xs(closeColumns(nodes, 40)), { in: 0, a: 84, b: 84, c: 295, out: 506 });
  assert.equal(nodes[1].position.x, 200); // the diagram's own layout isn't touched
});

test("blocks already close, and blocks overlapping a wide row, stay where they are", () => {
  const close = [at("in", 0, 0, "input"), at("a", 60), at("b", 250)];
  assert.equal(closeColumns(close, 40), close);
  // b starts under a's right half: nothing empty between them.
  const over = [at("a", 0), at("b", 100, 120), at("c", 400)];
  assert.deepEqual(xs(closeColumns(over, 40)), { a: 0, b: 100, c: 311 });
});
