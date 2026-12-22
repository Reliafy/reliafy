import test from "node:test";
import assert from "node:assert/strict";
import { applyIntervals, drawnApart, maintainedBlocks, unitCount } from "./rbdIntervals.js";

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
