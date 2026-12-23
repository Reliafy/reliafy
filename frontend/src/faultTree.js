// A fault tree being edited, as the server stores it (backend/services/fault_trees.py):
//
//   { unit, top, nodes: [ {id, type: "gate", gate: "or"|"and"|"vote"|"not"|"pand"|"spare"|"seq", k?,
//                          dormancy? (spare: 0 cold to 1 hot), label, inputs: [ids]},
//                         {id, type: "event", label, model? | probability?, placeholder?} ] }
//
// Pure functions: each edit returns a new tree. The outline editor shows the
// tree as rows (outlineRows); a basic event under several gates (a repeated
// event) shows at each place, with `repeated` set.

import { formatNumber, formatProbability, roundSig } from "./format.js";

// A share of the top event (a cut set's share, criticality, Fussell–Vesely), one
// form everywhere: a percentage to 3 significant figures (0.3192 → "31.9%"),
// "<0.001%" below that, never a bare fraction or scientific notation.
export function shareText(v) {
  if (v == null || v === "" || !Number.isFinite(Number(v))) return "—";
  const p = Number(v) * 100;
  if (p === 0) return "0%";
  if (Math.abs(p) < 0.001) return "<0.001%";
  return `${formatNumber(p, { sig: 3 })}%`;
}

// Under a table that lists every cut set: their probabilities added up (people check the top event by hand), and why
// that isn't the top event's, where it's known. ``averaged``: the top event is an average over the proof-test cycle.
export function cutSetSumText(sum, top, { averaged = false, fmt = formatProbability } = {}) {
  const figures = `Added up, the cut sets come to ${fmt(sum)}; the top event is ${fmt(top)}.`;
  if (fmt(sum) === fmt(top)) return figures;
  if (sum > top) return `${figures} Two can happen together, and adding counts that twice.`;
  return averaged ? `${figures} Each cut set multiplies its blocks' averages over the test cycle; blocks tested together are down together more often than that.` : figures;
}

export const GATE_LABELS = { or: "OR", and: "AND", vote: "Vote", not: "NOT", pand: "PAND", spare: "SPARE", seq: "SEQ" };
export const GATE_WORDS = {
  or: "Occurs when any input occurs",
  and: "Occurs when all its inputs occur",
  vote: "Occurs when at least k of its inputs occur",
  not: "Occurs while its one input has not occurred",
  pand: "Occurs when all its inputs occur, in order from first to last",
  spare: "A primary and its spares: each spare is switched in when the one working fails; occurs when all have failed",
  seq: "Its inputs can only occur in order: each starts to age when the one before it occurs",
};
// The gates: the static ones, NOT, and the dynamic ones (whose output depends on the order of failures).
export const STATIC_GATES = ["or", "and", "vote", "not"];
export const DYNAMIC_GATES = ["pand", "spare", "seq"];
export const GATE_KINDS = [...STATIC_GATES, ...DYNAMIC_GATES];
// A spare's dormancy in words: 0 cold (can't fail in reserve), 1 hot (ages as if working), between them warm.
export function dormancyWord(d) {
  const v = Number(d || 0);
  return v === 0 ? "cold" : v === 1 ? "hot" : `warm (${formatNumber(v, { sig: 3 })})`;
}
// The server's limit on gates and basic events (fault_trees.MAX_NODES).
export const MAX_NODES = 500;

export function emptyTree(label = "Top event") {
  return { unit: "Hours", top: "top", nodes: [{ id: "top", type: "gate", gate: "or", label, inputs: [] }] };
}

const byId = (tree) => Object.fromEntries(tree.nodes.map((n) => [n.id, n]));

export function nodeOf(tree, id) {
  return tree.nodes.find((n) => n.id === id) || null;
}

// A new id, unique in the tree: "g1", "g2", … or "e1", "e2", …
export function newId(tree, prefix) {
  const ids = new Set(tree.nodes.map((n) => n.id));
  let i = 1;
  while (ids.has(`${prefix}${i}`)) i += 1;
  return `${prefix}${i}`;
}

