import { test } from "node:test";
import assert from "node:assert/strict";
import { alikeGroups, alikeWords, leversOnce } from "./rbdAlike.js";
import { weakestLink } from "./features/rbd/calculator/availabilityText.js";

const unit = (i, data = {}) => ({ id: `u${i}`, type: "component", data: { label: `Unit ${i}`, model: { m: 1 }, repair: { r: 2 }, ...data } });
const wire = (ids) => ids.flatMap((id) => [{ source: "in", target: id }, { source: id, target: "vote" }]);
const four = (over = {}) => ({
  nodes: [{ id: "in", type: "input" }, unit(1), unit(2), unit(3), unit(4, over.data), { id: "vote", type: "knode" }],
  edges: wire(["u1", "u2", "u3", "u4"]), ...over.graph,
});

test("blocks alike and joined to the same blocks are one group; a difference of any kind takes one out", () => {
  assert.deepEqual(alikeGroups(four()).get("u3").ids, ["u1", "u2", "u3", "u4"]);
  assert.deepEqual(alikeGroups(four({ data: { repair: { r: 9 } } })).get("u1").labels, ["Unit 1", "Unit 2", "Unit 3"]);
  assert.equal(alikeGroups(four({ data: { repair: { r: 9 } } })).has("u4"), false);
  // Named in a setting of the diagram's (a common cause): its own.
  assert.equal(alikeGroups(four({ graph: { ccf_groups: [{ members: ["u1", "u2"] }] } })).get("u3").ids.length, 2);
  // In another place in the diagram: its own.
  const moved = four();
  moved.edges = [...wire(["u1", "u2", "u3"]), { source: "in", target: "u4" }, { source: "u4", target: "out" }];
  assert.equal(alikeGroups(moved).has("u4"), false);
  assert.equal(alikeGroups(null).size, 0);
  assert.equal(alikeWords({ labels: ["A", "B"] }), "any one of the 2 (A, B)");
  // One block of n identical: its units, as the ranking names them.
  const inverters = alikeGroups({ nodes: [{ id: "inv", type: "parallel", data: { label: "Inverter", n: 4 } }, { id: "one", type: "series", data: { n: 1 } }] });
  assert.equal(alikeWords(inverters.get("inv/3")), "any one of the 4 (Inverter 1 to Inverter 4)");
  assert.equal(inverters.size, 4);
});

test("what to improve lists a change to alike blocks once, numbered again", () => {
  const groups = alikeGroups(four({ data: { repair: { r: 9 } } }));
  const lever = (node, kind, gain, rank) => ({ id: `${node}|${kind}`, block_id: node, block: node, lever: kind, rank, effect: { availability: gain } });
  const rows = leversOnce([lever("u2", "repair", 0.05, 1), lever("u1", "repair", 0.03, 2), lever("u4", "repair", 0.025, 3), lever("u3", "repair", 0.02, 4),
    lever("u1", "life", 0.01, 5), { ...lever("u4", "life", 0, null), rank: null }], groups);
  // Simulated, the three differ by chance: the middle one stands for them, not the luckiest.
  assert.deepEqual(rows.map((r) => [r.rank, r.block, r.effect.availability]), [
    [1, "Any one of the 3 (Unit 1, Unit 2, Unit 3)", 0.03], [2, "u4", 0.025], [3, "u1", 0.01], [null, "u4", 0]]);
  // One with a cost typed for it is the row, so its gain per cost stays.
  const costed = leversOnce([lever("u2", "repair", 0.05, 1), { ...lever("u3", "repair", 0.05, 2), cost_to_change: 40 }], groups);
  assert.deepEqual([costed.length, costed[0].id], [1, "u3|repair"]);
});

test("a simulated weakest link among alike blocks is their mean, never the unluckiest one", () => {
  const per_node = [["u1", 0.32], ["u2", 0.28], ["u3", 0.3], ["u4", 0.1]].map(([id, share]) => ({ id, label: id, share }));
  const link = weakestLink({ importance: {}, per_node }, alikeGroups(four({ data: { repair: { r: 9 } } })));
  assert.deepEqual([link.label, link.alike], ["Any one of the 3 (Unit 1, Unit 2, Unit 3)", 3]);
  assert.ok(Math.abs(link.share - 0.3) < 1e-12);
  assert.equal(weakestLink({ importance: {}, per_node }).label, "u1");
});
