// The drawn fault tree: which gates are open, what each says and where each box goes. One home for
// the canvas (RbdFaultTree.jsx) and the picture it downloads (faultTreePicture.js). Tested in
// faultTreePicture.test.js.
import { formatPercent } from "./format.js";

export const NODE_W = 184;
// A gate's drawn height: its box, stem and symbol (an event's is less).
export const NODE_H = 150;
export const GAP_X = 22;
export const LEVEL_H = 158;
// Nodes shown before the rest of the tree starts collapsed.
export const INITIAL_BUDGET = 48;
// A gate with more inputs than this shows its likeliest few, then "+N more".
export const WIDE = 8;
export const WIDE_SHOWN = 6;

// A box's name shows over this many lines. The top event has its level to itself, so a long
// diagram name shows whole there.
export const TITLE_LINES = 3;
export const TOP_TITLE_LINES = 6;

// The AND and OR symbols, in a 46 by 36 box.
export const AND_PATH = "M5 34 L5 18 A18 16 0 0 1 41 18 L41 34 Z";
export const OR_PATH = "M5 34 Q23 24 41 34 Q40 13 23 2 Q6 13 5 34 Z";

// A name over the lines of its box; one that needs more ends in "…".
export function wrapWords(text, chars = 18, lines = TITLE_LINES) {
  const out = [""];
  for (let word of String(text ?? "").trim().split(/\s+/)) {
    while (word) {
      const last = out[out.length - 1];
      const room = chars - (last ? last.length + 1 : 0);
      if (word.length <= room) {
        out[out.length - 1] = last ? `${last} ${word}` : word;
        word = "";
      } else if (last) out.push("");
      else {
        out[out.length - 1] = word.slice(0, chars);
        word = word.slice(chars);
        if (word) out.push("");
      }
    }
  }
  if (out.length <= lines) return out;
  return [...out.slice(0, lines - 1), `${out[lines - 1].slice(0, chars - 1)}…`];
}

// How far a gate's box, stem and symbol reach past the space a level leaves for them (two lines of
// name and no line under it fit), in the page's sizes (RbdFaultTree.css).
function overhang(n, textOf) {
  if (n.kind !== "gate") return 0;
  const { title, sub } = textOf(n.gate);
  const lines = wrapWords(title, 16, n.gate.role === "top" ? TOP_TITLE_LINES : TITLE_LINES).length;
  const under = sub ? wrapWords(sub, 22, 4).length : 0;
  return Math.max(0, 23 * (lines - 2) + 19 * under);
}

// What a gate means, in words: its own name for the top event, a sub-system
// or a common-cause member; otherwise read off its inputs.
const VOTE_NAMES = 34; // with "2 of … fail" round it, what a gate's box holds
export function gateText(gate, events, gates, name) {
  const n = gate.inputs.length;
  if (gate.role === "top") {
    // A fault tree built by hand names its own top event (and gates, below).
    if (gate.label) return { title: gate.label, sub: "Top event" };
    return { title: name ? `${name} fails` : "System fails", sub: "Top event" };
  }
  if (gate.role === "gate" && gate.label) return { title: gate.label, sub: null };
  if (gate.role === "subsystem") return { title: `${gate.label} fails`, sub: "Sub-system" };
  // A Series / Parallel (n identical) block, shown as its units. Their failures are independent:
  // for a shared cause, split the block into separate blocks and group them in the builder.
  if (gate.role === "n_identical") {
    return gate.arrangement === "series"
      ? { title: `${gate.label} fails`, sub: `Any of its ${n} identical units fails` }
      : { title: `${gate.label} fails`, sub: `All ${n} identical units fail (independently)` };
  }
  if (gate.role === "ccf_member") {
    return { title: `${gate.label} fails`, sub: `Independently or by common cause (β = ${formatPercent(gate.beta)})` };
  }
  const names = gate.inputs.map((i) => (i.kind === "event" ? events[i.id]?.label : null));
  if (n === 2 && names.every(Boolean) && (gate.kind === "or" || gate.kind === "and")) {
    return gate.kind === "or"
      ? { title: `${names[0]} or ${names[1]} fails`, sub: null }
      : { title: `${names[0]} and ${names[1]} fail`, sub: null };
  }
  if (gate.kind === "or") return { title: `Any of ${n} inputs fails`, sub: null };
  if (gate.kind === "and") return { title: `All ${n} inputs fail`, sub: null };
  if (gate.kind === "not") return { title: names[0] ? `${names[0]} has not failed` : "Its input has not failed", sub: null };
  if (gate.kind === "pand") return { title: `All ${n} inputs fail, in order`, sub: null };
  if (gate.kind === "seq") return { title: `${n} inputs fail in order`, sub: null };
  if (gate.kind === "spare") return { title: `Primary and ${n - 1} spare${n === 2 ? "" : "s"} fail`, sub: null };
  // "2 of Pump A, Pump B and Pump C fail": the vote's own blocks, where their names fit the box.
  const list = names.every(Boolean) ? `${names.slice(0, -1).join(", ")} and ${names[n - 1]}` : "";
  if (n > 2 && list && list.length <= VOTE_NAMES) return { title: `${gate.k} of ${list} fail`, sub: null };
  return { title: `${gate.k} of ${n} inputs fail`, sub: null };
}

