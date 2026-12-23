import { test } from "node:test";
import assert from "node:assert/strict";
import {
  cutSetSumText, gatesOver, mergeEvents, reusableEvents, sharedNames,
  addChild, addRepeat, emptyTree, eventSummary, gateSummary, perMillionRates, indentRow, moveRow, newId, outdentRow, outlineRows,
  plainUnit, rbdBlocker, removeRow, rename, setEventData, setGate, shareText, timeText, treeIssues,
} from "./faultTree.js";

const build = () => {
  let t = emptyTree("Loss of flow");
  let r = addChild(t, "top", "gate", "and");
  t = r.tree;
  const g = r.id;
  r = addChild(t, g, "event");
  t = r.tree;
  const a = r.id;
  r = addChild(t, g, "event");
  t = r.tree;
  const b = r.id;
  r = addChild(t, "top", "event");
  return { t: r.tree, g, a, b, c: r.id };
};

test("adding gates and events builds the outline top first, depth first", () => {
  const { t, g, a, b, c } = build();
  const rows = outlineRows(t);
  assert.deepEqual(rows.map((x) => [x.id, x.depth]), [["top", 0], [g, 1], [a, 2], [b, 2], [c, 1]]);
  assert.equal(rows[1].node.gate, "and");
  assert.equal(newId(t, "e"), "e4");
});

test("an unfinished tree says what it still needs", () => {
  const { t, a, b, c } = build();
  assert.equal(treeIssues(t).length, 3);
  let done = setEventData(t, a, { probability: 0.1 });
  done = setEventData(done, b, { model: { distribution_id: "exponential", params: [{ name: "failure_rate", value: 1e-3 }] } });
  done = setEventData(done, c, { probability: 0.2, placeholder: true });
  assert.deepEqual(treeIssues(done), []);
  assert.equal(done.nodes.find((n) => n.id === c).placeholder, true);
  const empty = addChild(done, "top", "gate").tree;
  assert.match(treeIssues(empty)[0].text, /add a gate or basic event under it/);
});

test("a vote gate keeps k and flags k above its inputs", () => {
  const { t, g } = build();
  const v = setGate(t, g, "vote", 3);
  assert.equal(v.nodes.find((n) => n.id === g).k, 3);
  assert.match(treeIssues(v).find((i) => i.id === g).text, /needs 3 of its inputs but has 2/);
  assert.equal(setGate(v, g, "or").nodes.find((n) => n.id === g).k, undefined);
  assert.equal(gateSummary(setGate(v, g, "vote", 2).nodes.find((n) => n.id === g)), "Vote · 2 of 2");
});

test("delete removes the branch, and only what nothing else uses", () => {
  const { t, g, a } = build();
  const rows = outlineRows(t);
  const gone = removeRow(t, rows[1]);
  assert.deepEqual(gone.nodes.map((n) => n.id).sort(), ["e3", "top"]);
  // A repeated event stays while another gate still uses it.
  const rep = addRepeat(t, "top", a);
  const repRows = outlineRows(rep);
  assert.equal(repRows.filter((r) => r.id === a).length, 2);
  assert.ok(repRows.find((r) => r.id === a).repeated);
  const after = removeRow(rep, repRows.find((r) => r.id === g));
  assert.ok(after.nodes.some((n) => n.id === a));
  assert.equal(removeRow(t, rows[0]), t); // the top stays
});

test("an event already in the tree can go under another gate", () => {
  const { t, g, a, b, c } = build();
  assert.deepEqual(reusableEvents(t, "top").map((n) => n.id), [a, b]);
  assert.deepEqual(reusableEvents(t, g).map((n) => n.id), [c]);
  const rep = addRepeat(t, "top", a);
  assert.deepEqual(gatesOver(rep, a).map((n) => n.id), ["top", g]);
  assert.equal(addRepeat(rep, "top", a), rep); // there already
});

