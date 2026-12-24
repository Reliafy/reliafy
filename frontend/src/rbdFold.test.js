import { test } from "node:test";
import assert from "node:assert/strict";
import { applyEdgeChanges, applyNodeChanges } from "reactflow";
import { asDrawn, boxMenu, boxSizes, fewerRefused, foldView, foldable, keepShown, lastShown, toBlockChanges, toLineChanges, unitsItems } from "./rbdFold.js";
import { buildMenu, menuProblems } from "./menuStandard.js";
import { rbdSaveSnapshot } from "./rbdSaveState.js";

const look = { type: "smoothstep" };
// In, ``count`` units in a column, a vote, Out: all level with the column's middle.
const fleet = (count, { need = count - 2, over = {} } = {}) => {
  const mid = ((count - 1) * 150) / 2;
  const units = Array.from({ length: count }, (_, i) => ({ id: `c${i + 1}`, type: "component", position: { x: 260, y: 150 * i },
    sourcePosition: "right", targetPosition: "left", data: { label: `Unit ${i + 1}`, model: { m: 1 }, repair: { r: 2 }, ...over[i + 1] } }));
  return {
    nodes: [{ id: "input", type: "input", position: { x: 0, y: mid }, data: {} }, ...units,
      { id: "k1", type: "knode", position: { x: 540, y: mid }, data: { n: need, k: count } },
      { id: "output", type: "output", position: { x: 820, y: mid }, data: {} }],
    edges: [...units.flatMap((u) => [{ ...look, id: `a-${u.id}`, source: "input", target: u.id }, { ...look, id: `b-${u.id}`, source: u.id, target: "k1" }]),
      { ...look, id: "out", source: "k1", target: "output" }],
    ccf_groups: [],
  };
};
const seen = (list) => list.filter((x) => !x.hidden);
const folded = (g, opts) => foldView(g, foldable(g), opts);
const deepFreeze = (o) => { Object.values(o).forEach((v) => v && typeof v === "object" && deepFreeze(v)); return Object.freeze(o); };

test("six or more units that are alike and wired alike can be one box; fewer, or different, can't", () => {
  assert.deepEqual(foldable(fleet(6)).map((g) => [g.id, g.ids.length]), [["units:c1", 6]]);
  assert.deepEqual(foldable(fleet(5)), []);
  for (const own of [{ state: "failed" }, { position_id: "P6" }, { repair: { r: 9 } }]) {
    assert.deepEqual(foldable(fleet(6, { over: { 6: own } })), [], JSON.stringify(own));
    assert.equal(foldable(fleet(7, { over: { 7: own } }))[0].ids.length, 6);
  }
  assert.deepEqual(foldable({ ...fleet(6), network: { source: "input", target: "output" } }), []);
  assert.deepEqual(foldable({ ...fleet(6), phases: [{ needs: ["c2"] }] }), []); // a phase names one of them
});

test("units being wired one at a time stay apart; a box whose lines go stays a box", () => {
  const g = fleet(8);
  const upTo = (n) => ({ ...g, edges: g.edges.filter((e) => e.target !== "k1" && Number(e.target.slice(1)) <= n) });
  assert.deepEqual(foldable(upTo(6)), []); // six fed, two still to go
  assert.equal(foldable(upTo(8))[0].ids.length, 8);
  assert.deepEqual(foldable({ ...g, edges: [] }), []);
  assert.equal(foldable({ ...g, edges: [] }, new Set(units(g)))[0].ids.length, 8);
  // A loose copy of one is on its own, and the box as it was.
  const copy = { ...g, nodes: [...g.nodes, { ...g.nodes[1], id: "c40" }] };
  assert.deepEqual(foldable(copy, new Set(units(g)))[0].ids, units(g));
});

test("the box is drawn in the middle of its units, with one line each side; the diagram isn't touched", () => {
  const g = deepFreeze(fleet(32, { need: 28 }));
  const view = folded(g);
  assert.deepEqual(seen(view.nodes).map((n) => [n.id, n.type, n.position.x, n.position.y]), [
    ["input", "input", 0, 2325], ["units:c1", "units", 260, 2325], ["k1", "knode", 540, 2325], ["output", "output", 820, 2325]]);
  const box = view.nodes.find((n) => n.type === "units");
  assert.equal(box.data.label, "Unit 1 to Unit 32");
  assert.deepEqual(box.data.units, { first: "c1", count: 32 });
  assert.deepEqual(box.data.repair, { r: 2 });
  assert.deepEqual(seen(view.edges).map((e) => [e.source, e.target]), [["input", "units:c1"], ["units:c1", "k1"], ["k1", "output"]]);
  // The vote counts its lines as it did.
  assert.equal(view.edges.filter((e) => e.target === "k1").length, 32);
  // Taller than a block once it's measured: up by half the rest, so its lines stay straight.
  assert.equal(folded(g, { sizes: { "units:c1": { width: 171, height: 115 } } }).boxes.get("units:c1").position.y, 2315);
  // Nothing to fold: the same lists.
  const few = fleet(3);
  assert.equal(folded(few).nodes, few.nodes);
  assert.equal(folded(few).edges, few.edges);
});

