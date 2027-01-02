// "Split into n blocks" on a Series / Parallel (n identical) block: n component blocks with the
// block's model, wired so the diagram means the same, ready for a common-cause group.
import { test } from "node:test";
import assert from "node:assert/strict";
import { fillUnits, splitIdentical } from "./rbdBuilderOps.js";

const MODEL = { source: "saved", modelId: "m1", distribution_id: "weibull" };
const io = () => [
  { id: "input", type: "input", data: {}, position: { x: 0, y: 0 } },
  { id: "output", type: "output", data: {}, position: { x: 560, y: 0 } },
];
const block = (type, n) => ({ id: "p", type, data: { kind: type, label: "Pumps", n, model: MODEL }, position: { x: 280, y: 0 } });
const wired = (type, n) => ({
  nodes: [...io(), block(type, n)],
  edges: [{ id: "e1", source: "input", target: "p", type: "smoothstep" }, { id: "e2", source: "p", target: "output", type: "smoothstep" }],
});
const IDS = ["c1", "c2", "c3", "k1"];

test("a parallel ×3 block becomes three components side by side, joined at a junction", () => {
  const out = splitIdentical(wired("parallel", 3), "p", IDS);
  const units = out.nodes.filter((n) => n.type === "component");
  assert.deepEqual(units.map((u) => u.data.label), ["Pumps 1", "Pumps 2", "Pumps 3"]);
  for (const u of units) {
    assert.deepEqual(u.data.model, MODEL);
    assert.equal(u.data.n, undefined);
    assert.equal(u.data.kind, undefined);
    assert.equal(u.selected, true); // selected: ready for "Common-cause group"
  }
  assert.ok(!out.nodes.some((n) => n.id === "p"));
  const pairs = out.edges.map((e) => `${e.source}>${e.target}`).sort();
  assert.deepEqual(pairs, ["c1>k1", "c2>k1", "c3>k1", "input>c1", "input>c2", "input>c3", "k1>output"]);
  assert.equal(out.nodes.find((n) => n.id === "k1").data.n, 1); // any one is enough
  assert.ok(out.edges.every((e) => e.type === "smoothstep"));
  // Output moved right to make room for the junction.
  assert.equal(out.nodes.find((n) => n.id === "output").position.x, 840);
});

test("a series ×3 block becomes three components in a row", () => {
  const out = splitIdentical(wired("series", 3), "p", IDS);
  const pairs = out.edges.map((e) => `${e.source}>${e.target}`).sort();
  assert.deepEqual(pairs, ["c1>c2", "c2>c3", "c3>output", "input>c1"]);
  assert.ok(!out.nodes.some((n) => n.type === "knode"));
  assert.equal(out.nodes.find((n) => n.id === "output").position.x, 560 + 2 * 280);
});

test("names never clash with a block already there", () => {
  const g = wired("parallel", 2);
  g.nodes.push({ id: "x", type: "component", data: { label: "Pumps 1" }, position: { x: 0, y: 400 } });
  const out = splitIdentical(g, "p", IDS);
  assert.deepEqual(out.nodes.filter((n) => n.id === "c1" || n.id === "c2").map((n) => n.data.label), ["Pumps 1 (2)", "Pumps 2"]);
});

test("nothing to split: another kind, n of 1, or a block repeated elsewhere", () => {
  assert.equal(splitIdentical(wired("parallel", 1), "p", IDS), null);
  assert.equal(splitIdentical({ nodes: [...io(), { id: "p", type: "component", data: {} }], edges: [] }, "p", IDS), null);
  const g = wired("parallel", 2);
  g.nodes.push({ id: "r", type: "parallel", data: { repeat_of: "p" }, position: { x: 0, y: 300 } });
  assert.equal(splitIdentical(g, "p", IDS), null);
});

test("2 of 3 in one step: three blocks joined at a vote, with one name and one model for all", () => {
  const out = splitIdentical(wired("parallel", 3), "p", IDS, {}, 2);
  assert.deepEqual(out.nodes.find((n) => n.id === "k1").data, { n: 2, k: 3 });
  // Placed on its own, not wired yet: the vote is still there to connect.
  const alone = splitIdentical({ nodes: [...io(), block("parallel", 3)], edges: [] }, "p", IDS, { type: "smoothstep" }, 2);
  assert.deepEqual(alone.edges.map((e) => `${e.source}>${e.target}`), ["c1>k1", "c2>k1", "c3>k1"]);
  const other = { id: "x", type: "component", data: { label: "Sensor 2" }, position: { x: 0, y: 0 } };
  const nodes = fillUnits([...out.nodes, other], out.units, "Sensor", (data) => ({ ...data, model: { kind: "per_demand", reliability: 0.95 } }));
  assert.deepEqual(nodes.filter((n) => out.units.includes(n.id)).map((n) => [n.data.label, n.data.model.reliability]),
    [["Sensor 1", 0.95], ["Sensor 2 (2)", 0.95], ["Sensor 3", 0.95]]);
  assert.deepEqual(nodes.at(-1), other);
});
