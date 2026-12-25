// A voting node or junction added with blocks selected gathers them as its branches (#898):
// "three transmitters into a 2 of 3 vote", whether + Add block laid them in series or they're
// already side by side. Run with: node --test src/
import test from "node:test";
import assert from "node:assert/strict";
import { STEP_X, gatherInto, gatherable, inPlaceItems, insertAlongside, unwiredBlocks, wireNewBlock, wrapInStandby, onParallelPaths } from "./rbdBuilderOps.js";

const io = () => [
  { id: "input", type: "input", data: { label: "Input" }, position: { x: 0, y: 0 } },
  { id: "output", type: "output", data: { label: "Output" }, position: { x: 5 * STEP_X, y: 0 } },
];
const block = (id, x, y = 0, extra = {}) => ({ id, type: "component", data: { label: id }, position: { x, y }, ...extra });
const e = (source, target) => ({ id: `${source}-${target}`, source, target, type: "smoothstep" });
const pairs = (edges) => edges.map((x) => `${x.source}>${x.target}`).sort();
const vote = (n = 2) => ({ id: "k9", type: "knode", data: { n }, position: { x: 0, y: 0 } });
const select = (nodes, ids) => nodes.map((n) => ({ ...n, selected: ids.includes(n.id) }));

// input → a → b → c → output: how + Add block lays three blocks.
const threeInSeries = () => ({
  nodes: [...io(), block("a", STEP_X), block("b", 2 * STEP_X), block("c", 3 * STEP_X)],
  edges: [e("input", "a"), e("a", "b"), e("b", "c"), e("c", "output")],
});

test("three blocks in series become three branches into a 2 of 3 vote", () => {
  const g = threeInSeries();
  const out = wireNewBlock({ ...g, nodes: select(g.nodes, ["a", "b", "c"]) }, vote(2), { type: "smoothstep" });
  assert.equal(out.how, "branches");
  assert.deepEqual(pairs(out.edges),
    ["a>k9", "b>k9", "c>k9", "input>a", "input>b", "input>c", "k9>output"]);
  const k = out.nodes.find((n) => n.id === "k9");
  assert.deepEqual(k.data, { n: 2, k: 3 });
  assert.equal(unwiredBlocks(out.nodes, out.edges).length, 0);
  // The branches stand in a column, the vote to their right, nothing on top of anything.
  const byId = Object.fromEntries(out.nodes.map((n) => [n.id, n]));
  assert.equal(new Set(["a", "b", "c"].map((id) => byId[id].position.x)).size, 1);
  assert.equal(new Set(["a", "b", "c"].map((id) => byId[id].position.y)).size, 3);
  assert.ok(k.position.x > byId.a.position.x);
  assert.ok(byId.output.position.x > k.position.x);
  // The new node is the selection; every line keeps the look.
  assert.deepEqual(out.nodes.filter((n) => n.selected).map((n) => n.id), ["k9"]);
  assert.ok(out.edges.every((x) => x.type === "smoothstep"));
});

test("blocks already side by side join the gate; one fed by nothing takes what feeds the others", () => {
  const nodes = [...io(), block("a", STEP_X, 0), block("b", STEP_X, 150), block("c", STEP_X, 300), block("z", 3 * STEP_X)];
  const edges = [e("input", "a"), e("input", "b"), e("a", "z"), e("b", "z"), e("z", "output")];
  const out = gatherInto({ nodes, edges }, ["a", "b", "c"], { id: "j", type: "knode", data: { n: 1 }, position: { x: 0, y: 0 } });
  assert.deepEqual(pairs(out.edges),
    ["a>j", "b>j", "c>j", "input>a", "input>b", "input>c", "j>z", "z>output"]);
  assert.equal(out.nodes.find((n) => n.id === "j").data.k, 3);
});

test("unconnected blocks are gathered with nothing invented in front of them", () => {
  const nodes = [...io(), block("a", STEP_X), block("b", STEP_X, 150)];
  const out = gatherInto({ nodes, edges: [] }, ["a", "b"], vote(1));
  assert.deepEqual(pairs(out.edges), ["a>k9", "b>k9"]);
});

test("one block selected: the gate goes after it, as before; Input and Output are never gathered", () => {
  const g = threeInSeries();
  assert.equal(gatherable(select(g.nodes, ["a"])), null);
  assert.equal(gatherable(select(g.nodes, ["input", "a"])), null);
  assert.equal(wireNewBlock({ ...g, nodes: select(g.nodes, ["a"]) }, vote(2)).how, "after");
  // A component added with several selected isn't gathered: it goes last in series, wired, as with none selected.
  const last = wireNewBlock({ ...g, nodes: select(g.nodes, ["a", "b"]) }, block("n", 0));
  assert.equal(last.how, "last");
  assert.deepEqual(pairs(last.edges), ["a>b", "b>c", "c>n", "input>a", "n>output"]);
});

test("New block beside it is a different, empty block in parallel", () => {
  const g = { nodes: select([...io(), block("a", STEP_X)], ["a"]), edges: [e("input", "a"), e("a", "output")] };
  const items = inPlaceItems(g.nodes, g.edges);
  assert.equal(items.items[1].key, "beside");
  const out = insertAlongside(g, items.ids, block("n", 0), { junctionId: "j" });
  assert.deepEqual(pairs(out.edges), ["a>j", "input>a", "input>n", "j>output", "n>j"]);
});

