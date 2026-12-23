import test from "node:test";
import assert from "node:assert/strict";
import { applyIntervals, choosesInterval, designLeavesOut, designNeeds, drawnApart, maintainedBlocks, savedOn, unitCount, unitsRunning, unplannedBlocks, withPlannedJobs } from "./rbdIntervals.js";

const age = (interval) => ({ policy: "age", interval, cost: 2000 });
const graph = (task) => ({
  nodes: [
    { id: "input", type: "input", position: { x: 0, y: 0 } },
    { id: "c1", type: "component", position: { x: 200, y: 0 }, data: { label: "Feed pump", ...task } },
    { id: "pl2", type: "parallel", position: { x: 400, y: 0 }, data: { label: "Transfer pump", n: 2, ...task } },
    { id: "output", type: "output", position: { x: 600, y: 0 } },
  ],
  edges: [{ id: "e1", source: "input", target: "c1" }, { id: "e2", source: "c1", target: "pl2" }, { id: "e3", source: "pl2", target: "output" }],
});
const data = (g, id) => g.nodes.find((n) => n.id === id)?.data;

test("identical units say how they're taken to run, beside the ages chosen for them", () => {
  assert.deepEqual(unitsRunning(graph({})), ["Transfer pump: 2 units, each runs all the time"]);
  const half = graph({});
  half.nodes[2].data.duty = 0.5;
  assert.deepEqual(unitsRunning(half), ["Transfer pump: 2 units, each runs 50% of the time"]);
  assert.deepEqual(unitsRunning(null), []);
});

test("a block of identical units has an interval to choose, and the plan is written on it", () => {
  // The chosen age reached the single pump and not the block of two, which kept the old one.
  const g = graph({ preventive: age(3000) });
  assert.deepEqual(maintainedBlocks(g).replacement.map((n) => [n.id, unitCount(n)]), [["c1", 1], ["pl2", 2]]);
  const out = applyIntervals(g, [{ id: "c1", interval: 3353 }, { id: "pl2", interval: 2209, n: 2 }]);
  assert.equal(data(out, "c1").preventive.interval, 3353);
  assert.deepEqual(data(out, "pl2").preventive, age(2209));
  assert.deepEqual(applyIntervals(g, [{ id: "pl2", interval: null, never: true, n: 2 }]).nodes.map((n) => !!n.data?.preventive),
    [false, true, false, false]);
});

test("units tested at different times: the block is drawn as its units, each with its first test", () => {
  const g = graph({ inspection: { interval: 8760, cost: 500 } });
  const unit_of = { id: "pl2", label: "Transfer pump", n: 2 };
  const rows = [{ id: "pl2/1", interval: 17520, offset: 0, unit_of }, { id: "pl2/2", interval: 17520, offset: 8760, unit_of }];
  assert.deepEqual(drawnApart(rows), [unit_of]);
  const out = applyIntervals(g, rows);
  assert.equal(data(out, "pl2"), undefined);
  const units = out.nodes.filter((n) => /^Transfer pump \d/.test(n.data?.label || ""));
  assert.deepEqual(units.map((n) => [n.type, n.data.inspection.interval, n.data.inspection.offset]),
    [["component", 17520, undefined], ["component", 17520, 8760]]);
  assert.equal(new Set(out.nodes.map((n) => n.id)).size, out.nodes.length);
  // Fed by the pump before them, joined into what came after.
  assert.deepEqual(out.edges.filter((e) => e.source === "c1").map((e) => e.target), units.map((n) => n.id));
});

test("a block with a life and a repair can have its age chosen from its planned job alone", () => {
  const g = graph({ model: { distribution_id: "weibull" }, repair: { distribution_id: "lognormal" } });
  assert.deepEqual(unplannedBlocks(g).map((n) => n.id), ["c1", "pl2"]);
  assert.deepEqual(withPlannedJobs(g, {}), { graph: g, ids: [] });
  // A row with nothing in it, or a 0, isn't a planned job.
  const { graph: asked, ids } = withPlannedJobs(g, { c1: { duration: "6.25", cost: "2000" }, pl2: { duration: "", cost: "0" } });
  assert.deepEqual(ids, ["c1"]);
  assert.deepEqual(data(asked, "c1").preventive, { policy: "age", interval: "", duration: 6.25, cost: 2000 });
  assert.equal(data(asked, "pl2").preventive, undefined);
  // The chosen age goes on it; "never" leaves the block as it was.
  assert.equal(data(applyIntervals(asked, [{ id: "c1", interval: 3353 }]), "c1").preventive.interval, 3353);
  assert.equal(data(applyIntervals(asked, [{ id: "c1", interval: null, never: true }]), "c1").preventive, undefined);
  // One with planned work already, or with no repair, isn't asked about.
  assert.equal(unplannedBlocks(graph({ model: {}, repair: {}, preventive: age(100) })).length, 0);
  assert.equal(unplannedBlocks(graph({ model: {} })).length, 0);
});

