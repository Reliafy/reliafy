// A column of identical units ("28 of 32 trains") drawn as one box on the builder's canvas. This is only
// how the diagram is drawn: the graph that's saved, checked and calculated keeps a block for each unit,
// and what's done to the box is done to every one of them. foldView gives what to draw; toBlockChanges and
// toLineChanges turn what React Flow says happened to the box and its lines into what happened to the blocks
// and lines it stands for, the same as if each had been on the canvas.
import { formatCount } from "./format.js";
import { STEP_Y, boxOf, copyBesideLabel, overlap, voteFedBy } from "./rbdBuilderOps.js";
import { own, unitGroups, unitNames, unitsFixed } from "./rbdUnits.js";

// Fewer than this read well as they are.
export const FOLD_FROM = 6;

// The groups that can be drawn as one: [{ id, ids, labels }], ``id`` the box's own (never a block's, so
// nothing done to the box can land on one block by mistake). Not while others like them have fewer lines:
// they're being wired one at a time. ``already``: the blocks drawn as one now, which stay so when their lines
// go. Never in a network, where a block's place says which line it's on.
export function foldable(graph, already = new Set()) {
  if (graph.network) return [];
  const lines = new Map();
  for (const id of graph.edges.flatMap((e) => [e.source, e.target])) lines.set(id, (lines.get(id) || 0) + 1);
  const fewest = new Map(); // the settings -> the fewest lines on a block with them
  const settings = new Map(graph.nodes.filter((n) => n.type === "component").map((n) => [n.id, own(n.data)]));
  for (const [id, key] of settings) fewest.set(key, Math.min(fewest.get(key) ?? Infinity, lines.get(id) || 0));
  const wired = (ids) => ids.some((id) => already.has(id)) || fewest.get(settings.get(ids[0])) === (lines.get(ids[0]) || 0);
  const nested = new Set(graph.nodes.filter((n) => n.parentId ?? n.parentNode).map((n) => n.id));
  return unitGroups(graph, already)
    .filter(({ ids }) => ids.length >= FOLD_FROM && !nested.has(ids[0]) && wired(ids))
    .map((g) => ({ ...g, id: `units:${g.ids[0]}` }));
}

// How far down a box goes: the middle of its units, as a column is centred on its line, and a box moved by hand
// is there again when the diagram is next opened. A column that hangs from its line, or stands on it (copies
// added one below the last), is drawn on the line. ``ends``: how far down the blocks it's joined to are.
function levelOf(ys, ends) {
  const [top, foot] = [Math.min(...ys), Math.max(...ys)];
  const near = (y) => ends.find((e) => Math.abs(e - y) <= STEP_Y / 2);
  const middle = (top + foot) / 2;
  return near(middle) != null ? middle : near(top) ?? near(foot) ?? middle;
}

// Where each box goes. With another block there, the nearest unit's own place. ``held``: a box's place from its
// first unit, for one moved by hand or while something is dragged. A box taller than a block (``sizes``) goes
// up by half the rest, so its lines stay straight.
function spotsOf(groups, nodes, edges, held, sizes) {
  const at = new Map(nodes.map((n) => [n.id, n.position]));
  const inside = new Set(groups.flatMap((g) => g.ids));
  const taken = nodes.filter((n) => !inside.has(n.id)).map(boxOf);
  const joined = (id) => edges.flatMap((e) => (e.source === id ? [e.target] : e.target === id ? [e.source] : []));
  return new Map(groups.map((g) => {
    const units = g.ids.map((id) => at.get(id));
    const from = held?.get(g.id);
    let spot = from ? { x: units[0].x + from.x, y: units[0].y + from.y }
      : { x: levelOf(units.map((p) => p.x), []), y: levelOf(units.map((p) => p.y), joined(g.ids[0]).flatMap((id) => at.get(id)?.y ?? [])) };
    const free = (p) => !taken.some((b) => overlap(boxOf({ position: p }), b));
    if (!from && !free(spot)) {
      const far = (p) => Math.hypot(p.x - spot.x, p.y - spot.y);
      spot = [...units].sort((a, b) => far(a) - far(b)).find(free) || spot;
    }
    taken.push(boxOf({ position: spot }));
    const plain = boxOf({ position: spot }).h;
    return [g.id, { x: spot.x, y: from ? spot.y : spot.y - ((sizes[g.id]?.height ?? plain) - plain) / 2 }];
  }));
}