function replaceNode(tree, id, fn) {
  return { ...tree, nodes: tree.nodes.map((n) => (n.id === id ? fn(n) : n)) };
}

// Drop nodes no longer under the top event (after a delete or a move).
export function prune(tree) {
  const nodes = byId(tree);
  const keep = new Set();
  const walk = (id) => {
    if (keep.has(id) || !nodes[id]) return;
    keep.add(id);
    for (const x of nodes[id].inputs || []) walk(x);
  };
  walk(tree.top);
  return { ...tree, nodes: tree.nodes.filter((n) => keep.has(n.id)) };
}

// The tree as outline rows, top first, depth first: {key, id, depth, parent,
// index, node, repeated, last}. `key` is the path from the top, unique per row.
export function outlineRows(tree) {
  const nodes = byId(tree);
  const uses = {};
  for (const n of tree.nodes) for (const x of n.inputs || []) uses[x] = (uses[x] || 0) + 1;
  const rows = [];
  const walk = (id, depth, parent, index, key, seen) => {
    const node = nodes[id];
    if (!node) return;
    const siblings = parent ? nodes[parent].inputs : [id];
    rows.push({ key, id, depth, parent, index, node, repeated: (uses[id] || 0) > 1,
                last: index === siblings.length - 1 });
    if (seen.has(id)) return; // a loop: the server refuses it, don't spin here
    const next = new Set(seen).add(id);
    (node.inputs || []).forEach((x, i) => walk(x, depth + 1, id, i, `${key}/${x}`, next));
  };
  walk(tree.top, 0, null, 0, tree.top, new Set());
  return rows;
}

// Add a new gate or basic event as the last input of `gateId`: {tree, id}.
export function addChild(tree, gateId, type, gate = "or") {
  const id = newId(tree, type === "gate" ? "g" : "e");
  const count = tree.nodes.filter((n) => n.type === type).length + 1;
  const node = type === "gate"
    ? { id, type: "gate", gate, label: `Gate ${count}`, inputs: [], ...(gate === "vote" ? { k: 2 } : {}) }
    : { id, type: "event", label: `Basic event ${count}` };
  const next = replaceNode({ ...tree, nodes: [...tree.nodes, node] }, gateId, (g) => ({ ...g, inputs: [...(g.inputs || []), id] }));
  return { tree: next, id };
}

// Put an existing basic event under another gate too (a repeated event).
export function addRepeat(tree, gateId, eventId) {
  const gate = nodeOf(tree, gateId);
  if (!gate || gate.type !== "gate" || (gate.inputs || []).includes(eventId)) return tree;
  return replaceNode(tree, gateId, (g) => ({ ...g, inputs: [...g.inputs, eventId] }));
}

// The basic events a gate could take as well: every one that isn't under it already.
export function reusableEvents(tree, gateId) {
  const inputs = nodeOf(tree, gateId)?.inputs || [];
  return tree.nodes.filter((n) => n.type === "event" && !inputs.includes(n.id));
}

// The gates a node sits under.
export const gatesOver = (tree, id) => tree.nodes.filter((n) => (n.inputs || []).includes(id));

// Basic events with the same name, which count as separate events: [{ids, label, canMerge}]. They can't
// become one where a gate holds two of them (three of "Pump fails" under a vote are three pumps).
export function sharedNames(tree) {
  const byName = {};
  for (const n of tree.nodes) {
    const name = n.type === "event" ? String(n.label || "").trim().toLowerCase() : "";
    if (name) (byName[name] ||= []).push(n);
  }
  return Object.values(byName).filter((list) => list.length > 1).map((list) => {
    const ids = list.map((n) => n.id);
    return { ids, label: list[0].label.trim(), canMerge: !tree.nodes.some((n) => ids.filter((x) => (n.inputs || []).includes(x)).length > 1) };
  });
}

