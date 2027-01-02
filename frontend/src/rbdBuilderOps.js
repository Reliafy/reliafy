// Pure helpers behind the RBD builder's toolbar and shortcuts (#299), kept
// out of the component so they can be tested on their own.
import { isRepeat } from "./rbdRepeats.js";
import { voteLabel } from "./rbdVotes.js";

// The order blocks were clicked in, from React Flow's selection changes:
// ``prev`` = {ids, ordered}, ``selected`` = the ids selected now. A block
// added on its own (a click, a shift-click) joins the end; several at once (a
// box select) leave no click order, until the selection is cleared.
export function trackSelection(prev, selected) {
  const now = new Set(selected);
  if (!now.size) return { ids: [], ordered: true };
  const kept = (prev?.ids || []).filter((id) => now.has(id));
  const added = selected.filter((id) => !kept.includes(id));
  return {
    ids: [...kept, ...added],
    ordered: (prev?.ordered ?? true) && added.length <= 1,
  };
}

// Consecutive links of a series chain, in the order given: a → b → c.
export function chainPairs(order) {
  const out = [];
  for (let i = 0; i + 1 < order.length; i += 1) out.push([order[i], order[i + 1]]);
  return out;
}

// The component blocks "Repaired instantly" applies to (a repeated block
// is its original's, so not one of them).
const instantBlocks = (nodes) => nodes.filter((n) => n.type === "component" && !n.data?.repeat_of);

// Whether every component block is repaired instantly (false with none).
export function allInstant(nodes) {
  const blocks = instantBlocks(nodes);
  return blocks.length > 0 && blocks.every((n) => !!n.data?.instant_repair);
}

// Every component block repaired instantly (on) or by its repair model (off):
// "Repaired instantly", set once for the whole diagram.
export function setInstantRepair(nodes, on) {
  return nodes.map((n) => {
    if (n.type !== "component" || n.data?.repeat_of) return n;
    const { instant_repair: _old, ...rest } = n.data || {};
    return { ...n, data: on ? { ...rest, instant_repair: true } : rest };
  });
}

// ---- Adding a block in place (#282) ----------------------------------------
//
// "+ Add block" wires a new block in for you: after a block (in series), on
// a connection (in series), or alongside a block or a line of blocks (in
// parallel). Each helper takes the canvas's {nodes, edges} and returns new
// ones; nothing here knows about React Flow beyond its node and edge shapes.
// Parallel branches merge into a junction (a 1-of-k gate), as the samples
// draw them: a voting gate downstream then still counts the pair as one vote.

// The steps the auto-layout uses between columns and rows.
export const STEP_X = 280;
export const STEP_Y = 150;
// A block's size before React Flow has measured it (a component's, as drawn).
const BLOCK = { w: 171, h: 95 };
const JUNCTION_W = 26;

// A clear spot for a block added unwired (Add block > Component on a diagram
// that already has blocks): the spot asked for, moved down a row at a time
// until it overlaps no block already there. A block dropped on top of
// another was hidden under it (the selected one draws above), so the add
// looked as if it had done nothing.
export function clearSpot(nodes, pos, size = BLOCK) {
  if (!pos) return pos;
  const gap = 12;
  const hits = (p) => nodes.some((n) => {
    const w = n.width ?? BLOCK.w;
    const h = n.height ?? BLOCK.h;
    const { x, y } = n.positionAbsolute ?? n.position ?? { x: 0, y: 0 };
    return p.x < x + w + gap && x < p.x + size.w + gap && p.y < y + h + gap && y < p.y + size.h + gap;
  });
  let p = pos;
  for (let i = 0; i < 50 && hits(p); i++) p = { x: p.x, y: p.y + size.h + gap * 2 };
  return p;
}
const PAD = 16;

const isEnd = (n) => n?.type === "input" || n?.type === "output";
const isGate = (n) => n?.type === "knode";
export const isJunction = (n) => isGate(n) && Number(n.data?.n ?? 1) === 1;
// The vote a block is one branch of: its only connection goes into a voting node that needs more than one.
// { id, need, of } (28 of 32), or null. Another unit like it is one more into that vote, not a second one
// beside it: a spare inverter makes 28 of 33, where the pair would leave 28 of 32.
export function voteFedBy(nodes, edges, id) {
  const outs = edges.filter((e) => e.source === id);
  const vote = outs.length === 1 ? nodes.find((n) => n.id === outs[0].target) : null;
  if (!isGate(vote) || isJunction(vote)) return null;
  return { id: vote.id, need: Number(vote.data.n), of: edges.filter((e) => e.target === vote.id).length };
}
export const copyBesideLabel = (vote) => (vote ? `Copy of it beside it (one more into the vote: ${vote.need} of ${vote.of + 1})`
  : "Copy of it beside it (a separate unit, in parallel)");

const sizeOf = (n) => ({
  w: n.width ?? (isJunction(n) ? JUNCTION_W : BLOCK.w),
  h: n.height ?? BLOCK.h,
});
export const boxOf = (n) => ({ ...n.position, ...sizeOf(n) });
export const overlap = (a, b) =>
  a.x < b.x + b.w + PAD && b.x < a.x + a.w + PAD && a.y < b.y + b.h + PAD && b.y < a.y + a.h + PAD;

// An edge id that isn't taken yet.
function edgeId(source, target, taken) {
  let id = `e-${source}-${target}`;
  for (let i = 2; taken.has(id); i += 1) id = `e-${source}-${target}-${i}`;
  taken.add(id);
  return id;
}

// A new edge, keeping the look (type, arrow) of the one it replaces.
export function link(like, source, target, taken) {
  const { id: _id, selected: _sel, source: _s, target: _t, sourceHandle: _sh, targetHandle: _th, ...look } = like || {};
  return { ...look, id: edgeId(source, target, taken), source, target };
}