// What to draw: { nodes, edges, boxes, lines }. A box stands in for its units and one line for all those
// between it and another block; the blocks and lines they stand for stay in the list, hidden, so a vote still
// counts its inputs. ``boxes``: box id -> { id, ids, labels, position, from }; ``lines``: a drawn line's id -> the
// ids of the lines it stands for. ``sizes``: each box's own size, as measured.
export function foldView({ nodes, edges }, groups, { sizes = {}, held = null } = {}) {
  if (!groups.length) return { nodes, edges, boxes: new Map(), lines: new Map() };
  const byId = new Map(nodes.map((n) => [n.id, n]));
  const spots = spotsOf(groups, nodes, edges, held, sizes);
  const boxOfUnit = new Map(groups.flatMap((g) => g.ids.map((id) => [id, g])));
  const boxes = new Map(groups.map((g) => {
    const position = spots.get(g.id);
    const first = byId.get(g.ids[0]).position;
    return [g.id, { ...g, position, from: { x: position.x - first.x, y: position.y - first.y } }];
  }));
  const drawn = nodes.flatMap((n) => {
    const g = boxOfUnit.get(n.id);
    if (!g) return [n];
    const unit = { ...n, hidden: true, selected: false, dragging: false };
    if (n.id !== g.ids[0]) return [unit];
    return [{
      id: g.id, type: "units", position: spots.get(g.id), sourcePosition: n.sourcePosition, targetPosition: n.targetPosition,
      data: { ...n.data, label: unitNames(g.labels), units: { first: n.id, count: g.ids.length } },
      selected: g.ids.every((id) => byId.get(id).selected), dragging: !!n.dragging, ...sizes[g.id],
    }, unit];
  });
  const lines = new Map();
  const seen = new Map();
  const drawnEdges = edges.map((e) => {
    const source = boxOfUnit.get(e.source)?.id ?? e.source;
    const target = boxOfUnit.get(e.target)?.id ?? e.target;
    if (source === e.source && target === e.target) return e;
    const key = JSON.stringify([source, target]);
    if (seen.has(key)) {
      lines.get(seen.get(key)).push(e.id);
      return { ...e, hidden: true, selected: false };
    }
    seen.set(key, e.id);
    lines.set(e.id, [e.id]);
    return { ...e, source, target };
  });
  return { nodes: drawn, edges: drawnEdges, boxes, lines };
}

// React Flow's changes to what's drawn, as changes to the blocks: a box dragged moves its units by as
// much, one selected or removed takes them all. ``nodes``: the blocks now. A box's own size is left out.
export function toBlockChanges(changes, view, nodes) {
  if (!view.boxes.size) return changes;
  const at = new Map(nodes.map((n) => [n.id, n.position]));
  return changes.flatMap((c) => {
    const box = view.boxes.get(c.id);
    if (!box) return [c];
    if (c.type === "dimensions") return [];
    if (!c.position) return box.ids.map((id) => ({ ...c, id }));
    const by = { x: c.position.x - box.position.x, y: c.position.y - box.position.y };
    return box.ids.map((id) => {
      const position = { x: at.get(id).x + by.x, y: at.get(id).y + by.y };
      return { ...c, id, position, ...(c.positionAbsolute ? { positionAbsolute: position } : {}) };
    });
  });
}

// The same for lines: one selected or removed is every line it stands for.
export function toLineChanges(changes, view) {
  if (!view.lines.size) return changes;
  const done = new Set();
  return changes.flatMap((c) => (view.lines.get(c.id) || [c.id]).flatMap((id) => {
    if (id == null) return [c];
    const key = `${c.type} ${id}`;
    if (done.has(key)) return [];
    done.add(key);
    return [{ ...c, id }];
  }));
}

// The boxes' own sizes, from the same changes: { box id: { width, height } }.
export function boxSizes(changes, view) {
  return Object.fromEntries(changes.filter((c) => c.type === "dimensions" && c.dimensions && view.boxes.has(c.id))
    .map((c) => [c.id, { width: c.dimensions.width, height: c.dimensions.height }]));
}