// Make several basic events one, used in each of their places. It keeps the first's id, and the data of
// the first that has any.
export function mergeEvents(tree, ids) {
  const [keep, ...rest] = ids;
  const data = ids.map((id) => nodeOf(tree, id)).find((n) => n && (n.model || n.probability != null));
  const merged = { ...tree, nodes: tree.nodes.map((n) => (n.inputs ? { ...n, inputs: n.inputs.map((x) => (rest.includes(x) ? keep : x)) } : n)) };
  return prune(data ? setEventData(merged, keep, data) : merged);
}

export function rename(tree, id, label) {
  return replaceNode(tree, id, (n) => ({ ...n, label }));
}

// "2 of 3", "2-out-of-3", "2oo3" in a gate's name: the vote it describes,
// {k, n, text} (the first one), or null.
const VOTE_IN_NAME = /\b(\d+)\s*(?:-?\s*out\s*-?\s*of\s*-?|of|oo)\s*(\d+)\b/i;
export function voteInName(label) {
  const m = VOTE_IN_NAME.exec(String(label || ""));
  return m ? { k: Number(m[1]), n: Number(m[2]), text: m[0], index: m.index } : null;
}

// The k a gate switched to Vote starts at: what its name says ("2 of 3
// pumps down" → 2), else a majority of its inputs (2 of 3, 3 of 4, 3 of 5),
// and never 1 — a vote of 1 is an OR.
export function defaultVoteK(node) {
  const n = (node?.inputs || []).length;
  const named = voteInName(node?.label);
  if (named && named.k >= 2 && (n === 0 || named.k <= n)) return named.k;
  return Math.max(2, Math.floor(n / 2) + 1);
}

// The name with its "k of n" moved to the new k (and its inputs' count),
// when the name said the vote it had: "(2 of 3 pumps down)" follows k.
// Any other name is left as typed.
export function syncVoteName(label, oldK, newK, n) {
  const named = voteInName(label);
  if (!named || named.k !== oldK || !(newK >= 1)) return label;
  const text = named.text.replace(/^\d+/, String(newK)).replace(/\d+$/, String(n > 0 ? n : named.n));
  return label.slice(0, named.index) + text + label.slice(named.index + named.text.length);
}

// Change a gate's type; a vote keeps (or gets) its k. Switching to Vote
// starts at defaultVoteK (never 1, which would be an OR). A changed k keeps a
// name that states the vote ("2 of 3") in step with it.
export function setGate(tree, id, gate, k) {
  return replaceNode(tree, id, (n) => {
    const out = { ...n, gate };
    if (gate !== "spare") delete out.dormancy;
    else out.dormancy = n.gate === "spare" && n.dormancy != null ? n.dormancy : 0;
    if (gate === "vote") {
      const start = n.gate === "vote" ? n.k : defaultVoteK(n);
      out.k = Math.max(1, Math.round(Number(k ?? start ?? 2)) || 1);
      if (n.gate === "vote" && n.k != null && out.k !== n.k) {
        out.label = syncVoteName(n.label, n.k, out.k, (n.inputs || []).length);
      }
    } else delete out.k;
    return out;
  });
}

// A spare gate's dormancy, 0 (cold) to 1 (hot); anything else is left as it was.
export function setDormancy(tree, id, value) {
  const v = Number(value);
  if (!(Number.isFinite(v) && v >= 0 && v <= 1)) return tree;
  return replaceNode(tree, id, (n) => (n.gate === "spare" ? { ...n, dormancy: v } : n));
}

// A basic event's failure data: one of {model}, {probability} or nothing
// (no data yet); `placeholder` marks a guess.
export function setEventData(tree, id, { model, probability, placeholder } = {}) {
  return replaceNode(tree, id, (n) => {
    const out = { id: n.id, type: "event", label: n.label };
    if (n.note) out.note = n.note;
    if (model) out.model = model;
    else if (probability !== undefined && probability !== null && probability !== "") out.probability = Number(probability);
    if (placeholder) out.placeholder = true;
    return out;
  });
}

