import test from "node:test";
import assert from "node:assert/strict";
import { clampNote, clampVotes, inputCounts, voteNote, voteState, voteUp } from "./rbdVotes.js";

test("a vote node is judged by the inputs wired into it", () => {
  assert.equal(voteState(2, 1), "too_many");
  assert.equal(voteState(2, 2), "all_must_work");
  assert.equal(voteState(1, 2), "ok");
  assert.equal(voteState(2, 3), "ok");
  assert.equal(voteState(1, 1), "ok");
  assert.equal(voteState(2, 0), "unwired");
  assert.equal(voteState(1, 0), "ok");
  assert.equal(voteState(0, 2), "too_many");
  assert.equal(voteNote(2, 1), "Needs 2 working inputs; 1 is wired in");
  assert.equal(voteNote(2, 2), "All 2 must work: no redundancy");
  assert.equal(voteNote(1, 2), "");
});

test("inputs are counted from the wires", () => {
  assert.deepEqual(inputCounts([{ source: "a", target: "v" }, { source: "b", target: "v" }, { source: "v", target: "out" }]),
    { v: 2, out: 1 });
});

test("removing wires below what a vote node needs clamps it, and says so", () => {
  const nodes = [{ id: "v", type: "knode", data: { label: "Logic", n: 2, k: 2 } }, { id: "a", type: "component", data: {} }];
  const { nodes: out, clamped } = clampVotes(nodes, { v: 2 }, { v: 1 });
  assert.equal(out[0].data.n, 1);
  assert.deepEqual(clamped, [{ id: "v", label: "Logic", from: 2, to: 1 }]);
  assert.equal(clampNote(clamped), "“Logic” now needs 1 of 1 (it needed 2, more than are wired in).");
  // Wiring in (or none left, mid-redrawing) never clamps.
  assert.equal(clampVotes(nodes, { v: 1 }, { v: 2 }).nodes, nodes);
  assert.equal(clampVotes(nodes, { v: 1 }, {}).nodes, nodes);
  // Still enough wired in: unchanged.
  const three = [{ id: "v", type: "knode", data: { n: 2 } }];
  assert.equal(clampVotes(three, { v: 3 }, { v: 2 }).clamped.length, 0);
});

test("a warning's Make it 1 of N comes from the check's vote node with the same words", async () => {
  const { voteFixFor } = await import("./rbdVotes.js");
  const nodes = [
    { id: "k1", kind: "all_must_work", inputs: 2, message: "“Vote” is 2 of 2: both must work" },
    { id: "k2", kind: "too_many", inputs: 1, message: "“Other” needs 2" },
  ];
  assert.deepEqual(voteFixFor("“Vote” is 2 of 2: both must work", nodes), { id: "k1", inputs: 2 });
  assert.equal(voteFixFor("“Other” needs 2", nodes), null);
  assert.equal(voteFixFor("anything", null), null);
});

test("a vote node's label stamped from its id is no name; its words say k of n", async () => {
  const { voteLabel, voteWords, junctionTip } = await import("./rbdVotes.js");
  assert.equal(voteLabel("k7", { label: "k7" }), null);
  assert.equal(voteLabel("k7", { label: " " }), null);
  assert.equal(voteLabel("k7", { label: "Pumps vote" }), "Pumps vote");
  assert.equal(voteWords(2, 3), "Voting node: 2 of 3 must work");
  assert.equal(junctionTip(null, 3), "Junction (voting node: any 1 of 3 must work): merges branches back into one path.\n"
    + "Double-click to set how many must work, e.g. 2 of 3.");
  assert.ok(!junctionTip("J", 2, false).includes("Double-click"));
});

test("a diagram that is one vote says what it needs in its question's words", () => {
  const vote = (need, n, change = (g) => g) => change({
    nodes: [{ id: "in", type: "input" }, ...Array.from({ length: n }, (_, i) => ({ id: `b${i}`, type: "component", data: {} })),
      { id: "v", type: "knode", data: { n: need } }, { id: "out", type: "output" }],
    edges: [...Array.from({ length: n }, (_, i) => [{ source: "in", target: `b${i}` }, { source: `b${i}`, target: "v" }]).flat(), { source: "v", target: "out" }],
  });
  assert.equal(voteUp(vote(17, 20)), "At least 17 of 20 up");
  assert.equal(voteUp(vote(1, 2)), "At least 1 of 2 up");
  assert.equal(voteUp(vote(3, 3)), "All 3 up");
  // Not where the vote isn't the whole of it: a block after it, two in a line into it, one drawn twice, too many needed.
  assert.equal(voteUp(vote(2, 3, (g) => ({ nodes: [...g.nodes, { id: "c", type: "component" }],
    edges: [...g.edges.slice(0, -1), { source: "v", target: "c" }, { source: "c", target: "out" }] }))), "");
  assert.equal(voteUp(vote(2, 3, (g) => ({ nodes: g.nodes, edges: [...g.edges.slice(2), { source: "in", target: "b0" }, { source: "b0", target: "b1" }] }))), "");
  assert.equal(voteUp(vote(2, 3, (g) => ({ ...g, nodes: g.nodes.map((n) => (n.id === "b2" ? { ...n, data: { repeat_of: "b1" } } : n)) }))), "");
  assert.equal(voteUp(vote(4, 3)), "");
  assert.equal(voteUp(null), "");
});