test("a column that hangs from its line is drawn on the line, and one moved off it in its own middle", () => {
  const g = fleet(8);
  const at = (y) => ({ ...g, nodes: g.nodes.map((n) => (n.type === "component" ? n : { ...n, position: { ...n.position, y } })) });
  const y = (graph) => folded(graph).boxes.get("units:c1").position.y;
  assert.deepEqual([0, 10, 1050, 525, 560].map((v) => y(at(v))), [0, 10, 1050, 525, 525]);
  assert.equal(y(at(-400)), 525);
  assert.equal(y(at(250)), 525);
});

test("a box whose middle is taken goes to the nearest unit's place, and stays put through a drag", () => {
  const g = fleet(7);
  g.nodes.push({ id: "c50", type: "component", position: { x: 300, y: 450 }, data: { label: "Bypass" } });
  const view = folded(g);
  assert.deepEqual(view.boxes.get("units:c1").position, { x: 260, y: 300 });
  const held = new Map([["units:c1", view.boxes.get("units:c1").from]]);
  const away = { ...g, nodes: g.nodes.map((n) => (n.id === "c50" ? { ...n, position: { x: 900, y: 0 } } : n)) };
  assert.deepEqual(folded(away, { held }).boxes.get("units:c1").position, { x: 260, y: 300 });
  assert.deepEqual(folded(away).boxes.get("units:c1").position, { x: 260, y: 450 });
});

// What React Flow says when each unit is on the canvas, against what the box's own changes become.
const after = (g, nodeChanges, edgeChanges) => ({ ...g, nodes: applyNodeChanges(nodeChanges, g.nodes), edges: applyEdgeChanges(edgeChanges, g.edges) });
const units = (g) => g.nodes.filter((n) => n.type === "component").map((n) => n.id);

test("moving, picking and deleting the box saves what doing it to every unit does", () => {
  const g = deepFreeze(fleet(8));
  const view = folded(g);
  const at = view.boxes.get("units:c1").position;
  const moved = { x: at.x + 40, y: at.y - 30 };
  const unfold = (nodeChanges, edgeChanges = []) => after(g, toBlockChanges(nodeChanges, view, g.nodes), toLineChanges(edgeChanges, view));

  const drag = unfold([{ id: "units:c1", type: "position", position: moved, positionAbsolute: moved, dragging: true }]);
  const each = after(g, units(g).map((id) => {
    const p = g.nodes.find((n) => n.id === id).position;
    const position = { x: p.x + 40, y: p.y - 30 };
    return { id, type: "position", position, positionAbsolute: position, dragging: true };
  }), []);
  assert.deepEqual(drag, each);
  // The box is where it was let go.
  assert.deepEqual(folded(drag).boxes.get("units:c1").position, moved);
  const dropped = after(drag, toBlockChanges([{ id: "units:c1", type: "position", dragging: false }], folded(drag), drag.nodes), []);
  assert.ok(dropped.nodes.every((n) => !n.dragging));

  const picked = unfold([{ id: "units:c1", type: "select", selected: true }], [{ id: "b-c1", type: "select", selected: true }]);
  assert.deepEqual(picked, after(g, units(g).map((id) => ({ id, type: "select", selected: true })),
    units(g).map((id) => ({ id: `b-${id}`, type: "select", selected: true }))));
  assert.equal(folded(picked).nodes.find((n) => n.type === "units").selected, true);
  assert.equal(rbdSaveSnapshot(picked), rbdSaveSnapshot(g));

  const gone = unfold([{ id: "units:c1", type: "remove" }], [{ id: "a-c1", type: "remove" }, { id: "b-c1", type: "remove" }]);
  assert.deepEqual(gone.nodes.map((n) => n.id), ["input", "k1", "output"]);
  assert.deepEqual(gone.edges.map((e) => e.id), ["out"]);

  // Its size is the box's own, never the first unit's.
  const measured = [{ id: "units:c1", type: "dimensions", dimensions: { width: 171, height: 110 } }, { id: "k1", type: "select", selected: true }];
  assert.deepEqual(toBlockChanges(measured, view, g.nodes), [measured[1]]);
  assert.deepEqual(boxSizes(measured, view), { "units:c1": { width: 171, height: 110 } });
});