// Remove the row's node from its parent gate (the node itself goes when
// nothing else uses it). The top event can't be removed.
export function removeRow(tree, row) {
  if (!row.parent) return tree;
  const cut = replaceNode(tree, row.parent, (g) => ({ ...g, inputs: g.inputs.filter((_, i) => i !== row.index) }));
  return prune(cut);
}

// Move a row up or down among its siblings (dir -1 or +1).
export function moveRow(tree, row, dir) {
  if (!row.parent) return tree;
  return replaceNode(tree, row.parent, (g) => {
    const inputs = [...g.inputs];
    const j = row.index + dir;
    if (j < 0 || j >= inputs.length) return g;
    [inputs[row.index], inputs[j]] = [inputs[j], inputs[row.index]];
    return { ...g, inputs };
  });
}

// Whether a node lies under (or is) `ancestor`.
function under(tree, id, ancestor) {
  const nodes = byId(tree);
  const seen = new Set();
  const walk = (x) => {
    if (x === id) return true;
    if (seen.has(x) || !nodes[x]) return false;
    seen.add(x);
    return (nodes[x].inputs || []).some(walk);
  };
  return walk(ancestor);
}

// Move a row into the gate just above it among its siblings (an indent), as
// that gate's last input. Null when there's no gate there.
export function indentRow(tree, row) {
  if (!row.parent || row.index === 0) return null;
  const parent = nodeOf(tree, row.parent);
  const target = nodeOf(tree, parent.inputs[row.index - 1]);
  if (!target || target.type !== "gate" || (target.inputs || []).includes(row.id)) return null;
  if (under(tree, target.id, row.id)) return null;
  let next = replaceNode(tree, row.parent, (g) => ({ ...g, inputs: g.inputs.filter((_, i) => i !== row.index) }));
  next = replaceNode(next, target.id, (g) => ({ ...g, inputs: [...g.inputs, row.id] }));
  return next;
}

// Move a row out of its gate, to just after that gate in the gate above (an
// outdent). Null at the top level.
export function outdentRow(tree, rows, row) {
  if (!row.parent) return null;
  const parentRow = rows.find((r) => r.id === row.parent && row.key.startsWith(`${r.key}/`) && r.depth === row.depth - 1);
  if (!parentRow || !parentRow.parent) return null;
  const grand = nodeOf(tree, parentRow.parent);
  if (grand.inputs.includes(row.id)) return null;
  let next = replaceNode(tree, row.parent, (g) => ({ ...g, inputs: g.inputs.filter((_, i) => i !== row.index) }));
  next = replaceNode(next, grand.id, (g) => {
    const inputs = [...g.inputs];
    inputs.splice(parentRow.index + 1, 0, row.id);
    return { ...g, inputs };
  });
  return next;
}

// What a vote gate's settings might get wrong, in words — not blocking: a
// vote of 1 is an OR, a vote of all its inputs an AND, and a name that states
// another vote ("2 of 3") than the gate has. [{id, text}].
export function voteWarnings(tree) {
  const out = [];
  const flag = (n, msg) => out.push({ id: n.id, msg, text: `${n.label}: ${msg}` });
  for (const n of tree.nodes) {
    if (n.type !== "gate" || n.gate !== "vote") continue;
    const size = (n.inputs || []).length;
    if (size < 2) continue;
    const named = voteInName(n.label);
    if (named && (named.k !== n.k || named.n !== size)) {
      flag(n, `the name says ${named.k} of ${named.n}, but the gate is ${n.k} of ${size}`);
    } else if (n.k === 1) {
      flag(n, `a vote of 1 of ${size} is an OR gate (any one input sets it off) — set how many must occur`);
    } else if (n.k === size) {
      flag(n, `a vote of ${size} of ${size} is an AND gate (all must occur)`);
    }
  }
  return out;
}

