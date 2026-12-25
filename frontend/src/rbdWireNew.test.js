// "+ Add block" wires every kind of block the same way (wireNewBlock), the
// hint knows which blocks are unwired, Connect to › lists the blocks a line
// can go to, and a block's figures are in its model's own unit.
// Run with: node --test src/
import test from "node:test";
import assert from "node:assert/strict";
import { STEP_X, blockName, connectMenuItems, connectTargets, unwiredBlocks, wireNewBlock } from "./rbdBuilderOps.js";
import { blockUnit, lifeLine } from "./components/rbdModelText.js";
import { echoUnits } from "./unitConvert.js";

const io = () => [
  { id: "input", type: "input", data: { label: "Input" }, position: { x: 0, y: 0 } },
  { id: "output", type: "output", data: { label: "Output" }, position: { x: 4 * STEP_X, y: 0 } },
];
const block = (id, x, extra = {}) => ({ id, type: "component", data: { label: id }, position: { x, y: 0 }, ...extra });
const e = (source, target, extra = {}) => ({ id: `${source}-${target}`, source, target, ...extra });
const pairs = (edges) => edges.map((x) => `${x.source}>${x.target}`).sort();
const LOOK = { type: "smoothstep" };

// Every kind "+ Add block" offers.
const KINDS = {
  standby: { id: "sb9", type: "standby", data: { kind: "standby", label: "Standby", spares: 1 } },
  vote: { id: "k9", type: "knode", data: { n: 2 } },
  junction: { id: "k9", type: "knode", data: { n: 1, k: 2 } },
  loadshare: { id: "ls9", type: "loadshare", data: { kind: "loadshare", label: "Load-sharing" } },
  series: { id: "se9", type: "series", data: { kind: "series", label: "Series", n: 2 } },
  parallel: { id: "pa9", type: "parallel", data: { kind: "parallel", label: "Parallel", n: 2 } },
  subsystem: { id: "ss9", type: "subsystem", data: { kind: "subsystem", label: "Sub-system", rbd: null } },
  component: { id: "c9", type: "component", data: { label: "Component 9" } },
};
const fresh = (k) => ({ ...KINDS[k], position: { x: 0, y: 0 } });

for (const kind of Object.keys(KINDS)) {
  test(`${kind}: on a new diagram it goes between Input and Output`, () => {
    const out = wireNewBlock({ nodes: io(), edges: [] }, fresh(kind), LOOK);
    assert.equal(out.how, "first");
    const id = KINDS[kind].id;
    assert.deepEqual(pairs(out.edges), [`${id}>output`, `input>${id}`].sort());
  });

  test(`${kind}: after the selected block, in series`, () => {
    const g = { nodes: [...io(), block("a", STEP_X, { selected: true })], edges: [e("input", "a"), e("a", "output")] };
    const out = wireNewBlock(g, fresh(kind), LOOK);
    assert.equal(out.how, "after");
    const id = KINDS[kind].id;
    assert.deepEqual(pairs(out.edges), [`${id}>output`, `a>${id}`, "input>a"].sort());
    assert.ok(out.edges.every((x) => x.type === "smoothstep"));
    // The new block is the selection.
    assert.deepEqual(out.nodes.filter((n) => n.selected).map((n) => n.id), [id]);
  });

  test(`${kind}: on the selected connection`, () => {
    const g = { nodes: [...io(), block("a", STEP_X)], edges: [e("input", "a", { selected: true }), e("a", "output")] };
    const out = wireNewBlock(g, fresh(kind), LOOK);
    assert.equal(out.how, "split");
    const id = KINDS[kind].id;
    assert.deepEqual(pairs(out.edges), ["a>output", `${id}>a`, `input>${id}`].sort());
  });

  test(`${kind}: nothing selected, last in series before Output`, () => {
    const g = { nodes: [...io(), block("a", STEP_X)], edges: [e("input", "a"), e("a", "output")] };
    const out = wireNewBlock(g, fresh(kind), LOOK);
    assert.equal(out.how, "last");
    const id = KINDS[kind].id;
    assert.deepEqual(pairs(out.edges), [`${id}>output`, `a>${id}`, "input>a"].sort());
    assert.equal(unwiredBlocks(out.nodes, out.edges).length, 0);
  });
}