test("Replace at age with nothing typed yet is asked for its figures, not dropped from the table", () => {
  const g = graph({ model: { distribution_id: "weibull" }, repair: { distribution_id: "lognormal" }, preventive: { policy: "age" } });
  assert.deepEqual(maintainedBlocks(g).replacement, []); // nothing to choose its age by
  assert.deepEqual(unplannedBlocks(g).map((n) => n.id), ["c1", "pl2"]);
  const { graph: asked, ids } = withPlannedJobs(g, { pl2: { duration: "6.25", cost: "2000" } });
  assert.deepEqual(ids, ["pl2"]);
  assert.equal("preventive" in data(asked, "c1"), false); // a blank row runs to failure
  assert.deepEqual(data(asked, "pl2").preventive, { policy: "age", interval: "", duration: 6.25, cost: 2000 });
  // With a cost already on it, it's one of the blocks an age is chosen for.
  assert.equal(maintainedBlocks(graph({ preventive: { policy: "age", cost: 2000 } })).replacement.length, 2);
});

test("what a plan saves on running to failure", () => {
  assert.deepEqual(savedOn({ cost_rate: 10 }, { cost_rate: 7 }), { rate: 3, share: 0.3 });
  assert.equal(savedOn(null, { cost_rate: 7 }), null);
  assert.equal(savedOn({ cost_rate: 10 }, { cost_rate: null }), null);
});

test("Design with nothing to work on: groups it doesn't work on are said first, never offered copies", () => {
  const need = "It needs a single, series or parallel block with a life and a repair, or a purchase price (double-click a block).";
  const plain = designNeeds({ nodes: [{ id: "in", type: "input" }, { id: "a", type: "component", data: {} }] });
  assert.deepEqual([plain.body, plain.calc], [need, false]);
  assert.match(plain.title, /^Design: the cheapest copies/);
  const pumps = { id: "n1", type: "standby", data: { label: "Pumps", model: {}, repair: {}, costs: { acquisition: "22000" } } };
  const only = designNeeds({ nodes: [{ id: "in", type: "input" }, pumps] });
  assert.equal(only.title, "Design doesn't work on standby groups");
  assert.ok(only.calc && only.body.startsWith("Pumps stays as drawn. The Calculator's Which change gains most? shows what one more spare gains; give each spare its price there (Add costs to change…) to rank them by benefit per cost."));
  const fans = { id: "n2", type: "loadshare", data: { label: "Fans" } };
  assert.equal(designNeeds({ nodes: [fans, { id: "a", type: "component", data: {} }] }).body,
    `${need} Fans stays as drawn: Design doesn't work on load-sharing groups.`);
  assert.equal(designLeavesOut({ nodes: [pumps, fans, pumps, pumps] }).line,
    "Pumps, Fans, Pumps and 1 more stay as drawn: Design doesn't work on standby groups or load-sharing groups.");
  assert.equal(designLeavesOut({ nodes: [{ id: "a", type: "component" }] }), null);
});

test("a block's dialog leads to Design only where Design would work out its age or interval", () => {
  const life = { model: { source: "params" }, repair: { source: "params" } };
  assert.equal(choosesInterval("component", { preventive: { interval: 500 } }), true); // by age unless it says otherwise
  assert.equal(choosesInterval("component", { preventive: { policy: "block", interval: 500 } }, life), false);
  assert.equal(choosesInterval("parallel", { inspection: { interval: 8760 } }), true);
  assert.equal(choosesInterval("component", {}, life), true); // no planned work yet: an age can be chosen
  assert.equal(choosesInterval("component", {}, { model: life.model, repair: null }), false); // repaired instantly
  assert.equal(choosesInterval("standby", { preventive: { interval: 500 } }, life), false);
  assert.equal(choosesInterval("component", { repeat_of: "a", inspection: { interval: 1 } }), false);
});