// Whether the blocks ``ids`` sit on parallel paths: none of them feeds another, directly or further
// on (a repeat of a block counts as the block). A common-cause group couples redundant blocks, so
// it's offered only then: a supply and the pump it feeds are in series, and a shared cause between
// them changes nothing.
export function onParallelPaths(nodes, edges, ids) {
  if (!ids || ids.length < 2) return false;
  const unitOf = (id) => nodes.find((n) => n.id === id)?.data?.repeat_of || id;
  const drawn = (id) => [id, ...nodes.filter((n) => n.data?.repeat_of === id).map((n) => n.id)];
  return ids.every((a) => {
    const below = new Set([...downstreamOf(edges, drawn(a))].map(unitOf));
    return ids.every((b) => b === a || !below.has(b));
  });
}

// Every node reachable downstream of ``ids`` (not ``ids`` themselves).
export function downstreamOf(edges, ids) {
  const start = new Set(ids);
  const out = new Set();
  const stack = [...ids];
  while (stack.length) {
    const id = stack.pop();
    for (const e of edges) {
      if (e.source !== id || out.has(e.target) || start.has(e.target)) continue;
      out.add(e.target);
      stack.push(e.target);
    }
  }
  return out;
}

// Place ``node`` at ``pos`` without covering another block: first by moving
// the ``shift`` blocks (those downstream) right, then, if something is still
// in the way, by moving the new block down a row. The downstream blocks move
// right a step if the new block covers anything, and as many steps as it
// takes to keep each of them to the right of the new block, whatever row
// they're on: otherwise Output is left behind and the line to it loops back.
export function place(nodes, node, pos, shift = new Set()) {
  let moved = nodes;
  const others = () => moved.filter((n) => n.id !== node.id);
  const box = { ...pos, ...sizeOf(node) };
  if (shift.size) {
    const behind = moved.filter((n) => shift.has(n.id) && n.id !== node.id)
      .map((n) => box.x + box.w + PAD - n.position.x);
    const steps = Math.max(
      others().some((n) => overlap(box, boxOf(n))) ? 1 : 0,
      ...behind.map((d) => Math.ceil(d / STEP_X)),
    );
    if (steps > 0) {
      const dx = steps * STEP_X;
      moved = moved.map((n) => (shift.has(n.id) ? { ...n, position: { x: n.position.x + dx, y: n.position.y } } : n));
    }
  }
  for (let i = 0; i < 40 && others().some((n) => overlap(box, boxOf(n))); i += 1) box.y += STEP_Y;
  return { nodes: moved, position: { x: box.x, y: box.y } };
}

const selectOnly = (nodes, id) => nodes.map((n) => (n.selected === (n.id === id) ? n : { ...n, selected: n.id === id }));
const unselectEdges = (edges) => edges.map((e) => (e.selected ? { ...e, selected: false } : e));

// The selected blocks as one series line, in order: ``{ok: true, order}``,
// or ``{ok: false, reason}``. A line is joined one after another, with no
// branch leaving or joining it part-way.
export function chainOf(nodes, edges, ids) {
  const sel = new Set(ids);
  const byId = new Map(nodes.map((n) => [n.id, n]));
  if (ids.some((id) => isEnd(byId.get(id))))
    return { ok: false, reason: "Input and Output are the diagram's ends; select only blocks between them." };
  if (ids.length < 2) return { ok: false, reason: "Select two or more blocks joined one after another." };
  const notALine = "The selected blocks aren't one line in series: select blocks joined one after another, with no branch in between.";
  const next = new Map();
  const prev = new Map();
  for (const e of edges) {
    if (!sel.has(e.source) || !sel.has(e.target) || e.source === e.target) continue;
    if (next.has(e.source) || prev.has(e.target)) return { ok: false, reason: notALine };
    next.set(e.source, e.target);
    prev.set(e.target, e.source);
  }
  const starts = ids.filter((id) => !prev.has(id));
  if (starts.length !== 1) return { ok: false, reason: notALine };
  const order = [starts[0]];
  while (next.has(order[order.length - 1]) && order.length <= ids.length) order.push(next.get(order[order.length - 1]));
  if (order.length !== ids.length) return { ok: false, reason: notALine };
  // No branch leaves or joins the line part-way.
  for (let i = 0; i + 1 < order.length; i += 1) {
    const outs = edges.filter((e) => e.source === order[i]).length;
    const ins = edges.filter((e) => e.target === order[i + 1]).length;
    if (outs !== 1 || ins !== 1) return { ok: false, reason: notALine };
  }
  return { ok: true, order };
}