test("a vote over a block and its copy takes the copy's junction's place, leaving no 1 of 1 behind", () => {
  // Component, then Copy of it beside it: a and a2 merged at junction k4. Then a vote over both.
  const g = { nodes: select([...io(), block("a", STEP_X)], ["a"]), edges: [e("input", "a"), e("a", "output")] };
  const pair = insertAlongside(g, ["a"], block("a2", 0), { junctionId: "k4" });
  assert.deepEqual(pairs(pair.edges), ["a2>k4", "a>k4", "input>a", "input>a2", "k4>output"]);
  const out = wireNewBlock({ ...pair, nodes: select(pair.nodes, ["a", "a2"]) }, vote(1));
  assert.deepEqual(pairs(out.edges), ["a2>k9", "a>k9", "input>a", "input>a2", "k9>output"]);
  assert.ok(!out.nodes.some((n) => n.id === "k4"));
  // A junction other branches still feed stays.
  const nodes = [...io(), block("a", STEP_X), block("b", STEP_X, 150), block("c", STEP_X, 300)];
  const edges = [e("input", "a"), e("input", "b"), e("input", "c"), e("a", "j"), e("b", "j"), e("c", "j"), e("j", "output")];
  const kept = gatherInto({ nodes: [...nodes, { id: "j", type: "knode", data: { n: 1 }, position: { x: 2 * STEP_X, y: 150 } }], edges },
    ["a", "b"], vote(2));
  assert.deepEqual(pairs(kept.edges), ["a>k9", "b>k9", "c>j", "input>a", "input>b", "input>c", "j>output", "k9>j"]);
});

const standby = () => ({ id: "sb", type: "standby",
  data: { kind: "standby", label: "Standby", model: null, spares: 1, cold: true, dormancy: 0, startProb: 1, standbyModel: null },
  position: { x: 0, y: 0 } });
const pump = (id, y, data = {}) => block(id, STEP_X, y, { data: { label: id, model: { rate: 1 }, ...data } });

test("Standby group with two pumps selected wraps them: duty and spare in their place, wired as they were", () => {
  // input → (Pump A, Pump B) → junction → z → output: a pair "Copy of it beside it" drew.
  const nodes = [...io(), pump("Pump A", 0, { repair: { mttr: 8 } }), pump("Pump B", 150),
    { id: "j", type: "knode", data: { n: 1 }, position: { x: 2 * STEP_X, y: 75 } }, block("z", 3 * STEP_X)];
  const edges = [e("input", "Pump A"), e("input", "Pump B"), e("Pump A", "j"), e("Pump B", "j"), e("j", "z"), e("z", "output")];
  const out = wrapInStandby({ nodes, edges }, ["Pump A", "Pump B"], standby(), { repairable: true });
  assert.equal(out.how, "wrapped");
  // The units and the junction they merged into are gone: one block, fed and feeding as they were.
  assert.deepEqual(out.nodes.map((n) => n.id).sort(), ["input", "output", "sb", "z"]);
  assert.deepEqual(pairs(out.edges), ["input>sb", "sb>z", "z>output"]);
  assert.equal(unwiredBlocks(out.nodes, out.edges).length, 0);
  const sb = out.nodes.find((n) => n.id === "sb");
  assert.equal(sb.data.label, "Pump A / Pump B");
  assert.deepEqual(sb.data.model, { rate: 1 });
  assert.equal(sb.data.spares, 1);
  assert.deepEqual(sb.data.repair, { mttr: 8 });
  assert.equal(sb.data.k, undefined);
  assert.equal(sb.data.spareModels, undefined);
  assert.equal(sb.position.x, STEP_X);
  assert.ok(out.edges.every((x) => x.type === "smoothstep"));
});

test("Standby group: units on different lives keep them; two in series become a standby pair", () => {
  const nodes = [...io(), pump("a", 0), block("b", 2 * STEP_X, 0, { data: { label: "b", model: { rate: 2 } } })];
  const out = wrapInStandby({ nodes, edges: [e("input", "a"), e("a", "b"), e("b", "output")] }, ["a", "b"], standby());
  assert.deepEqual(pairs(out.edges), ["input>sb", "sb>output"]);
  const sb = out.nodes.find((n) => n.id === "sb");
  assert.deepEqual([sb.data.model, sb.data.spareModels], [{ rate: 1 }, [{ rate: 2 }]]);
  assert.equal(out.differ, true);
  // Not plain components (a junction, a repeat), or fewer than two: nothing to wrap.
  assert.equal(wrapInStandby({ nodes, edges: [] }, ["a"], standby()), null);
  assert.equal(wrapInStandby({ nodes: [...nodes, { id: "k", type: "knode", data: { n: 1 }, position: { x: 0, y: 0 } }], edges: [] },
    ["a", "k"], standby()), null);
  assert.equal(wrapInStandby({ nodes: [...nodes, pump("r", 300, { repeat_of: "a" })], edges: [] }, ["a", "r"], standby()), null);
});

test("Common-cause group is offered for blocks on parallel paths only, a repeat counting as its block", () => {
  // input → psu → a → output, input → ↺psu → b → output
  const nodes = [...io(), block("psu", STEP_X), block("psu2", STEP_X, 150, { data: { label: "psu", repeat_of: "psu" } }),
    block("a", 2 * STEP_X), block("b", 2 * STEP_X, 150)];
  const edges = [e("input", "psu"), e("psu", "a"), e("a", "output"), e("input", "psu2"), e("psu2", "b"), e("b", "output")];
  assert.equal(onParallelPaths(nodes, edges, ["a", "b"]), true);
  assert.equal(onParallelPaths(nodes, edges, ["psu", "a"]), false);
  assert.equal(onParallelPaths(nodes, edges, ["psu", "b"]), false); // through its repeat
  assert.equal(onParallelPaths(nodes, edges, ["a"]), false);
});