test("unwired where no single place applies (two lines into Output)", () => {
  const g = { nodes: [...io(), block("a", STEP_X), block("b", STEP_X)],
    edges: [e("input", "a"), e("input", "b"), e("a", "output"), e("b", "output")] };
  assert.equal(wireNewBlock(g, fresh("standby"), LOOK), null);
});

test("unwiredBlocks: blocks with no line in or out, never Input or Output", () => {
  const nodes = [...io(), block("a", STEP_X), block("b", 2 * STEP_X), block("c", 3 * STEP_X)];
  const edges = [e("input", "a"), e("a", "output"), e("input", "b")];
  assert.deepEqual(unwiredBlocks(nodes, edges), ["b", "c"]);
});

test("connectTargets: not itself, not Input, not what it already feeds; right of it first", () => {
  const nodes = [...io(), block("a", STEP_X), block("b", 2 * STEP_X), block("z", -STEP_X)];
  const got = connectTargets(nodes, [e("a", "b")], "a").map((t) => t.id);
  assert.deepEqual(got, ["output", "z"]);
  assert.deepEqual(connectTargets(nodes, [], "output"), []);
  assert.equal(connectTargets(nodes, [], "input")[0].id, "a");
});

test("blockName: junctions and voting nodes have names too", () => {
  assert.equal(blockName({ id: "k1", type: "knode", data: { n: 1 } }), "Junction");
  assert.equal(blockName({ id: "k2", type: "knode", data: { n: 2 } }), "Voting node (2 of N)");
  assert.equal(blockName({ id: "k3", type: "knode", data: { n: 2, label: "Trip vote" } }), "Trip vote");
});

test("connectMenuItems: at most 10, the rest behind Another block…", () => {
  const items = Array.from({ length: 25 }, (_, i) => ({ id: `t${i}`, label: `T${i}` }));
  const top = connectMenuItems(items);
  assert.equal(top.length, 10);
  assert.equal(top[9].label, "Another block…");
  assert.equal(top[9].more, true);
  assert.deepEqual(connectMenuItems(items.slice(0, 10)), items.slice(0, 10));
});

const weibull = (unit) => ({ distribution: "Weibull", distribution_id: "weibull", unit,
  params: [{ name: "alpha", value: 200000 }, { name: "beta", value: 1.5 }] });

test("a cycles model in an hours diagram reads in cycles, not hours", () => {
  assert.equal(blockUnit(weibull("Cycles"), "Hours"), "Cycles");
  const line = lifeLine(weibull("Cycles"), blockUnit(weibull("Cycles"), "Hours"));
  assert.ok(!/\bh\b/.test(line), line);
  assert.match(line, /cycles/i);
});

test("a days model reads in days; a model with no unit takes the diagram's", () => {
  assert.equal(blockUnit(weibull("days"), "Hours"), "days");
  assert.equal(blockUnit(weibull(""), "Hours"), "Hours");
  assert.equal(blockUnit(weibull(undefined), "Hours"), "Hours");
});

test("the dialog's mean: in the model's unit, with the diagram's figure beside it", () => {
  assert.deepEqual(echoUnits(weibull("days"), "Hours"), { own: "days", other: "Hours", factor: 24 });
  assert.deepEqual(echoUnits(weibull("Cycles"), "Hours"), { own: "Cycles", other: null, factor: null });
  assert.deepEqual(echoUnits(weibull(""), "Hours"), { own: "Hours", other: null, factor: null });
  assert.deepEqual(echoUnits(weibull("hours"), "Hours"), { own: "hours", other: null, factor: null });
});

test("on a network one line is enough to be connected: it works both ways", () => {
  const nodes = [{ id: "S", type: "knode", data: {} }, { id: "a", type: "component", data: {} }, { id: "loose", type: "component", data: {} }];
  const edges = [{ source: "S", target: "a" }];
  assert.deepEqual(unwiredBlocks(nodes, edges), ["S", "a", "loose"]);
  assert.deepEqual(unwiredBlocks(nodes, edges, { network: true }), ["loose"]);
});