// What "+ Add block" can do in place for the current selection: the items
// to show, each {key, label, reason} (``reason`` set when it can't apply,
// as the item's title), and the blocks or connection they act on. Null when
// nothing is selected. A network has no junctions, so its parallel adds
// share the block's connections instead (see insertAlongside).
// ``repeats``: whether the diagram takes repeated blocks (a non-repairable one, not a network).
export function inPlaceItems(nodes, edges, { repeats = true } = {}) {
  const picked = nodes.filter((n) => n.selected);
  if (!picked.length) {
    const lines = edges.filter((e) => e.selected);
    if (!lines.length) return null;
    return {
      edge: lines.length === 1 ? lines[0].id : null,
      items: [{
        key: "split", label: "Insert on this line (in series)",
        reason: lines.length === 1 ? null : "Select one connection to insert a block on it.",
      }],
    };
  }
  if (picked.length === 1) {
    const n = picked[0];
    const end = isEnd(n) ? "Input and Output are the diagram's ends; select a block between them." : null;
    const beside = end || (isGate(n) ? "Junctions and voting nodes never fail, so there's nothing to put beside one." : null);
    return {
      ids: [n.id],
      name: blockName(n),
      // Series and parallel side by side, worded alike (#898): a different block beside it is as
      // easy to find as one after it; a copy (another of the same) is the third choice. The copy is
      // a separate unit that fails on its own, and says so; the same unit drawn again elsewhere
      // (one supply feeding two trains) is a repeat, offered right after it so the two are never
      // confused (a shared part copied is counted twice and the system looks too reliable).
      items: [
        { key: "after", label: "New block after it (in series)", reason: end },
        { key: "beside", label: "New block beside it (in parallel)", reason: beside },
        { key: "alongside", label: copyBesideLabel(voteFedBy(nodes, edges, n.id)), reason: beside,
          title: "Another unit like it, with its own failures: a second lamp, say, where one lights the room" },
        { key: "repeat", label: "Repeat it elsewhere (the same unit)",
          reason: end || (n.type !== "component" ? "Only a component can be repeated."
            : !repeats ? "A repairable or network diagram can't draw one unit twice: each block is its own unit." : null),
          title: "The same unit drawn again, e.g. one power supply feeding two trains: it works or fails in every place at once" },
      ],
    };
  }
  const chain = chainOf(nodes, edges, picked.map((n) => n.id));
  return {
    ids: chain.ok ? chain.order : picked.map((n) => n.id),
    name: `the ${picked.length} selected blocks`,
    items: [{ key: "bypass", label: "New block beside them (in parallel)", reason: chain.ok ? null : chain.reason }],
  };
}

// The selected blocks a new voting node or junction gathers (#898): two or more, none of them Input
// or Output. Their ids, or null.
export function gatherable(nodes) {
  const picked = nodes.filter((n) => n.selected && !isEnd(n));
  return picked.length >= 2 ? picked.map((n) => n.id) : null;
}

// A new voting node or junction (``gate``) with the blocks ``ids`` wired into it, each a branch:
// "three transmitters into a 2 of 3 vote". Blocks joined one after another (the way + Add block
// lays them, in series) become side-by-side branches: each is fed by what fed the first, and the
// gate feeds what the last fed. Blocks that aren't one line keep what feeds them (one fed by
// nothing takes what feeds the others; lines between them go, as they're now branches), and their
// lines out go to the gate, which feeds where they went. The gate counts its inputs (``k``).
// ``{nodes, edges, how: "branches", count}`` or null for fewer than two blocks.
export function gatherInto({ nodes, edges }, ids, gate) {
  const byId = new Map(nodes.map((n) => [n.id, n]));
  const picked = ids.map((id) => byId.get(id)).filter((n) => n && !isEnd(n) && n.id !== gate.id);
  if (picked.length < 2) return null;
  const sel = new Set(picked.map((n) => n.id));
  const taken = new Set(edges.map((e) => e.id));
  const chain = chainOf(nodes, edges, picked.map((n) => n.id));
  const order = chain.ok ? chain.order : picked.map((n) => n.id);
  const ins = chain.ok ? edges.filter((e) => e.target === order[0])
    : edges.filter((e) => sel.has(e.target) && !sel.has(e.source));
  const outs = chain.ok ? edges.filter((e) => e.source === order[order.length - 1])
    : edges.filter((e) => sel.has(e.source) && !sel.has(e.target));
  const like = outs[0] || ins[0] || edges[0] || {};
  const kept = edges.filter((e) => !sel.has(e.source) && !(chain.ok && sel.has(e.target)));
  const feeds = [...new Map(ins.map((e) => [e.source, e])).values()];
  // Each branch keeps what feeds it from outside the selection (kept, below); one fed by nothing
  // else (every branch of a line) takes what fed the others.
  const fed = order.filter((id) => chain.ok || !ins.some((e) => e.target === id))
    .flatMap((id) => feeds.map((e) => link(e, e.source, id, taken)));
  const onward = [...new Map(outs.map((e) => [e.target, e])).values()].filter((e) => e.target !== gate.id);

  // Lay the branches out as a column where the line started, the gate a column to their right.
  let laid = nodes;
  if (chain.ok) {
    const first = byId.get(order[0]);
    const top = first.position.y - ((order.length - 1) * STEP_Y) / 2;
    laid = laid.filter((n) => !sel.has(n.id));
    order.forEach((id, i) => {
      const n = byId.get(id);
      const spot = place(laid, n, { x: first.position.x, y: top + i * STEP_Y });
      laid = [...spot.nodes, { ...n, position: spot.position }];
    });
  }
  const branches = laid.filter((n) => sel.has(n.id));
  const right = Math.max(...branches.map((n) => n.position.x + sizeOf(n).w));
  const mid = branches.reduce((t, n) => t + n.position.y + sizeOf(n).h / 2, 0) / branches.length;
  const g = { ...gate, data: { ...gate.data, k: order.length } };
  const spot = place(laid, g, { x: right + (STEP_X - BLOCK.w) / 2, y: mid - sizeOf(g).h / 2 },
    new Set([...onward.map((e) => e.target), ...downstreamOf(edges, onward.map((e) => e.target))].filter((id) => !sel.has(id))));
  let outNodes = [...spot.nodes, { ...g, position: spot.position }];
  let outEdges = [
    ...kept,
    ...fed,
    ...order.map((id) => link(like, id, g.id, taken)),
    ...onward.map((e) => link(e, g.id, e.target, taken)),
  ];
  // A junction the branches fed (the one "Copy of it beside it" adds after a pair) is left with the
  // gate as its only input: a 1 of 1 that does nothing. The gate takes its place and its lines on.
  for (const e of onward) {
    const j = byId.get(e.target);
    if (!j || j.type !== "knode" || Number(j.data?.n ?? 1) > 1) continue;
    const into = outEdges.filter((x) => x.target === j.id);
    if (into.length !== 1 || into[0].source !== g.id) continue;
    const on = outEdges.filter((x) => x.source === j.id);
    outEdges = [...outEdges.filter((x) => x.source !== j.id && x.target !== j.id),
      ...on.filter((x) => !outEdges.some((y) => y.source === g.id && y.target === x.target))
        .map((x) => link(x, g.id, x.target, taken))];
    outNodes = outNodes.filter((n) => n.id !== j.id);
  }
  return { nodes: selectOnly(outNodes, g.id), edges: unselectEdges(outEdges), how: "branches", count: order.length };
}