// The drawn tree: gates expand in place (a repeated gate or event is drawn at
// each use), so node keys are paths from the top.
export function buildTree(result, collapsed, showAll) {
  const gates = Object.fromEntries(result.gates.map((g) => [g.id, g]));
  const events = Object.fromEntries(result.events.map((e) => [e.id, e]));
  const prob = (i) => (i.kind === "gate" ? gates[i.id]?.probability : events[i.id]?.probability) ?? 0;
  const countBelow = (id, seen = new Set()) => {
    // Distinct gates + events below a gate (for the "+N below" badge).
    for (const i of gates[id].inputs) {
      const key = `${i.kind}:${i.id}`;
      if (seen.has(key)) continue;
      seen.add(key);
      if (i.kind === "gate") countBelow(i.id, seen);
    }
    return seen.size;
  };
  const build = (input, key) => {
    if (input.kind === "event") return { key, kind: "event", event: events[input.id], children: [] };
    const gate = gates[input.id];
    const node = { key, kind: "gate", gate, children: [], collapsed: collapsed.has(key) };
    if (node.collapsed) {
      node.hidden = countBelow(gate.id);
      return node;
    }
    let inputs = gate.inputs;
    let more = 0;
    if (inputs.length > WIDE && !showAll.has(key)) {
      inputs = [...inputs].sort((a, b) => prob(b) - prob(a)).slice(0, WIDE_SHOWN);
      more = gate.inputs.length - inputs.length;
    }
    node.children = inputs.map((i) => build(i, `${key}/${i.kind}:${i.id}`));
    if (more) node.children.push({ key: `${key}/+more`, kind: "more", count: more, gateKey: key, children: [] });
    return node;
  };
  return { root: build({ kind: "gate", id: result.top }, "TOP"), gates, events };
}

// A tidy layered layout: each subtree gets the width of its leaves, and a
// parent sits centred over its children. ``textOf(gate)``, the words in a gate's box: a level whose
// words need more room pushes the ones below it down (a long name ran into the gate under it).
export function layout(root, textOf = null) {
  const width = (n) => {
    n.w = n.children.length
      ? Math.max(NODE_W, n.children.reduce((s, c) => s + width(c), 0) + GAP_X * (n.children.length - 1))
      : NODE_W;
    return n.w;
  };
  width(root);
  const over = [];
  const measure = (n, depth) => {
    over[depth] = Math.max(over[depth] || 0, textOf ? overhang(n, textOf) : 0);
    for (const c of n.children) measure(c, depth + 1);
  };
  measure(root, 0);
  const tops = over.map((_, d) => d * LEVEL_H + over.slice(0, d).reduce((s, x) => s + x, 0));
  const placed = [];
  const place = (n, x0, depth) => {
    placed.push({ n, x: x0 + n.w / 2 - NODE_W / 2, y: tops[depth] });
    const total = n.children.reduce((s, c) => s + c.w, 0) + GAP_X * Math.max(n.children.length - 1, 0);
    let x = x0 + (n.w - total) / 2;
    for (const c of n.children) {
      place(c, x, depth + 1);
      x += c.w + GAP_X;
    }
  };
  place(root, 0, 0);
  return placed;
}

// Which gate holds what, as one string: it changes when the tree is edited, never when it's
// recalculated at another time or a gate is folded.
export const treeShape = (result) =>
  (result?.gates || []).map((g) => `${g.id}:${g.inputs.map((i) => i.id).join(",")}`).join(";");

// Start with as much of the tree as fits a readable budget, breadth first;
// the gates beyond it start collapsed.
export function initialCollapsed(result) {
  const gates = Object.fromEntries(result.gates.map((g) => [g.id, g]));
  const collapsed = new Set();
  let shown = 1;
  const queue = [{ id: result.top, key: "TOP" }];
  while (queue.length) {
    const { id, key } = queue.shift();
    const inputs = gates[id].inputs;
    const n = Math.min(inputs.length, inputs.length > WIDE ? WIDE_SHOWN + 1 : inputs.length);
    if (key !== "TOP" && shown + n > INITIAL_BUDGET) {
      collapsed.add(key);
      continue;
    }
    shown += n;
    for (const i of inputs) {
      if (i.kind === "gate") queue.push({ id: i.id, key: `${key}/gate:${i.id}` });
    }
  }
  return collapsed;
}

export function allGateKeys(result) {
  const gates = Object.fromEntries(result.gates.map((g) => [g.id, g]));
  const keys = [];
  const walk = (id, key) => {
    keys.push(key);
    if (keys.length > 5000) return; // a pathological tree: stop listing
    for (const i of gates[id].inputs) if (i.kind === "gate") walk(i.id, `${key}/gate:${i.id}`);
  };
  walk(result.top, "TOP");
  return keys;
}
