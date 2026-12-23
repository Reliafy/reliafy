import { test } from "node:test";
import assert from "node:assert/strict";
import { furthestFirst, heldWords, needsDiagram, toGain } from "./rbdTargets.js";

const b = (id, current, required) => ({ id, current, required });

test("the block furthest from what it needs comes first, one with no life yet last", () => {
  const rows = furthestFirst([b("motor", 0.98, 0.985), b("new part", null, 0.97), b("seal", 0.9231, 0.9629), b("pump", 0.97, 0.96)]);
  assert.deepEqual(rows.map((r) => r.id), ["seal", "motor", "pump", "new part"]);
  // Nothing to compare: as drawn.
  assert.deepEqual(furthestFirst([b("a", null, 0.9), b("c", null, 0.99)]).map((r) => r.id), ["a", "c"]);
});

test("what's to gain is in points, at the figures shown beside it", () => {
  assert.equal(toGain(b("seal", 0.9231, 0.9629)), "+4.0");
  assert.equal(toGain(b("pump", 0.97, 0.96)), "−1.0");
  assert.equal(toGain(b("sil", 0.9999, 0.99995)), "+0.0050");
  assert.equal(toGain(b("new part", null, 0.97)), "—");
});

test("a target out of reach names the blocks held where they are", () => {
  assert.equal(heldWords([{ label: "Controller", at: 0.98, why: "fixed" }, { label: "Valve", at: 0.5, why: "weight" }]),
    "Controller is fixed at 98.0%; Valve has a weight of 0, so it stays at 50.0%.");
  assert.equal(heldWords([{ label: "Controller", at: 0.98, why: "fixed" }], 0.98),
    "Controller is fixed at 98.0%, and the system can't be better than that.");
  assert.equal(heldWords([]), "");
  assert.equal(heldWords(undefined), "");
});

test("the answer's picture has every block as a card with what it needs", () => {
  const graph = { edges: [{ id: "e", source: "input", target: "a" }], nodes: [{ id: "input", type: "input" }, { id: "k", type: "knode", data: { n: 2 } },
    { id: "a", type: "standby", position: { x: 1, y: 2 }, data: { label: "Pumps", spares: 1 } },
    { id: "b", type: "component", data: { label: "Valve", model: {} } }, { id: "b2", type: "component", data: { repeat_of: "b" } }] };
  const drawn = needsDiagram(graph, [{ ...b("a", 0.95, 0.95), fixed: true }, b("b", null, 0.9995)]);
  assert.deepEqual(drawn.edges, graph.edges);
  assert.deepEqual(drawn.nodes.map((n) => [n.type, n.data?.label, n.data?.note]), [["input", undefined, undefined], ["knode", undefined, undefined],
    ["component", "Pumps", "fixed at 95.0%"], ["component", "Valve", "needs 99.950%"], ["component", undefined, undefined]]);
  assert.deepEqual(drawn.nodes[2].position, { x: 1, y: 2 });
  assert.equal(drawn.nodes[4].data.repeat_of, "b");
});