// "Standby group" with two or more ordinary components selected: one standby block takes their
// place, the first as the duty unit and the rest as its spares, each with its own life (and, on a
// repairable diagram, the first's repair). It's fed by what fed them and feeds where they went, as a
// junction or vote over them would (gatherInto), and a junction they merged into is folded into it.
// ``{nodes, edges, how: "wrapped", count, units: [labels]}``, or null when fewer than two are
// selected or any isn't a plain component (a repeat, a gate, a structure block).
export function wrapInStandby({ nodes, edges }, ids, block, { repairable = false } = {}) {
  const byId = new Map(nodes.map((n) => [n.id, n]));
  const picked = (ids || []).map((id) => byId.get(id)).filter(Boolean);
  if (picked.length < 2 || picked.some((n) => n.type !== "component" || n.data?.repeat_of)) return null;
  const gathered = gatherInto({ nodes, edges }, picked.map((n) => n.id), block);
  if (!gathered) return null;
  const sel = new Set(picked.map((n) => n.id));
  const taken = new Set(gathered.edges.map((e) => e.id));
  // Each unit's feeds now feed the standby block; the lines from the units into it go with them.
  const into = gathered.edges.filter((e) => sel.has(e.target) && !sel.has(e.source));
  const feeds = [...new Map(into.map((e) => [e.source, e])).values()].map((e) => link(e, e.source, block.id, taken));
  const kept = gathered.edges.filter((e) => !sel.has(e.source) && !sel.has(e.target));
  const [duty, ...spares] = picked;
  const models = picked.map((n) => n.data?.model ?? null);
  const same = models.every((m) => JSON.stringify(m) === JSON.stringify(models[0]));
  const placed = gathered.nodes.find((n) => n.id === block.id);
  const { k: _k, ...data } = placed.data || {};
  Object.assign(data, {
    label: picked.length <= 3 ? picked.map((n) => n.data?.label || n.id).join(" / ") : data.label,
    model: models[0],
    spares: spares.length,
  });
  if (!same && !repairable) data.spareModels = spares.map((n) => n.data?.model ?? null);
  if (repairable && duty.data?.repair) data.repair = duty.data.repair;
  // It stands where the units stood (their column is free now).
  const x = Math.min(...gathered.nodes.filter((n) => sel.has(n.id)).map((n) => n.position.x));
  const outNodes = gathered.nodes.filter((n) => !sel.has(n.id))
    .map((n) => (n.id === block.id ? { ...n, data, position: { ...n.position, x } } : n));
  return {
    nodes: outNodes,
    edges: [...kept, ...feeds],
    how: "wrapped",
    count: picked.length,
    units: picked.map((n) => n.data?.label || n.id),
    differ: !same,
  };
}

// Series, after ``id``: the new block takes over everything ``id`` fed, and
// ``id`` feeds it. It goes a column to the right; the blocks downstream move
// right a column only if they're in the way.
export function insertAfter({ nodes, edges }, id, block) {
  const s = nodes.find((n) => n.id === id);
  if (!s || s.type === "output") return { nodes, edges };
  const taken = new Set(edges.map((e) => e.id));
  const outs = edges.filter((e) => e.source === id);
  const kept = edges.filter((e) => e.source !== id);
  const moved = outs.map((e) => link(e, block.id, e.target, taken));
  const sz = sizeOf(block);
  const pos = { x: s.position.x + STEP_X, y: s.position.y + (sizeOf(s).h - sz.h) / 2 };
  const placed = place(nodes, block, pos, downstreamOf(edges, [id]));
  return {
    nodes: selectOnly([...placed.nodes, { ...block, position: placed.position }], block.id),
    edges: unselectEdges([...kept, link(outs[0], id, block.id, taken), ...moved]),
  };
}

// Series, on a connection: the new block splits it.
export function insertOnEdge({ nodes, edges }, edgeIdToSplit, block) {
  const e = edges.find((x) => x.id === edgeIdToSplit);
  if (!e) return { nodes, edges };
  const u = nodes.find((n) => n.id === e.source);
  const v = nodes.find((n) => n.id === e.target);
  if (!u || !v) return { nodes, edges };
  const taken = new Set(edges.map((x) => x.id));
  const sz = sizeOf(block);
  const midY = (u.position.y + sizeOf(u).h / 2 + v.position.y + sizeOf(v).h / 2) / 2 - sz.h / 2;
  const gap = v.position.x - u.position.x;
  const x = gap >= 2 * STEP_X ? u.position.x + gap / 2 : u.position.x + STEP_X;
  const shift = new Set([v.id, ...downstreamOf(edges, [v.id])]);
  shift.delete(u.id);
  const placed = place(nodes, block, { x, y: midY }, shift);
  return {
    nodes: selectOnly([...placed.nodes, { ...block, position: placed.position }], block.id),
    edges: unselectEdges([
      ...edges.filter((x2) => x2.id !== e.id),
      link(e, u.id, block.id, taken),
      link(e, block.id, v.id, taken),
    ]),
  };
}