// A list of blocks to pick from ([{ id, label }]) as it's drawn: a box once, in place of its units.
export function asDrawn(list, view) {
  const named = new Map([...view.boxes.values()].flatMap((b) => b.ids.map((id) => [id, { id: b.id, label: unitNames(b.labels) }])));
  const done = new Set();
  return list.flatMap((it) => {
    const got = named.get(it.id) || it;
    if (done.has(got.id)) return [];
    done.add(got.id);
    return [got];
  });
}

// Why one fewer can't come out, or null: a vote that needs every unit there is, or factors for this many.
export function fewerRefused({ nodes, edges, ccf_groups: ccf }, ids) {
  const fixed = unitsFixed(ids, ccf);
  if (fixed) return fixed;
  const into = new Set(edges.filter((e) => e.source === ids[0]).map((e) => e.target));
  const short = nodes.find((n) => n.type === "knode" && into.has(n.id) && Number(n.data?.n ?? 1) >= edges.filter((e) => e.target === n.id).length);
  return short ? `The vote needs all ${formatCount(Number(short.data?.n ?? 1))}: lower what it needs first.` : null;
}

// A box's menu, for buildMenu: what can be done to all of its units, and how to see them one by one.
export function boxMenu(box, graph, { editTogether, setCount, showAll, remove }) {
  const all = formatCount(box.ids.length);
  const vote = voteFedBy(graph.nodes, graph.edges, box.ids[0]);
  const off = (reason) => (reason ? { disabled: true, reason } : {});
  return {
    actions: [
      { id: "units-together", label: `Edit all ${all} like it together`, onSelect: () => editTogether(box.ids) },
      { id: "units-more", label: copyBesideLabel(vote), onSelect: () => setCount(box, box.ids.length + 1),
        title: "Another unit like them, with its own failures, wired the same way", ...off(unitsFixed(box.ids, graph.ccf_groups)) },
      { id: "units-fewer", label: vote ? `One fewer (${vote.need} of ${vote.of - 1})` : "One fewer", onSelect: () => setCount(box, box.ids.length - 1),
        title: `Takes out ${box.labels[box.labels.length - 1]}`, ...off(fewerRefused(graph, box.ids)) },
      { id: "units-show", label: `Show all ${all}`, onSelect: () => showAll([box]) },
    ],
    destroy: { id: "node-delete", kind: "delete", onSelect: () => remove(box.ids) },
  };
}

// The same choice for the whole canvas (its own menu, and ⋯): show the units drawn as one, and draw as one
// those that are shown. [{ id, label, onSelect }].
export function unitsItems(folded, shown, { showAll, showAsOne }) {
  const n = (groups) => formatCount(groups[0].ids.length);
  return [
    ...(folded.length ? [{ id: "units-show", label: folded.length === 1 ? `Show all ${n(folded)}` : "Show every identical unit", onSelect: () => showAll(folded) }] : []),
    ...(shown.length ? [{ id: "units-one", label: shown.length === 1 ? `Show the ${n(shown)} as one` : "Show identical units as one", onSelect: () => showAsOne(shown) }] : []),
  ];
}

// The blocks shown one by one, by diagram, kept for this browser tab. Never sent anywhere; the newest 20
// diagrams.
const KEY = "reliafy.rbd.units";
const MOST = 20;
const tab = () => { try { return globalThis.sessionStorage || null; } catch { return null; } };
const read = (store) => {
  try {
    const all = JSON.parse(store.getItem(KEY) || "[]");
    return Array.isArray(all) ? all : [];
  } catch { return []; }
};

export function keepShown(rbdId, ids, store = tab()) {
  if (!rbdId || !store) return;
  const id = String(rbdId);
  const rest = read(store).filter((e) => e?.id !== id);
  try { store.setItem(KEY, JSON.stringify((ids.length ? [{ id, ids }, ...rest] : rest).slice(0, MOST))); } catch { /* a private window: not kept */ }
}

export function lastShown(rbdId, store = tab()) {
  if (!rbdId || !store) return [];
  const ids = read(store).find((e) => e?.id === String(rbdId))?.ids;
  return Array.isArray(ids) ? ids : [];
}