test("a vote deleted beside the box takes every line into it, once", () => {
  const g = fleet(6);
  const view = folded(g);
  const changes = view.edges.filter((e) => e.target === "k1" || e.source === "k1").map((e) => ({ id: e.id, type: "remove" }));
  const out = toLineChanges(changes, view);
  assert.deepEqual(out.map((c) => c.id).sort(), ["b-c1", "b-c2", "b-c3", "b-c4", "b-c5", "b-c6", "out"]);
});

test("a list of blocks names the box once", () => {
  const view = folded(fleet(6));
  assert.deepEqual(asDrawn([{ id: "k1", label: "4oo6" }, { id: "c2", label: "Unit 2" }, { id: "c1", label: "Unit 1" }], view),
    [{ id: "k1", label: "4oo6" }, { id: "units:c1", label: "Unit 1 to Unit 6" }]);
});

test("the box's menu acts on all of its units, and says why one can't come out", () => {
  const did = [];
  const acts = { editTogether: (ids) => did.push(["edit", ids.length]), setCount: (b, n) => did.push(["count", n]),
    showAll: (list) => did.push(["show", list.length]), remove: (ids) => did.push(["remove", ids.length]) };
  const g = fleet(32, { need: 28 });
  const menu = buildMenu(boxMenu(folded(g).boxes.get("units:c1"), g, acts));
  assert.deepEqual(menu.filter((i) => i.label).map((i) => i.label), ["Edit all 32 like it together",
    "Copy of it beside it (one more into the vote: 28 of 33)", "One fewer (28 of 31)", "Show all 32", "Delete…"]);
  assert.deepEqual(menuProblems(menu), []);
  for (const it of menu) it.onSelect?.();
  assert.deepEqual(did, [["edit", 32], ["count", 33], ["count", 31], ["show", 1], ["remove", 32]]);
  assert.equal(fewerRefused(g, ["c1"]), null);
  assert.match(fewerRefused(fleet(8, { need: 8 }), ["c1"]), /needs all 8/);
  const alpha = { ...fleet(6), ccf_groups: [{ members: units(fleet(6)), beta: 0.1, alpha: [0.9, 0.05, 0.02, 0.01, 0.01, 0.01] }] };
  const greyed = buildMenu(boxMenu(folded(alpha).boxes.get("units:c1"), alpha, acts)).filter((i) => i.disabled);
  assert.deepEqual(greyed.map((i) => i.id), ["units-more", "units-fewer"]);
  assert.deepEqual(menuProblems(greyed), []);
});

test("the canvas offers to show them all, and to show them as one again", () => {
  const g = foldable(fleet(32));
  const acts = { showAll: () => {}, showAsOne: () => {} };
  assert.deepEqual(unitsItems(g, [], acts).map((i) => i.label), ["Show all 32"]);
  assert.deepEqual(unitsItems([], g, acts).map((i) => i.label), ["Show the 32 as one"]);
  assert.deepEqual(unitsItems([...g, ...g], [], acts).map((i) => i.label), ["Show every identical unit"]);
  assert.deepEqual(unitsItems([], [], acts), []);
});

test("the choice is kept by diagram, for the newest twenty", () => {
  const kept = new Map();
  const store = { getItem: (k) => kept.get(k) ?? null, setItem: (k, v) => kept.set(k, v) };
  keepShown("d1", ["c1", "c2"], store);
  assert.deepEqual(lastShown("d1", store), ["c1", "c2"]);
  assert.deepEqual(lastShown("d2", store), []);
  keepShown("d1", [], store);
  assert.deepEqual(lastShown("d1", store), []);
  for (let i = 0; i < 25; i += 1) keepShown(`e${i}`, ["c1"], store);
  assert.deepEqual([lastShown("e4", store), lastShown("e5", store)], [[], ["c1"]]);
  keepShown(null, ["c1"], store);
  assert.doesNotThrow(() => keepShown("d1", ["c1"], { getItem: () => "x", setItem: () => { throw new Error("full"); } }));
});
