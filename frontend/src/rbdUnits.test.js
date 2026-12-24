import { test } from "node:test";
import assert from "node:assert/strict";
import { addUnits, dropUnits, unitGroups, unitNames, unitsFixed, unitsInto } from "./rbdUnits.js";

const unit = (i, data = {}) => ({ id: `c${i}`, type: "component", position: { x: 260, y: 150 * (i - 1) },
  data: { label: `Unit ${i}`, model: { m: 1 }, repair: { r: 2 }, ...data } });
const look = { type: "smoothstep", markerEnd: { type: "arrowclosed" } };
const fleet = (count, over = {}) => {
  const units = Array.from({ length: count }, (_, i) => unit(i + 1, over[i + 1]));
  const mid = ((count - 1) * 150) / 2;
  return {
    nodes: [{ id: "input", type: "input", position: { x: 0, y: mid }, data: {} }, ...units,
      { id: "k9", type: "knode", position: { x: 540, y: mid }, data: { n: 2, k: count } },
      { id: "output", type: "output", position: { x: 820, y: mid }, data: {} }],
    edges: [...units.flatMap((u) => [{ ...look, id: `a${u.id}`, source: "input", target: u.id }, { ...look, id: `b${u.id}`, source: u.id, target: "k9" }]),
      { ...look, id: "out", source: "k9", target: "output" }],
    ccf_groups: [],
  };
};

test("identical units differ in nothing but their names, and are wired", () => {
  assert.deepEqual(unitGroups(fleet(4)).map((g) => g.ids), [["c1", "c2", "c3", "c4"]]);
  for (const own of [{ state: "failed" }, { position_id: "P4" }, { serial: "S4" }, { note: "Rebuilt" }, { repair: { r: 9 } }]) {
    assert.deepEqual(unitGroups(fleet(4, { 4: own })).map((g) => g.ids), [["c1", "c2", "c3"]], JSON.stringify(own));
  }
  // Drawn again elsewhere: one unit in two places.
  const twice = fleet(4);
  twice.nodes.push({ id: "c8", type: "component", position: { x: 0, y: 0 }, data: { repeat_of: "c4" } });
  assert.deepEqual(unitGroups(twice)[0].ids, ["c1", "c2", "c3"]);
  // Blank blocks not connected to anything yet are still to be told apart.
  assert.deepEqual(unitGroups({ ...fleet(4), edges: [] }), []);
  // A common cause over them all keeps them one group; over some of them, it splits it.
  assert.equal(unitGroups({ ...fleet(4), ccf_groups: [{ members: ["c1", "c2", "c3", "c4"], beta: 0.1 }] })[0].ids.length, 4);
  assert.deepEqual(unitGroups({ ...fleet(4), ccf_groups: [{ members: ["c1", "c2"], beta: 0.1 }] }).map((g) => g.ids), [["c1", "c2"], ["c3", "c4"]]);
  assert.equal(unitNames(["Unit 1", "Unit 2", "Unit 3"]), "Unit 1 to Unit 3");
});

test("a voting node is over units only when every branch is one, and the whole of them", () => {
  assert.deepEqual(unitsInto(fleet(4), "k9").labels, ["Unit 1", "Unit 2", "Unit 3", "Unit 4"]);
  assert.equal(unitsInto(fleet(4, { 4: { repair: { r: 9 } } }), "k9"), null);
  assert.equal(unitsInto(fleet(1), "k9"), null);
  // Alpha factors and MGL letters are for a group of one size.
  assert.equal(unitsInto({ ...fleet(3), ccf_groups: [{ members: ["c1", "c2", "c3"], alpha: [0.9, 0.06, 0.04], beta: 0.1 }] }, "k9"), null);
  assert.match(unitsFixed(["c1", "c2", "c3"], [{ members: ["c1", "c2", "c3"], mgl: [0.1, 0.5] }]), /for 3 units/);
  assert.equal(unitsFixed(["c1"], [{ members: ["c1"], beta: 0.1 }]), null);
});

test("more units are copies wired the same way, in the same common cause, still level with the vote", () => {
  const before = { ...fleet(4), ccf_groups: [{ id: "g", members: ["c1", "c2", "c3", "c4"], beta: 0.1 }] };
  const after = addUnits(before, ["c1", "c2", "c3", "c4"], ["c21", "c22"]);
  const [group] = unitGroups(after);
  assert.deepEqual(group, { ids: ["c1", "c2", "c3", "c4", "c21", "c22"], labels: ["Unit 1", "Unit 2", "Unit 3", "Unit 4", "Unit 5", "Unit 6"] });
  assert.deepEqual(after.ccf_groups[0].members, group.ids);
  assert.deepEqual(after.nodes.find((n) => n.id === "k9").data, { n: 2, k: 6 });
  assert.deepEqual(after.edges.filter((e) => e.source === "c22" || e.target === "c22").map((e) => [e.source, e.target, e.type]),
    [["input", "c22", "smoothstep"], ["c22", "k9", "smoothstep"]]);
  assert.equal(new Set(after.edges.map((e) => e.id)).size, after.edges.length);
  assert.deepEqual(group.ids.map((id) => after.nodes.find((n) => n.id === id).position.y), [-150, 0, 150, 300, 450, 600]);
  assert.deepEqual(before, { ...fleet(4), ccf_groups: before.ccf_groups }); // nothing changed in place
  // And back: the last ones out, with their wires and their places in the group.
  const back = dropUnits(after, group.ids, 4);
  assert.deepEqual(back, before);
  assert.deepEqual(dropUnits(before, ["c1", "c2", "c3", "c4"], 1).ccf_groups, []);
});

test("units with something above them stay where they are, and the new ones go below", () => {
  const g = fleet(3);
  g.nodes.push({ id: "c7", type: "component", position: { x: 260, y: -150 }, data: { label: "Bypass" } });
  const after = addUnits(g, ["c1", "c2", "c3"], ["c21"]);
  assert.equal(after.nodes.find((n) => n.id === "c1").position.y, 0);
  assert.equal(after.nodes.find((n) => n.id === "c21").position.y, 450);
});
