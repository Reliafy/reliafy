import { test } from "node:test";
import assert from "node:assert/strict";
import {
  applyTreePlan, mergeTreeData, setTreeSetting, treeBlockPlan, treeGraph, treeKey, treeRowProblems, treeTaskPath,
} from "./rbdTreePlan.js";

const row = (plan, extra = {}) => ({ position: { id: "p1", name: "Pump A" }, used: plan ? "t1" : null, plan, ...extra });
const AGE = { task: "age", interval: 4383, basis: "calendar", duration: 8, cost: 1200, inspection_cost: null, group: null };

test("the task replaces whatever was drawn; the diagram keeps only its own settings", () => {
  const data = { label: "Pump A", duty: 0.5, crew_priority: 2, preventive: { policy: "block", interval: 1, cost: 5 },
    tree_settings: { opportunity: 2000, threshold: 0.1 } };
  const out = mergeTreeData(data, row(AGE));
  assert.deepEqual(out.preventive, { policy: "age", interval: 4383, duration: 8, cost: 1200, opportunity: 2000 });
  assert.equal(out.duty, 0.5);
  assert.equal(out.crew_priority, 2);
  assert.deepEqual(out.tree_settings, { opportunity: 2000, threshold: 0.1 });
  assert.deepEqual(out.tree_plan, { position_id: "p1", task_id: "t1" });
});

// The browser sends the merged diagram and the server merges it again (rbd_tree_plan.merge): the
// diagram's own settings must survive that second pass, for every kind of task.
test("merging twice gives the same data: each setting kind survives the round trip", () => {
  const kinds = [
    [AGE, { opportunity: 2000 }],
    [{ ...AGE, task: "condition", interval: 730.5, duration: null, cost: null, inspection_cost: 90 },
      { threshold: 0.05, cost: 4500, duration: 8 }],
    [{ ...AGE, task: "test", interval: 8766, duration: 2, cost: 300 }, { offset: 100, coverage: 0.9, full_test: 4 }],
  ];
  for (const [plan, settings] of kinds) {
    const once = mergeTreeData({ label: "X", tree_settings: settings }, row(plan));
    const twice = mergeTreeData(once, row(plan));
    assert.deepEqual(twice, once);
    const where = plan.task === "test" ? twice.inspection : twice.preventive;
    for (const [k, v] of Object.entries(settings)) assert.equal(where[k], v, `${plan.task}: ${k}`);
  }
});

test("no tasks on the position: it runs to failure", () => {
  const out = mergeTreeData({ label: "B", preventive: { policy: "age", interval: 9 } }, row(null));
  assert.equal(out.preventive, undefined);
  assert.equal(out.inspection, undefined);
});

test("a proof test leaves any group; on condition takes the RBD's replacement figures", () => {
  const test_ = mergeTreeData({ maintenance_group: "g", tree_settings: { offset: 10 } },
    row({ ...AGE, task: "test", interval: 8766, duration: 2, cost: 300 }));
  assert.deepEqual(test_.inspection, { interval: 8766, duration: 2, cost: 300, offset: 10 });
  assert.equal(test_.maintenance_group, undefined);
  const cond = mergeTreeData({ tree_settings: { threshold: 0.05, cost: 900, duration: 4, offset: 3 } },
    row({ ...AGE, task: "condition", interval: 730.5, duration: null, cost: null, inspection_cost: 40, group: "Shut" }));
  assert.deepEqual(cond.preventive, { policy: "condition", interval: 730.5, inspection_cost: 40, threshold: 0.05, cost: 900, duration: 4 });
  assert.equal(cond.maintenance_group, "Shut");
});

test("applyTreePlan touches only tree-linked blocks", () => {
  const nodes = [{ id: "a", type: "component", data: { label: "A" } }, { id: "b", type: "component", data: { label: "B", preventive: { policy: "age", interval: 3 } } }];
  const out = applyTreePlan(nodes, { blocks: { a: row(AGE) } });
  assert.equal(out[0].data.preventive.interval, 4383);
  assert.equal(out[1], nodes[1]);
  assert.equal(applyTreePlan(nodes, null), nodes);
});

test("settings and what's left to set", () => {
  let d = setTreeSetting({}, "threshold", 0.05);
  assert.deepEqual(d.tree_settings, { threshold: 0.05 });
  d = setTreeSetting(d, "threshold", null);
  assert.equal(d.tree_settings, undefined);
  const cond = row({ ...AGE, task: "condition" });
  assert.match(treeRowProblems({}, cond)[0], /threshold/);
  assert.deepEqual(treeRowProblems({ tree_settings: { threshold: 0.1 } }, cond), []);
  const running = row({ ...AGE, interval: 500, basis: "operating" });
  // Runs blank: the block runs all the time, so running hours are calendar hours.
  assert.deepEqual(treeRowProblems({}, running), []);
  assert.deepEqual(treeRowProblems({ duty: 0.25 }, running), []);
});