// The first block on a new diagram (only Input and Output, nothing joined):
// it goes between them, wired Input → block → Output, as if inserted on a
// line from one to the other. Null when the diagram already has anything
// else, so the block is added unwired where asked.
export function insertFirst({ nodes, edges }, block, look = {}) {
  if (edges.length) return null;
  const input = nodes.find((n) => n.type === "input");
  const output = nodes.find((n) => n.type === "output");
  if (!input || !output || nodes.some((n) => !isEnd(n))) return null;
  const line = { ...look, id: `e-${input.id}-${output.id}`, source: input.id, target: output.id };
  const out = insertOnEdge({ nodes, edges: [line] }, line.id, block);
  return out.edges.length === 2 ? out : null;
}

// Where "+ Add block" wires a new block of any kind (a component, a standby
// group, a voting block, a junction, a sub-system…), the same way for each:
// after the one selected block, or on the one selected connection (in
// series); on a new diagram, between Input and Output; with nothing or
// several blocks selected, last in series, on the one line into Output. ``{nodes, edges,
// how}`` with ``how`` one of "after", "split", "first", "last"; null when
// none applies (several lines into Output, say), so the block is added
// unwired where asked.
export function wireNewBlock({ nodes, edges }, block, look = {}) {
  const styled = (out) => ({ ...out, edges: out.edges.map((e) => (e.type ? e : { ...look, ...e })) });
  // A voting node or junction added with two or more blocks selected gathers them as its branches.
  const branches = isGate(block) ? gatherable(nodes) : null;
  if (branches) {
    const out = gatherInto({ nodes, edges }, branches, block);
    if (out) return { ...styled(out), target: branches };
  }
  const choice = inPlaceItems(nodes, edges);
  if (choice) {
    const has = (key) => choice.items.some((i) => i.key === key && !i.reason);
    if (has("split") && choice.edge) return { ...styled(insertOnEdge({ nodes, edges }, choice.edge, block)), how: "split", target: choice.edge };
    if (has("after")) return { ...styled(insertAfter({ nodes, edges }, choice.ids[0], block)), how: "after", target: choice.ids[0] };
  }
  const first = insertFirst({ nodes, edges }, block, look);
  if (first) return { ...first, how: "first" };
  const output = nodes.find((n) => n.type === "output");
  const intoOut = output ? edges.filter((e) => e.target === output.id) : [];
  // Several blocks selected (a pair just drawn side by side) say no one place, so the end of the line
  // it is: left unwired, the block sat behind them.
  if (intoOut.length === 1 && nodes.filter((n) => n.selected).length !== 1) {
    return { ...styled(insertOnEdge({ nodes, edges }, intoOut[0].id, block)), how: "last", target: intoOut[0].source };
  }
  return null;
}

// The blocks no line reaches or leaves: every block but Input and Output
// needs a line in and a line out to count in the diagram. Their ids.
// In a network (``network``) a line works both ways, so one line to anything is a place on it.
export function unwiredBlocks(nodes, edges, { network = false } = {}) {
  if (network) {
    const joined = new Set(edges.flatMap((e) => [e.source, e.target]));
    return nodes.filter((n) => !isEnd(n) && !n.parentId && !joined.has(n.id)).map((n) => n.id);
  }
  const ins = new Set(edges.map((e) => e.target));
  const outs = new Set(edges.map((e) => e.source));
  return nodes.filter((n) => !isEnd(n) && !n.parentId && (!ins.has(n.id) || !outs.has(n.id))).map((n) => n.id);
}

// The blocks ``id`` can be connected to (Connect to ›, on a block's menu):
// every other block and Output, not Input, not itself, not one it already
// feeds. Nearest first, those to its right before those to its left, as
// lines run left to right. ``[{id, label}]``.
export function connectTargets(nodes, edges, id) {
  const from = nodes.find((n) => n.id === id);
  if (!from || from.type === "output") return [];
  const fed = new Set(edges.filter((e) => e.source === id).map((e) => e.target));
  const x0 = from.position?.x ?? 0;
  const y0 = from.position?.y ?? 0;
  const score = (n) => {
    const dx = (n.position?.x ?? 0) - x0;
    const dy = (n.position?.y ?? 0) - y0;
    return (dx > 0 ? 0 : 1e9) + Math.hypot(dx, dy);
  };
  const junctions = junctionLabels(nodes, edges);
  return nodes
    .filter((n) => n.id !== id && n.type !== "input" && !fed.has(n.id))
    .sort((a, b) => score(a) - score(b))
    .map((n) => ({ id: n.id, label: junctions.get(n.id) || blockName(n) }));
}

// Input's or Output's own name, once it's given one (a network's two ends: "Plant", "Town"); null for
// the names every diagram starts with.
export function endName(n) {
  const own = String(n?.data?.label ?? "").trim();
  return own && !/^(in|out)(put)?$/i.test(own) ? own : null;
}

// A block's name as the builder shows it. A gate has one only when it was given (rbdVotes.voteLabel: never
// the id stamped on it, "k7").
export function blockName(n) {
  if (n.type === "output" || n.type === "input") return endName(n) || (n.type === "input" ? "Input" : "Output");
  const own = isGate(n) ? voteLabel(n.id, n.data) : n.data?.label;
  if (own) return own;
  if (isGate(n)) return isJunction(n) ? "Junction" : `Voting node (${n.data?.n ?? 1} of N)`;
  return n.id;
}

