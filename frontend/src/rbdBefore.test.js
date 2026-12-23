// Run with: node --test src/
// The answer a diagram had before its last change, and the words for what changed.
import { test } from "node:test";
import assert from "node:assert/strict";
import { answerBefore, diagramFacts, keepAnswer, lastAnswer, whatChanged } from "./rbdBefore.js";

const exp = (mean) => ({ source: "params", distribution: "Exponential", distribution_id: "exponential", params: [{ name: "failure_rate", value: 1 / mean }] });
const weibull = (alpha, beta) => ({ distribution: "Weibull", distribution_id: "weibull", params: [{ name: "alpha", value: alpha }, { name: "beta", value: beta }] });
// ``n`` identical trains into a ``need``-of-n vote.
const fleet = ({ n = 32, need = 28, life = 23, repair = 2, ...rest } = {}) => {
  const ids = Array.from({ length: n }, (_, i) => `u${i + 1}`);
  return {
    unit: "Days", repairable: true,
    nodes: [{ id: "in", type: "input" }, { id: "out", type: "output" }, { id: "v", type: "knode", data: { n: need, k: n } },
      ...ids.map((id, i) => ({ id, type: "component", position: { x: 0, y: i * 40 }, data: { label: `Train ${i + 1}`, model: exp(life), repair: exp(repair) } }))],
    edges: [...ids.flatMap((id) => [{ source: "in", target: id }, { source: id, target: "v" }]), { source: "v", target: "out" }],
    ...rest,
  };
};
const words = (was, now) => whatChanged(diagramFacts(was), diagramFacts(now)).replaceAll("\u00a0", " ");
const edit = (graph, id, data) => ({ ...graph, nodes: graph.nodes.map((n) => (n.id === id ? { ...n, data: { ...n.data, ...data } } : n)) });

test("one more alike block, its vote, the repair time and the crews each read in a few words", () => {
  assert.equal(words(fleet(), fleet({ n: 33 })), "33 blocks alike, not 32 · 28 of 33");
  assert.equal(words(fleet({ n: 33 }), fleet()), "32 blocks alike, not 33 · 28 of 32");
  assert.equal(words(fleet(), fleet({ repair: 1.2 })), "MTTR 1.2 d, not 2 d, on 32 blocks");
  assert.equal(words(fleet(), fleet({ life: 30 })), "MTBF 30 d, not 23 d, on 32 blocks");
  assert.equal(words(fleet(), fleet({ need: 27 })), "27 of 32, not 28");
  assert.equal(words(fleet(), fleet({ n: 33, need: 29 })), "33 blocks alike, not 32 · 29 of 33, not 28 of 32");
  assert.equal(words(fleet(), fleet({ repair_crews: { crews: 1 } })), "1 repair crew");
  assert.equal(words(fleet({ repair_crews: { crews: 1 } }), fleet({ repair_crews: { crews: 2 } })), "2 repair crews, not 1");
  assert.equal(words(fleet({ repair_crews: { crews: 1 } }), fleet()), "a crew for every repair, not 1");
  assert.equal(words(fleet(), fleet({ repair: 1.2, repair_crews: { crews: 1 } })), "MTTR 1.2 d, not 2 d, on 32 blocks · 1 repair crew");
});

test("one or two blocks are named; what a few words can't say isn't tried", () => {
  const g = fleet({ n: 3, need: 2 });
  assert.equal(words(g, edit(g, "u2", { repair: exp(5) })), "MTTR 5 d, not 2 d, on Train 2");
  assert.equal(words(g, edit(g, "u2", { model: weibull(30, 2) })), "life η 30 d · β 2, not MTBF 23 d, on Train 2");
  assert.equal(words(edit(g, "u2", { model: weibull(30, 2) }), edit(g, "u2", { model: weibull(45, 2) })), "life η 45 d, not η 30 d, on Train 2");
  // Two different new repair times have no one figure.
  assert.equal(words(g, edit(edit(g, "u1", { repair: exp(5) }), "u2", { repair: exp(4) })), "repair changed on Train 1 and Train 2");
  assert.equal(words(g, edit(g, "u1", { duty: 0.5 })), "settings changed on Train 1");
  const pump = { ...g, nodes: [...g.nodes, { id: "p", type: "component", data: { label: "Pump", model: exp(90), repair: exp(1) } }] };
  assert.equal(words(g, pump), "Pump added");
  assert.equal(words(pump, g), "Pump taken out");
  assert.equal(words(g, { ...g, edges: g.edges.slice(1) }), "connections changed");
  assert.equal(words(g, { ...g, ccf_groups: [{ members: ["u1", "u2"], beta: 0.1 }] }), "common-cause groups changed");
  assert.equal(words(g, { ...g, unit: "Hours", ccf_groups: [{ members: ["u1", "u2"], beta: 0.1 }], repair_crews: { crews: 1 }, safety_function: true }), "several changes");
  // A block of identical units keeps its count on itself.
  const bank = (n) => ({ unit: "Days", repairable: true, edges: [], nodes: [{ id: "b", type: "parallel", data: { label: "Bank", n, model: exp(23), repair: exp(2) } }] });
  assert.equal(words(bank(4), bank(5)), "5 units, not 4, in Bank");
});

test("a name, a place on the canvas or a price is no change to the answer", () => {
  const g = fleet();
  const same = { ...edit(g, "u1", { label: "Set 01" }), costs: { downtime_rate: 100 } };
  same.nodes = same.nodes.map((n) => ({ ...n, position: { x: 9, y: 9 } }));
  assert.equal(words(g, same), "");
  assert.equal(diagramFacts(g).sig, diagramFacts(same).sig);
});

test("the answer from before the last change stays beside the new one, one at a time", () => {
  const [a, b, c] = [fleet(), fleet({ repair: 1.2 }), fleet({ repair: 1.2, repair_crews: { crews: 1 } })].map(diagramFacts);
  const answer = (value, over = "in the long run") => ({ value, over, method: "exact", range: null });
  let kept = keepAnswer({}, a, answer("89.15%"));
  assert.equal(answerBefore(kept, a), null); // nothing before the first
  // The same diagram over another window is still the same diagram.
  kept = keepAnswer(kept, a, answer("89.17%", "over the first 5 years"));
  assert.equal(answerBefore(kept, a), null);
  // Changed and not calculated: the last answer, with what has changed since.
  assert.equal(lastAnswer(kept, b).answer.value, "89.17%");
  kept = keepAnswer(kept, b, answer("98.03%"));
  assert.equal(answerBefore(kept, b).answer.value, "89.17%");
  assert.match(answerBefore(kept, b).changed, /^MTTR 1\.2.d, not 2.d, on 32 blocks$/);
  // Another window of the new diagram leaves it there.
  kept = keepAnswer(kept, b, answer("98.04%", "over the first 5 years"));
  assert.equal(answerBefore(kept, b).answer.value, "89.17%");
  // One a simulation alone can answer has no figure yet: what it was before is there meanwhile.
  assert.deepEqual(keepAnswer(kept, c, null), kept);
  assert.deepEqual(answerBefore(kept, c), { answer: answer("98.04%", "over the first 5 years"), changed: "1 repair crew" });
  kept = keepAnswer(kept, c, answer("0.6%"));
  assert.equal(answerBefore(kept, c).answer.value, "98.04%");
});