test("a task by use on an hours counter is a running-hours task, replacement or proof test (#365)", () => {
  const pm = mergeTreeData({ duty: 0.25, tree_settings: { opportunity: 300 } }, row({ ...AGE, interval: 500, basis: "operating" }));
  assert.deepEqual(pm.preventive, { policy: "age", interval: 500, basis: "operating", duration: 8, cost: 1200, opportunity: 300 });
  const pt = mergeTreeData({ duty: 0.25, tree_settings: { offset: 100 } },
    row({ ...AGE, task: "test", interval: 2000, basis: "operating", duration: 2, cost: 300 }));
  assert.deepEqual(pt.inspection, { interval: 2000, basis: "operating", duration: 2, cost: 300, offset: 100 });
  // At a shutdown the shut's dates rule: no basis.
  const shut = mergeTreeData({}, row({ ...AGE, interval: 500, basis: "operating", shutdown: "Annual" }));
  assert.equal(shut.preventive.basis, undefined);
  assert.equal(shut.preventive.interval, undefined);
});

test("links to the tree and the request's blocks", () => {
  assert.equal(treeTaskPath("p 1", { taskId: "t1" }), "/asset-register/explorer?arrange=positions&sel=p+1&tab=maintenance&mtask=t1");
  assert.match(treeTaskPath("p1", { add: true }), /addtask=p1/);
  const nodes = [{ id: "in", type: "input" }, { id: "a", type: "component", data: { label: "A", repair: { distribution_id: "x" }, preventive: {} } }];
  assert.deepEqual(treeGraph(nodes, "Hours"), { unit: "Hours", nodes: [{ id: "a", type: "component", data: { label: "A", repair: true } }] });
  // Editing a plan field doesn't change the key (no refetch); a label does.
  const edited = [nodes[0], { ...nodes[1], data: { ...nodes[1].data, duty: 0.5 } }];
  assert.equal(treeKey(edited, "Hours"), treeKey(nodes, "Hours"));
  assert.notEqual(treeKey([nodes[0], { ...nodes[1], data: { label: "B" } }], "Hours"), treeKey(nodes, "Hours"));
});

test("the block dialog shows the tree's task, as the plan and the Calculator use it", () => {
  // The diagram's own (stale) plan says nothing is planned; the position has an age replacement.
  const data = { label: "Pump A", preventive: undefined };
  const tree = row(AGE, { tasks: [{ id: "t1", name: "Replace the seal", used: true }] });
  const words = treeBlockPlan(data, tree, "hours");
  assert.doesNotMatch(words.summary, /Run to failure/);
  assert.match(words.summary, /^Replace at age every 4,383/);
  assert.equal(words.source, "From the tree: “Replace the seal” on Pump A");
  assert.equal(words.editLabel, "Edit in the tree");
  assert.match(words.editPath, /tab=maintenance/);
  assert.match(words.editPath, /mtask=t1/);
  // No tasks at the position: it runs to failure, whatever the diagram had drawn.
  const none = treeBlockPlan({ preventive: { policy: "age", interval: 9 } }, row(null, { tasks: [] }), "hours");
  assert.equal(none.summary, "Run to failure");
  assert.equal(none.source, "From the tree: no maintenance tasks on Pump A");
  assert.equal(none.editLabel, "Add a task in the tree");
});

test("restoration and a shutdown reach the block only when the server's plan carries them", () => {
  // The library can't take them yet: the plan has none, so the block is as new on its own interval.
  const now = mergeTreeData({ label: "A" }, row(AGE));
  assert.equal(now.preventive.restoration, undefined);
  // The next library: Kijima II, every 3rd a replacement, done at a shutdown.
  const next = mergeTreeData({ label: "A" }, row({
    ...AGE, restoration: { model: "kijima2", q: 0.3 }, replace_every: 3, replacement_cost: 0, shutdown: "Annual shut",
    older_than: 13149,
  }));
  assert.deepEqual(next.preventive.restoration, { model: "kijima2", q: 0.3 });
  assert.equal(next.preventive.replace_every, 3);
  assert.equal(next.preventive.replacement_cost, 0);
  assert.equal(next.preventive.shutdown, "Annual shut");
  assert.equal(next.preventive.older_than, 13149);
  assert.equal(next.preventive.interval, undefined); // the shut gives its calendar and time off-line
  assert.equal(next.preventive.duration, undefined);
});

test("blocks whose positions have gone are named", async () => {
  const { goneText } = await import("./rbdTreePlan.js");
  assert.equal(goneText([]), "");
  assert.match(goneText([{ id: "p1", label: "Pump 3" }], "Station"), /“Pump 3” stands for a position no longer inside Station/);
  assert.match(goneText([{ label: "A" }, { label: "B" }], "S"), /They're kept in the diagram/);
});

test("a tree-linked block's chips show the plan it's calculated with, not its own unused one (#1144)", async () => {
  const { calcDataById } = await import("./rbdTreePlan.js");
  // Seal: its own stored plan says replace every 4,690 running h; its position has no task, so it
  // runs to failure in every calculation (SYS-J21).
  const seal = { id: "seal", data: { label: "Seal", preventive: { policy: "age", interval: 4690, basis: "operating" } } };
  const pump = { id: "pump", data: { label: "Pump", preventive: { policy: "age", interval: 2000 } } };
  const nodes = [seal, pump];
  const calcNodes = applyTreePlan(nodes, { blocks: { seal: { position: { id: "p-seal" }, used: null, plan: null } } });
  const shown = calcDataById(nodes, calcNodes);
  assert.deepEqual(Object.keys(shown), ["seal"]);
  assert.equal(shown.seal.preventive, undefined); // run to failure, as calculated
  assert.equal(calcDataById(nodes, nodes).seal, undefined); // not tree-linked: as drawn
});