test("two events with one name are flagged, and become one", () => {
  const { t, g, a, c } = build();
  assert.deepEqual(sharedNames(t), []);
  let two = rename(rename(t, a, "Trip fails"), c, " trip fails ");
  two = setEventData(two, c, { probability: 0.02 });
  assert.deepEqual(sharedNames(two), [{ ids: [a, c], label: "Trip fails", canMerge: true }]);
  const one = mergeEvents(two, [a, c]);
  assert.deepEqual(gatesOver(one, a).map((n) => n.id), ["top", g]);
  assert.equal(one.nodes.find((n) => n.id === a).probability, 0.02);
  assert.equal(one.nodes.some((n) => n.id === c), false);
  assert.deepEqual(sharedNames(one), []);
  // Two under one gate are two things that share a name, not one event.
  assert.equal(sharedNames(rename(rename(t, a, "Pump"), "e2", "Pump"))[0].canMerge, false);
});

test("move up, down, into the gate above and back out", () => {
  const { t, g, c } = build();
  let rows = outlineRows(t);
  const cRow = rows.find((r) => r.id === c);
  const up = moveRow(t, cRow, -1);
  assert.deepEqual(up.nodes.find((n) => n.id === "top").inputs, [c, g]);
  const into = indentRow(t, cRow);
  assert.deepEqual(into.nodes.find((n) => n.id === g).inputs.slice(-1), [c]);
  rows = outlineRows(into);
  const out = outdentRow(into, rows, rows.find((r) => r.id === c));
  assert.deepEqual(out.nodes.find((n) => n.id === "top").inputs, [g, c]);
  assert.equal(indentRow(t, rows[1]), null); // first child: nothing above to go into
});

test("rename and the one-line summaries", () => {
  const { t, a } = build();
  assert.equal(rename(t, a, "Pump A fails").nodes.find((n) => n.id === a).label, "Pump A fails");
  assert.equal(eventSummary({ probability: 0.01 }), "Fixed probability 0.01");
  assert.equal(eventSummary({ probability: 0.000025 }), "Fixed probability 2.50 × 10⁻⁵");
  assert.equal(eventSummary({ model: { distribution_id: "exponential", params: [{ name: "failure_rate", value: 2e-5 }] } }, "Hours"),
    "Failure rate 20 per million hours");
  assert.equal(eventSummary({ model: { distribution_id: "exponential", params: [{ name: "failure_rate", value: 0.02 }] } }, "Days"),
    "Failure rate 0.02 per day");
  assert.equal(plainUnit("Hours"), "hours");
  assert.equal(plainUnit("km"), "km");
  assert.equal(plainUnit("Flight hours"), "Flight hours");
  assert.equal(eventSummary({ model: { source: "saved", modelId: "m1", name: "Pump fit" } }), "Saved model: Pump fit");
  assert.equal(eventSummary({}), "No failure data");
});

test("switching a gate to Vote starts at a majority, never 1 (an OR)", async () => {
  const { setGate, defaultVoteK, voteWarnings } = await import("./faultTree.js");
  const empty = { top: "top", nodes: [{ id: "top", type: "gate", gate: "or", label: "Top", inputs: ["g"] },
    { id: "g", type: "gate", gate: "or", label: "Pumping lost", inputs: [] }] };
  // No inputs yet: 2, not 1 (the walkthrough's "1 of 0" became "1 of 3", an OR).
  assert.equal(setGate(empty, "g", "vote").nodes[1].k, 2);
  const three = { ...empty, nodes: [empty.nodes[0], { ...empty.nodes[1], inputs: ["a", "b", "c"] }] };
  assert.equal(setGate(three, "g", "vote").nodes[1].k, 2);
  assert.equal(defaultVoteK({ inputs: ["a", "b", "c", "d"] }), 3);
  assert.equal(defaultVoteK({ inputs: ["a", "b", "c", "d", "e"] }), 3);
  // The name says which: "3 of 4" → 3.
  assert.equal(defaultVoteK({ label: "Loss (3 of 4 down)", inputs: ["a", "b", "c", "d"] }), 3);
  // A vote of 1 of n is flagged as an OR.
  const one = { ...three, nodes: [three.nodes[0], { ...three.nodes[1], gate: "vote", k: 1 }] };
  assert.match(voteWarnings(one)[0].text, /is an OR gate/);
});