// The unnamed junctions told apart, wherever one is picked from a list (Connect to ›, a network's
// From and To): "Junction 1, joining S-B, A-B", numbered left to right (then top to bottom) with the
// blocks wired to each, so three junctions never read as three identical "Junction"s (NET-J01). Never
// an internal id. A named junction keeps its name (it isn't in the map). Map of id → label.
export function junctionLabels(nodes, edges) {
  const all = nodes || [];
  const unnamed = all.filter((n) => isJunction(n) && blockName(n) === "Junction");
  const at = (n) => n.positionAbsolute ?? n.position ?? { x: 0, y: 0 };
  const sorted = [...unnamed].sort((a, b) => (at(a).x - at(b).x) || (at(a).y - at(b).y) || (a.id < b.id ? -1 : 1));
  const number = new Map(sorted.map((n, i) => [n.id, `Junction ${i + 1}`]));
  const byId = new Map(all.map((n) => [n.id, n]));
  const nameOf = (id) => number.get(id) || (byId.has(id) ? blockName(byId.get(id)) : null);
  const out = new Map();
  for (const n of sorted) {
    const wired = [];
    for (const e of edges || []) {
      const other = e.source === n.id ? e.target : e.target === n.id ? e.source : null;
      if (other && other !== n.id && !wired.includes(other)) wired.push(other);
    }
    const names = wired.map(nameOf).filter(Boolean);
    const shown = names.length > 3 ? `${names.slice(0, 3).join(", ")} and ${names.length - 3} more` : names.join(", ");
    out.set(n.id, names.length ? `${number.get(n.id)}, joining ${shown}` : `${number.get(n.id)}, not connected yet`);
  }
  return out;
}

// Connect to ›'s items: every target when they fit in one menu level (10),
// else the nearest nine and "Another block…" (``more: true``), which asks in
// a dialog. ``[{id, label, more?}]``.
export function connectMenuItems(targets, max = 10) {
  if (targets.length <= max) return targets;
  return [...targets.slice(0, max - 1), { id: "connect-more", label: "Another block…", more: true }];
}

// Parallel, alongside a block or a line of blocks (``order``, first to
// last): the new block is fed by whatever feeds the first and joins the
// line again after the last, through a junction — the one already there if
// the last block's only successor is a junction, else a new one
// (``junctionId``) in front of what the last block fed. ``junctions: false``
// (a network) shares the line's connections directly instead. ``joinVote``: a vote the line feeds
// takes the new block as one more branch (voteFedBy). The new block goes a row below the line.
export function insertAlongside({ nodes, edges }, order, block, { junctionId, junctions = true, joinVote = false } = {}) {
  const byId = new Map(nodes.map((n) => [n.id, n]));
  const line = order.map((id) => byId.get(id)).filter(Boolean);
  if (!line.length || line.some(isEnd)) return { nodes, edges };
  const first = line[0].id;
  const last = line[line.length - 1].id;
  const taken = new Set(edges.map((e) => e.id));
  const ins = edges.filter((e) => e.target === first);
  const outs = edges.filter((e) => e.source === last);

  // A row below the line, centred under it.
  const sz = sizeOf(block);
  const xs = line.map((n) => n.position.x);
  const bottom = Math.max(...line.map((n) => n.position.y + sizeOf(n).h));
  const placed = place(nodes, block, { x: (Math.min(...xs) + Math.max(...xs)) / 2, y: bottom + STEP_Y - sz.h });
  let nextNodes = [...placed.nodes, { ...block, position: placed.position }];
  let nextEdges = [...edges, ...ins.map((e) => link(e, e.source, block.id, taken))];

  const succ = outs.length === 1 ? byId.get(outs[0].target) : null;
  if (!junctions) {
    nextEdges.push(...outs.map((e) => link(e, block.id, e.target, taken)));
  } else if (succ && (isJunction(succ) || (joinVote && isGate(succ)))) {
    // Join the junction (or the vote) that's already there: one more branch into it.
    nextEdges.push(link(outs[0], block.id, succ.id, taken));
    const k = nextEdges.filter((e) => e.target === succ.id).length;
    nextNodes = nextNodes.map((n) => (n.id === succ.id ? { ...n, data: { ...n.data, k } } : n));
  } else if (outs.length) {
    // A new junction just after the line, between it and the new block.
    const lastNode = byId.get(last);
    const jy = (lastNode.position.y + sizeOf(lastNode).h / 2 + placed.position.y + sz.h / 2) / 2 - BLOCK.h / 2;
    const junction = { id: junctionId, type: "knode", data: { n: 1, k: 2 }, position: { x: 0, y: 0 } };
    const jx = lastNode.position.x + sizeOf(lastNode).w + (STEP_X - BLOCK.w - JUNCTION_W) / 2;
    const spot = place(nextNodes, junction, { x: jx, y: jy }, downstreamOf(edges, [last]));
    nextNodes = [...spot.nodes, { ...junction, position: spot.position }];
    nextEdges = [
      ...nextEdges.filter((e) => e.source !== last),
      link(outs[0], last, junctionId, taken),
      link(outs[0], block.id, junctionId, taken),
      ...outs.map((e) => link(e, junctionId, e.target, taken)),
    ];
  }
  return { nodes: selectOnly(nextNodes, block.id), edges: unselectEdges(nextEdges) };
}

// "Add alongside (in parallel)" on one block: another of the same — its model,
// repair, costs and settings — as redundancy usually is ("two more of these
// pumps"), named "<name> 2", "<name> 3"… A repeated block's copy is a copy of
// its original's data, not one more drawing of the same physical unit; a
// what-if pin (``state``) isn't copied. ``id`` is the new block's id.
export function copyForAlongside(nodes, sourceId, id) {
  const source = nodes.find((n) => n.id === sourceId);
  if (!source) return null;
  const original = source.data?.repeat_of ? nodes.find((n) => n.id === source.data.repeat_of) || source : source;
  const data = JSON.parse(JSON.stringify(original.data || {}));
  delete data.repeat_of;
  delete data.state;
  delete data.tree_plan;
  const base = String(original.data?.label || "Block").replace(/\s+\d+$/, "") || "Block";
  const taken = new Set(nodes.map((n) => n.data?.label));
  let i = 2;
  while (taken.has(`${base} ${i}`)) i += 1;
  data.label = `${base} ${i}`;
  return {
    id,
    type: original.type,
    data,
    position: { x: 0, y: 0 },
    sourcePosition: "right",
    targetPosition: "left",
  };
}