// What still stops the tree being analysed, in words (the server says the same).
export function treeIssues(tree) {
  const out = [];
  const nodes = byId(tree);
  const held = {};
  let hasNot = false;
  let hasDynamic = false;
  for (const n of tree.nodes) {
    if (n.type === "gate") {
      const size = (n.inputs || []).length;
      hasNot = hasNot || n.gate === "not";
      hasDynamic = hasDynamic || DYNAMIC_GATES.includes(n.gate);
      if (!size) out.push({ id: n.id, text: `${n.label}: add a gate or basic event under it` });
      else if (n.gate === "vote" && (n.k || 0) > size) out.push({ id: n.id, text: `${n.label}: needs ${n.k} of its inputs but has ${size}` });
      else if (n.gate === "not" && size > 1) out.push({ id: n.id, text: `${n.label}: a NOT gate takes one input, it has ${size}` });
      else if (DYNAMIC_GATES.includes(n.gate) && size < 2) out.push({ id: n.id, text: `${n.label}: a ${GATE_LABELS[n.gate]} gate needs at least two inputs` });
      if (n.gate === "spare" || n.gate === "seq") {
        const members = n.gate === "spare" ? (n.inputs || []).slice(1) : n.inputs || [];
        for (const x of members) {
          const m = nodes[x];
          if (m && m.type !== "event") {
            out.push({ id: n.id, text: `${n.label}: ${m.label} must be a basic event${n.gate === "spare" ? " (only the primary, first, may be a gate)" : ""}` });
          } else if (m && held[x]) {
            out.push({ id: n.id, text: `${n.label}: ${m.label} is already a spare or sequence member of ${nodes[held[x]].label}` });
          } else held[x] = n.id;
        }
      }
    } else if (!n.model && (n.probability === undefined || n.probability === null)) {
      out.push({ id: n.id, text: `${n.label}: no failure data yet` });
    }
  }
  if (hasNot && hasDynamic) out.push({ id: tree.top, text: "A tree can't hold both NOT gates and dynamic gates (PAND, SPARE, SEQ)" });
  if (tree.nodes.length > MAX_NODES) out.push({ id: tree.top, text: `More than ${MAX_NODES} gates and basic events` });
  return out;
}

// Why "Open as RBD" can't make a block diagram of this tree, known before the click (DES-J11), or
// null: an RBD is made from OR, AND and vote gates, and SPARE gates as standby blocks; NOT, PAND
// and SEQ gates have none (the server's own check: fault_trees.to_import_tree).
const RBD_GATES = new Set(["or", "and", "vote", "spare"]);
export function rbdBlocker(tree) {
  const other = [...new Set((tree?.nodes || [])
    .filter((n) => n.type === "gate" && !RBD_GATES.has(n.gate))
    .map((n) => GATE_LABELS[n.gate] || n.gate))].sort();
  if (!other.length) return null;
  const list = other.length > 1 ? `${other.slice(0, -1).join(", ")} and ${other[other.length - 1]}` : other[0];
  return `It has ${list} gates, which a block diagram can't draw`;
}

// A number in at most 4 significant figures, scientific when small ("8e-5").
const short = (v) => {
  const n = Number(v);
  if (!Number.isFinite(n)) return String(v);
  const r = roundSig(n, 4);
  return r !== 0 && Math.abs(r) < 1e-3 ? r.toExponential() : String(r);
};

// A time unit as it reads inside a sentence: "Hours" → "hours"; "km" stays.
// When a tree was evaluated, for a report's line under the tiles: only the default time is "where
// the top event reaches about 10%"; a time saved with the tree is named by the tile ("by 1 hours").
export function timeText(result) {
  return result?.kind === "reliability" && result.t_default != null && result.t === result.t_default
    ? "Evaluated at the time the top event reaches about 10%. " : "";
}