test("a vote gate's name follows its k when the name stated it", async () => {
  const { setGate, syncVoteName, voteInName, voteWarnings } = await import("./faultTree.js");
  const tree = { top: "top", nodes: [{ id: "top", type: "gate", gate: "or", label: "Top", inputs: ["g"] },
    { id: "g", type: "gate", gate: "vote", k: 2, label: "Pumping lost (2 of 3 pumps down)", inputs: ["a", "b", "c"] }] };
  assert.equal(setGate(tree, "g", "vote", 3).nodes[1].label, "Pumping lost (3 of 3 pumps down)");
  assert.equal(syncVoteName("Arm 2oo3", 2, 1, 3), "Arm 1oo3");
  assert.equal(syncVoteName("Pumps", 2, 3, 3), "Pumps");
  assert.deepEqual([voteInName("2-out-of-3 lost").k, voteInName("2-out-of-3 lost").n], [2, 3]);
  // A name stating another vote than the gate's is flagged.
  const off = { ...tree, nodes: [tree.nodes[0], { ...tree.nodes[1], k: 1 }] };
  assert.match(voteWarnings(off)[0].text, /the name says 2 of 3, but the gate is 1 of 3/);
  assert.deepEqual(voteWarnings(tree), []);
});

test("shareText: a share of the top event in one form, a percentage to 3 significant figures", () => {
  assert.equal(shareText(0.3192), "31.9%");   // the cut-set share, the F-V and the tile alike
  assert.equal(shareText(0.00025), "0.025%");
  assert.equal(shareText(0), "0%");
  assert.equal(shareText(1e-9), "<0.001%");
  assert.equal(shareText(null), "—");
});

test("NOT and dynamic gates: summaries, dormancy and what stops analysis", async () => {
  const { setDormancy, dormancyWord } = await import("./faultTree.js");
  const { t, g, a, b } = build();
  const prob = (tree) => tree.nodes.reduce((x, n) => (n.type === "event" ? setEventData(x, n.id, { probability: 0.1 }) : x), tree);
  const done = prob(t);
  // NOT over two inputs: saved, but flagged.
  const not2 = setGate(done, g, "not");
  assert.match(treeIssues(not2).find((i) => i.id === g).text, /NOT gate takes one input, it has 2/);
  assert.equal(gateSummary(not2.nodes.find((n) => n.id === g)), "NOT · its input hasn't occurred");
  // A spare starts cold, takes a dormancy from 0 to 1 and drops it when switched away.
  const sp = setGate(done, g, "spare");
  assert.equal(sp.nodes.find((n) => n.id === g).dormancy, 0);
  assert.equal(gateSummary(sp.nodes.find((n) => n.id === g)), "SPARE · cold, 1 primary + 1 spare");
  const warm = setDormancy(sp, g, 0.5);
  assert.equal(warm.nodes.find((n) => n.id === g).dormancy, 0.5);
  assert.equal(setDormancy(warm, g, 2), warm); // out of range: unchanged
  assert.equal(dormancyWord(1), "hot");
  assert.equal(setGate(warm, g, "pand").nodes.find((n) => n.id === g).dormancy, undefined);
  assert.deepEqual(treeIssues(warm), []);
  assert.equal(gateSummary(setGate(done, g, "pand").nodes.find((n) => n.id === g)), "PAND · all of 2, in order");
  // A spare's spares are basic events; a gate there is flagged.
  let r = addChild(sp, g, "gate");
  assert.match(treeIssues(r.tree).find((i) => i.id === g).text, /must be a basic event/);
  // NOT and dynamic gates can't share a tree.
  r = addChild(warm, "top", "gate", "not");
  const mixed = prob(addChild(r.tree, r.id, "event").tree);
  assert.ok(treeIssues(mixed).some((i) => /both NOT gates and dynamic gates/.test(i.text)));
  // A dynamic gate with one input.
  const one = removeRow(setGate(done, g, "seq"), outlineRows(setGate(done, g, "seq")).find((x) => x.id === b));
  assert.match(treeIssues(one).find((i) => i.id === g).text, /SEQ gate needs at least two inputs/);
  void a;
});