// Deleting a block that sits in series keeps the line whole: what fed it now
// feeds what it fed. That holds when one side is a single connection to a
// block nothing else joins there: a block between In and a split (In → PLC →
// both pumps) leaves In → each pump; a block before a join, the mirror. A
// block on a parallel branch isn't bridged (its split and join have other
// branches): a line straight across would be a branch that never fails.
// Returns the edges to add (the removed block's own edges are left for the
// caller to drop).
export function bridgeEdges(edges, removedIds) {
  const gone = new Set(removedIds);
  let live = [...edges];
  const taken = new Set(edges.map((e) => e.id));
  const added = [];
  for (const id of removedIds) {
    const ins = live.filter((e) => e.target === id && e.source !== id);
    const outs = live.filter((e) => e.source === id && e.target !== id);
    live = live.filter((e) => e.source !== id && e.target !== id);
    if (!ins.length || !outs.length) continue;
    const soleIn = ins.length === 1 && !live.some((e) => e.source === ins[0].source);
    const soleOut = outs.length === 1 && !live.some((e) => e.target === outs[0].target);
    if (!soleIn && !soleOut) continue;
    for (const i of ins) {
      for (const o of outs) {
        if (i.source === o.target || live.some((e) => e.source === i.source && e.target === o.target)) continue;
        const e = link(soleIn ? o : i, i.source, o.target, taken);
        live.push(e);
        added.push(e);
      }
    }
  }
  // A bridge to or from a block that is itself going isn't kept.
  return added.filter((e) => !gone.has(e.source) && !gone.has(e.target));
}

// The Calculator's "Running time" (a number, or null), told to the builder so
// Download as Python ranks importance at the same time.
export const RBD_EVALUATE_AT_EVENT = "reliafy:rbd-evaluate-at";
// The page's ⋯ menu asks the open editor for a picture of its canvas (detail: "png" or "svg").
export const RBD_PICTURE_EVENT = "reliafy:rbd-picture";

// A non-repairable calculation at a typed "Running time" ({ rbdId, evaluate_at, band }), told to
// the builder so its next save keeps that time and band as the diagram's calculation settings (its
// shared page and report sections read it there), even when it was calculated just before the save.
export const RBD_CALCULATED_EVENT = "reliafy:rbd-calculated";

// "Parallel (two units, 1 of 2)" on a repairable diagram, where a block standing for n identical
// units can't go (each unit is repaired on its own, so each is its own block): two components
// side by side, merged through a junction. On an empty diagram they're wired from Input to Output;
// with one block selected, in series after it; otherwise they land at ``pos`` with only their
// junction wired, ready to connect. ``a`` and ``b`` are the two blocks, ``junctionId`` the merge's
// id, ``look`` the new connections' options. { nodes, edges, wired }.
export function addParallelPair({ nodes, edges }, a, b, { junctionId, look = {}, pos = { x: 240, y: 40 } } = {}) {
  const picked = nodes.filter((n) => n.selected);
  let base = insertFirst({ nodes, edges }, a, look);
  if (!base && picked.length === 1 && !isEnd(picked[0]) && !isGate(picked[0])
      && edges.some((e) => e.source === picked[0].id)) {
    base = insertAfter({ nodes, edges }, picked[0].id, a);
  }
  if (base) {
    const out = insertAlongside(base, [a.id], b, { junctionId });
    return { ...out, wired: true };
  }
  const taken = new Set(edges.map((e) => e.id));
  const pa = place(nodes, a, pos);
  const pb = place([...pa.nodes, { ...a, position: pa.position }], b, { x: pos.x, y: pos.y + STEP_Y });
  const junction = { id: junctionId, type: "knode", data: { n: 1, k: 2 }, position: { x: 0, y: 0 } };
  const placedSoFar = [...pb.nodes, { ...b, position: pb.position }];
  const pj = place(placedSoFar, junction, { x: pos.x + STEP_X, y: pos.y + STEP_Y / 2 });
  const outNodes = [...pj.nodes, { ...junction, position: pj.position }];
  const outEdges = [...edges, link(look, a.id, junctionId, taken), link(look, b.id, junctionId, taken)];
  return { nodes: selectOnly(outNodes, a.id), edges: unselectEdges(outEdges), wired: false };
}

