// Run with: node --test src/
import { test } from "node:test";
import assert from "node:assert/strict";
import { NO_BLOCKS, NOT_CONNECTED, diagramGap, modelsToAdd, hasBlocks } from "./rbdReadiness.js";

const io = [
  { id: "input", type: "input" },
  { id: "output", type: "output" },
];
const block = (id, type = "component") => ({ id, type, data: { label: id } });
const edge = (source, target) => ({ id: `${source}-${target}`, source, target });

test("Input and Output alone have no blocks", () => {
  assert.equal(diagramGap({ nodes: io, edges: [] }), NO_BLOCKS);
  assert.equal(diagramGap({ nodes: io, edges: [edge("input", "output")] }), NO_BLOCKS);
  assert.equal(diagramGap({}), NO_BLOCKS);
  assert.equal(diagramGap(null), NO_BLOCKS);
});

test("blocks off the path from Input to Output aren't connected", () => {
  assert.equal(diagramGap({ nodes: [...io, block("a")], edges: [] }), NOT_CONNECTED);
  assert.equal(diagramGap({ nodes: [...io, block("a")], edges: [edge("input", "a")] }), NOT_CONNECTED);
  assert.equal(diagramGap({ nodes: [...io, block("a")], edges: [edge("a", "output")] }), NOT_CONNECTED);
  // Wired backwards.
  assert.equal(
    diagramGap({ nodes: [...io, block("a")], edges: [edge("output", "a"), edge("a", "input")] }),
    NOT_CONNECTED
  );
});

test("one block on a path is enough", () => {
  const nodes = [...io, block("a"), block("b")];
  assert.equal(diagramGap({ nodes, edges: [edge("input", "a"), edge("a", "output")] }), null);
  // b dangles: that's validation's to explain, not an empty diagram.
  assert.equal(
    diagramGap({ nodes, edges: [edge("input", "a"), edge("a", "output"), edge("input", "b")] }),
    null
  );
  const vote = block("v", "knode");
  assert.equal(
    diagramGap({
      nodes: [...nodes, vote],
      edges: [edge("input", "a"), edge("input", "b"), edge("a", "v"), edge("b", "v"), edge("v", "output")],
    }),
    null
  );
});

test("without one Input and one Output, validation explains it", () => {
  assert.equal(diagramGap({ nodes: [block("a")], edges: [] }), null);
});

test("a diagram only waiting for life models counts them as a next step; any other error keeps it an error", () => {
  const needs = [{ id: "a", label: "Pump A" }, { id: "b", label: "Pump B" }];
  const base = { valid: false, needs_model: needs, errors: ["Pump A and Pump B have no life model."] };
  assert.equal(modelsToAdd(base), 2);
  assert.equal(modelsToAdd({ ...base, errors: [...base.errors, "Pump C isn't connected."] }), 0);
  assert.equal(modelsToAdd({ ...base, needs_rate: [{ id: "c" }] }), 0);
  assert.equal(modelsToAdd({ ...base, valid: true }), 0);
  assert.equal(modelsToAdd({ valid: false, errors: ["Pump C isn't connected."] }), 0);
  assert.equal(modelsToAdd(null), 0);
});

test("a block on the canvas, wired or not, is something to save and share; Input and Output alone aren't", () => {
  assert.equal(hasBlocks({ nodes: [{ id: "input", type: "input" }, { id: "output", type: "output" }] }), false);
  assert.equal(hasBlocks({ nodes: [{ id: "input", type: "input" }, block("a"), { id: "output", type: "output" }] }), true);
  assert.equal(hasBlocks(null), false);
});