test("every failure rate in a tree reads in one unit (ANA-RBD-35)", () => {
  const ev = (id, rate) => ({ id, type: "event", model: { distribution_id: "exponential", params: [{ name: "failure_rate", value: rate }] } });
  // A duty unit at 1/2000 an hour and spares at 1/1000 and 1/500: before, "500 per million hours"
  // sat beside "0.001 per hour" and "0.002 per hour".
  const tree = { unit: "Hours", nodes: [{ id: "g", type: "gate", gate: "spare" }, ev("a", 5e-4), ev("b", 1e-3), ev("c", 2e-3)] };
  const per = perMillionRates(tree);
  assert.equal(per, true);
  assert.deepEqual(tree.nodes.slice(1).map((n) => eventSummary(n, tree.unit, per)), [
    "Failure rate 500 per million hours", "Failure rate 1000 per million hours", "Failure rate 2000 per million hours"]);
  // Every rate 1e-3 an hour or more: per hour throughout; another unit: its own.
  assert.equal(perMillionRates({ ...tree, nodes: [ev("b", 1e-3), ev("c", 2e-3)] }), false);
  assert.equal(perMillionRates({ ...tree, unit: "Cycles" }), false);
  assert.equal(eventSummary(ev("a", 5e-4), "Hours", false), "Failure rate 5e-4 per hour");
});

test("the time typed in Running time is saved with the tree; blank goes back to the default", async () => {
  const { withEvaluateAt } = await import("./faultTree.js");
  const tree = emptyTree();
  assert.equal(withEvaluateAt(tree, "8760").evaluate_at, 8760);
  assert.equal("evaluate_at" in withEvaluateAt({ ...tree, evaluate_at: 8760 }, ""), false);
  assert.equal("evaluate_at" in withEvaluateAt(tree, "0"), false);
  assert.equal("evaluate_at" in withEvaluateAt(tree, "-3"), false);
});

test("Open as RBD knows before the click when a tree can't be drawn as blocks (DES-J11)", () => {
  const gate = (id, g) => ({ id, type: "gate", gate: g, label: id, inputs: ["e"] });
  assert.equal(rbdBlocker({ nodes: [gate("t", "or"), gate("a", "and"), gate("s", "spare"), gate("v", "vote")] }), null);
  assert.equal(rbdBlocker({ nodes: [gate("t", "or"), gate("n", "not")] }), "It has NOT gates, which a block diagram can't draw");
  assert.equal(rbdBlocker({ nodes: [gate("p", "pand"), gate("q", "seq"), gate("n", "not")] }),
    "It has NOT, PAND and SEQ gates, which a block diagram can't draw");
});

test("a failed evaluation says it in plain words and can be run again (FSE-J06)", async () => {
  const { readFileSync } = await import("node:fs");
  const { plainLoadError } = await import("./components/loadFailed.js");
  assert.equal(plainLoadError(new TypeError("Failed to fetch")),
    "Reliafy couldn't be reached. Check your connection, then try again.");
  const src = readFileSync(new URL("./views/FaultTreeEditor.jsx", import.meta.url), "utf8");
  assert.match(src, /plainLoadError\(analysis\.error\)/);
  assert.match(src, /onClick=\{\(\) => runAnalysis\(tInput\)\}>Try again</);
});

test("the cut sets added up: over the top event because two can happen together, under it because averages are multiplied", () => {
  const fmt = (v) => String(v);
  assert.equal(cutSetSumText(0.00632, 0.0063, { fmt }),
    "Added up, the cut sets come to 0.00632; the top event is 0.0063. Two can happen together, and adding counts that twice.");
  // Two pairs proof-tested together: adding can't count anything twice and come to less.
  const less = cutSetSumText(0.0051, 0.0055, { fmt, averaged: true });
  assert.match(less, /Each cut set multiplies its blocks' averages over the test cycle; blocks tested together/);
  assert.ok(!/twice/.test(less));
  // Under it for a reason not known here (a shared cause the tree doesn't draw), or the same: the figures alone.
  assert.equal(cutSetSumText(0.0051, 0.0055, { fmt }), "Added up, the cut sets come to 0.0051; the top event is 0.0055.");
  assert.equal(cutSetSumText(0.0055, 0.0055, { fmt, averaged: true }), "Added up, the cut sets come to 0.0055; the top event is 0.0055.");
});

test("a report names the 10% time only when the tree was evaluated at it", () => {
  const ten = "Evaluated at the time the top event reaches about 10%. ";
  assert.equal(timeText({ kind: "reliability", t: 812.5, t_default: 812.5 }), ten);
  // Saved at t = 1 h (SYS-J12): the tile says "by 1 hours", and the 10% line isn't added.
  assert.equal(timeText({ kind: "reliability", t: 1, t_default: 812.5 }), "");
  assert.equal(timeText({ kind: "probability", t: null, t_default: null }), "");
});