// "Split into n blocks" on a Series or Parallel (n identical) block: its n units as n
// component blocks of their own, each with the block's model, so they can be told apart (a
// common-cause group, a different model for one). Parallel: side by side, fed by what fed the
// block and joined at a junction that feeds what it fed; series: in a row. The number is the
// same: n identical units in parallel are n blocks in parallel. ``ids`` gives the new ids
// (n components, then the junction). Null when the block isn't a count block, has a copy
// elsewhere in the diagram (a repeated block), or n is under 2. ``need``: how many of the parallel
// units must work (2 of 3); above 1 the junction is a vote, there even with nothing after it yet.
export function splitIdentical({ nodes, edges }, id, ids, look = {}, need = 1) {
  const block = nodes.find((n) => n.id === id);
  if (!block || (block.type !== "series" && block.type !== "parallel")) return null;
  if (nodes.some((n) => n.data?.repeat_of === id)) return null;
  const count = Math.floor(Number(block.data?.n ?? 2));
  if (!(count >= 2) || ids.length < count + 1) return null;
  const { kind: _k, n: _n, label, ...rest } = block.data || {};
  const base = String(label || (block.type === "series" ? "Series" : "Parallel")).trim();
  const taken = new Set(nodes.filter((n) => n.id !== id).map((n) => n.data?.label));
  const name = (i) => {
    let s = `${base} ${i}`;
    for (let j = 2; taken.has(s); j += 1) s = `${base} ${i} (${j})`;
    taken.add(s);
    return s;
  };
  const parallel = block.type === "parallel";
  const at = block.position || { x: 0, y: 0 };
  const units = Array.from({ length: count }, (_, i) => ({
    id: ids[i],
    type: "component",
    data: { ...JSON.parse(JSON.stringify(rest)), label: name(i + 1) },
    position: parallel ? { x: at.x, y: at.y + i * STEP_Y } : { x: at.x + i * STEP_X, y: at.y },
    sourcePosition: "right",
    targetPosition: "left",
    selected: true,
  }));
  const ins = edges.filter((e) => e.target === id);
  const outs = edges.filter((e) => e.source === id);
  const kept = edges.filter((e) => e.source !== id && e.target !== id);
  const taken2 = new Set(kept.map((e) => e.id));
  const added = [];
  // What comes after the block moves right to make room: a step for the junction, or for the row.
  const after = downstreamOf(edges, [id]);
  const joined = outs.length > 0 || need > 1;
  const dx = parallel ? (joined ? STEP_X : 0) : (count - 1) * STEP_X;
  let others = nodes.filter((n) => n.id !== id).map((n) => ({ ...n, selected: false }));
  if (dx) others = others.map((n) => (after.has(n.id) ? { ...n, position: { x: n.position.x + dx, y: n.position.y } } : n));
  // Rows below the block move down to make room for the stacked units.
  if (parallel) {
    const dy = (count - 1) * STEP_Y;
    others = others.map((n) => (!after.has(n.id) && n.position.y > at.y && Math.abs(n.position.x - at.x) < STEP_X
      ? { ...n, position: { x: n.position.x, y: n.position.y + dy } } : n));
  }
  // Added between Input and Output alone: they sit level with the middle of the units.
  if (need > 1 && others.every(isEnd)) {
    others = others.map((n) => ({ ...n, position: { x: n.position.x, y: n.position.y + ((count - 1) * STEP_Y) / 2 } }));
  }
  let extra = [];
  if (parallel) {
    for (const u of units) for (const e of ins) added.push(link(e, e.source, u.id, taken2));
    if (joined) {
      const jid = ids[count];
      const junction = { id: jid, type: "knode", data: { n: need, k: count },
        position: { x: at.x + STEP_X, y: at.y + ((count - 1) * STEP_Y) / 2 } };
      extra = [junction];
      for (const u of units) added.push(link(outs[0] || ins[0] || look, u.id, jid, taken2));
      for (const e of outs) added.push(link(e, jid, e.target, taken2));
    }
  } else {
    for (const e of ins) added.push(link(e, e.source, units[0].id, taken2));
    for (let i = 1; i < count; i += 1) added.push(link(outs[0] || ins[0] || look, units[i - 1].id, units[i].id, taken2));
    for (const e of outs) added.push(link(e, units[count - 1].id, e.target, taken2));
  }
  return { nodes: [...others, ...units, ...extra], edges: unselectEdges([...kept, ...added]), units: units.map((u) => u.id) };
}

// Units added together ("2 of 3" in one step) take what's typed for the first: its model on each,
// and its name numbered (Sensor 1, Sensor 2…), clear of the names already on the diagram.
// ``fill(data)``: a block's data with what the dialog gave.
export function fillUnits(nodes, ids, name, fill) {
  const taken = new Set(nodes.filter((n) => !ids.includes(n.id)).map((n) => n.data?.label));
  return nodes.map((n) => {
    const i = ids.indexOf(n.id);
    if (i < 0) return n;
    let label = `${name} ${i + 1}`;
    for (let j = 2; taken.has(label); j += 1) label = `${name} ${i + 1} (${j})`;
    return { ...n, data: { ...fill(n.data), label } };
  });
}

// The blocks an edit "together" is for, from the one asked about: the selected ones when it is among
// several, or else every block with the same model and repair as it (fifty units placed one by one).
// None when it stands alone. Repeats are their original, so they aren't counted.
export function togetherWith(nodes, id) {
  const blocks = nodes.filter((n) => n.type === "component" && !isRepeat(n));
  const me = blocks.find((n) => n.id === id);
  if (!me) return { ids: [], selected: false };
  const chosen = blocks.filter((n) => n.selected);
  if (me.selected && chosen.length > 1) return { ids: chosen.map((n) => n.id), selected: true };
  const key = (n) => JSON.stringify([n.data?.model ?? null, n.data?.repair ?? null, !!n.data?.instant_repair]);
  const like = me.data?.model ? blocks.filter((n) => key(n) === key(me)) : [];
  return { ids: like.length > 1 ? like.map((n) => n.id) : [], selected: false };
}

// How many different failure models these blocks have: an edit together puts one on all of them.
export function modelsAmong(nodes, ids) {
  const what = (m) => JSON.stringify(m?.modelId ? m.modelId : [m?.distribution_id ?? null, m?.params ?? null, m?.kind ?? null]);
  return new Set(nodes.filter((n) => ids.includes(n.id)).map((n) => what(n.data?.model))).size;
}

// A new block's own name while it isn't given one: "Standby", then "Standby 2" and on, so two unnamed groups can
// be told apart on the canvas and in the results.
export function nextLabel(nodes, base) {
  const taken = new Set((nodes || []).map((n) => n.data?.label));
  if (!taken.has(base)) return base;
  let k = 2;
  while (taken.has(`${base} ${k}`)) k += 1;
  return `${base} ${k}`;
}