export function plainUnit(unit) {
  const u = String(unit || "");
  return /^[A-Z][a-z]+$/.test(u) ? u.toLowerCase() : u;
}

const hourly = (unit) => plainUnit(unit).replace(/s$/, "").toLowerCase() === "hour";
const rateOf = (n) => {
  const m = n?.model;
  if (!m || m.source === "saved" || m.modelId || m.distribution_id !== "exponential") return null;
  const r = (m.params || []).find((x) => x.name === "failure_rate")?.value;
  return Number.isFinite(Number(r)) && Number(r) > 0 ? Number(r) : null;
};

// One unit for every failure rate in a tree (ANA-RBD-35: "500 per million hours" beside
// "0.001 per hour"): per million hours when the tree is in hours and any rate is below
// 1e-3 an hour (the prediction pages' convention), else per hour.
export function perMillionRates(tree) {
  if (!hourly(tree?.unit)) return false;
  return (tree?.nodes || []).some((n) => n.type !== "gate" && rateOf(n) != null && rateOf(n) < 1e-3);
}

// One line about a basic event's data, for its row (plain words: the panel
// calls these "Fixed probability" and "Failure rate"). ``perMillion``: the
// tree's one rate unit (``perMillionRates``); null decides from this event alone.
export function eventSummary(node, unit = "", perMillion = null) {
  if (node.probability !== undefined && node.probability !== null) return `Fixed probability ${formatProbability(node.probability)}`;
  const m = node.model;
  if (!m) return "No failure data";
  if (m.source === "saved" || m.modelId) return m.name ? `Saved model: ${m.name}` : "Saved model";
  const p = Object.fromEntries((m.params || []).map((x) => [x.name, x.value]));
  const u = unit ? ` per ${plainUnit(unit).replace(/s$/, "")}` : "";
  if (m.distribution_id === "exponential" && p.failure_rate != null) {
    // A small hourly rate reads as failures per million hours ("80 per million hours", not "8e-5 per hour"),
    // the prediction pages' convention.
    const small = p.failure_rate > 0 && p.failure_rate < 1e-3;
    if (hourly(unit) && (perMillion ?? small)) {
      return `Failure rate ${short(p.failure_rate * 1e6)} per million hours`;
    }
    return `Failure rate ${short(p.failure_rate)}${u}`;
  }
  if (m.distribution_id === "weibull" && p.alpha != null) return `Weibull α = ${short(p.alpha)}, β = ${short(p.beta)}`;
  return m.distribution || m.distribution_id || "Model";
}

// A gate's line in words: "OR · any of 3", "Vote · 2 of 3".
export function gateSummary(node) {
  const n = (node.inputs || []).length;
  if (node.gate === "vote") return `Vote · ${node.k} of ${n}`;
  if (node.gate === "not") return "NOT · its input hasn't occurred";
  if (node.gate === "pand") return `PAND · all of ${n}, in order`;
  if (node.gate === "seq") return `SEQ · ${n} in order`;
  if (node.gate === "spare") {
    const spares = Math.max(0, n - 1);
    return `SPARE · ${dormancyWord(node.dormancy)}, 1 primary + ${spares} spare${spares === 1 ? "" : "s"}`;
  }
  if (node.gate === "and") return `AND · all of ${n}`;
  return `OR · any of ${n}`;
}

// The time the tree is evaluated at, saved with it (SYS-FTA-01): a positive number typed in
// "Running time" is kept on the tree; blank (or not a positive number) leaves it to the default,
// where the top event reaches about 10%.
export function withEvaluateAt(tree, text) {
  const v = Number(String(text ?? "").trim());
  const { evaluate_at: _old, ...rest } = tree;
  return String(text ?? "").trim() !== "" && Number.isFinite(v) && v > 0 ? { ...rest, evaluate_at: v } : rest;
}
