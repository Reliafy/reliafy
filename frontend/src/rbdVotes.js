// k-of-n vote nodes, checked against the inputs wired into them (never the total typed on the
// node): the same rules as the backend's check (backend/services/rbd_analysis.py,
// vote_node_notes), so the node shows what Calculate will say.

import { formatCount } from "./format.js";

// The number of working inputs a vote node needs (its data.n), 1 when unset.
export function voteNeed(data) {
  const n = Number(data?.n ?? 1);
  return Number.isFinite(n) ? n : NaN;
}

// How many wires come into each node: { id: count }.
export function inputCounts(edges) {
  const into = {};
  for (const e of edges || []) if (e?.target) into[e.target] = (into[e.target] || 0) + 1;
  return into;
}

// A vote node's state from what it needs and what is wired in:
// "unwired" (nothing in yet, drawing), "too_many" (needs more than wired: refused),
// "all_must_work" (needs all of 2 or more: series, no redundancy), "ok".
export function voteState(need, inputs) {
  if (!Number.isInteger(need) || need < 1) return "too_many";
  if (!inputs) return need > 1 ? "unwired" : "ok";
  if (need > inputs) return "too_many";
  if (need === inputs && need > 1) return "all_must_work";
  return "ok";
}

// The node's one-line note for a state, or "".
export function voteNote(need, inputs) {
  switch (voteState(need, inputs)) {
    case "too_many": return `Needs ${need} working inputs; ${inputs === 1 ? "1 is" : `${inputs} are`} wired in`;
    case "all_must_work": return `All ${inputs} must work: no redundancy`;
    case "unwired": return `Wire in ${need} or more inputs`;
    default: return "";
  }
}

// After wires are removed: each vote node whose inputs dropped below what it needs (and still
// has at least one) is clamped to its inputs. `before` and `after` are inputCounts. Returns
// { nodes, clamped: [{ id, label, from, to }] }; nodes unchanged (the same array) when none is.
export function clampVotes(nodes, before, after) {
  const clamped = [];
  const out = (nodes || []).map((node) => {
    if (node?.type !== "knode") return node;
    const was = before[node.id] || 0;
    const now = after[node.id] || 0;
    const need = voteNeed(node.data);
    if (now >= was || now < 1 || !(need > now)) return node;
    clamped.push({ id: node.id, label: node.data?.label || "", from: need, to: now });
    return { ...node, data: { ...node.data, n: now, k: now } };
  });
  return clamped.length ? { nodes: out, clamped } : { nodes, clamped };
}

// The flash note for clamped vote nodes.
export function clampNote(clamped) {
  if (!clamped.length) return "";
  const one = (c) => `${c.label ? `“${c.label}”` : "A vote node"} now needs ${c.to} of ${c.to} (it needed ${c.from}, more than are wired in)`;
  return clamped.length === 1 ? `${one(clamped[0])}.` : `${clamped.map(one).join("; ")}.`;
}

// What a diagram that is one vote says it needs, as its question is asked: "At least 28 of 32 up", "All 3 up".
// "" for any other diagram: every block has to be on its own between the start and the one vote before the end.
export function voteUp(graph) {
  const { nodes = [], edges = [] } = graph || {};
  const typeOf = new Map(nodes.map((n) => [n.id, n.type]));
  const votes = nodes.filter((n) => n.type === "knode");
  const blocks = nodes.filter((n) => !["input", "output", "knode"].includes(n.type));
  if (graph?.network || votes.length !== 1 || blocks.length < 2 || blocks.some((n) => n.type !== "component" || n.data?.repeat_of)) return "";
  const vote = votes[0];
  const ends = (id, from, to) => edges.filter((e) => e[from] === id).map((e) => e[to]);
  const only = (ids, ok) => ids.length === 1 && ok(ids[0]);
  const alone = (n) => only(ends(n.id, "target", "source"), (id) => typeOf.get(id) === "input") && only(ends(n.id, "source", "target"), (id) => id === vote.id);
  if (!blocks.every(alone) || !only(ends(vote.id, "source", "target"), (id) => typeOf.get(id) === "output")) return "";
  if (ends(vote.id, "target", "source").length !== blocks.length) return "";
  const need = voteNeed(vote.data);
  if (!Number.isInteger(need) || need < 1 || need > blocks.length) return "";
  return need === blocks.length ? `All ${formatCount(need)} up` : `At least ${formatCount(need)} of ${formatCount(blocks.length)} up`;
}

// The fix a result's or check's warning offers ("Make it 1 of 2"): the check's vote node
// (validation.vote_nodes, the same rule and words as the warning) that needs all of its inputs
// and says exactly this; ``{ id, inputs }`` or null.
export function voteFixFor(message, voteNodes) {
  const v = (voteNodes || []).find((x) => x?.kind === "all_must_work" && x.message === message);
  return v && v.id ? { id: v.id, inputs: v.inputs } : null;
}

// A vote node's own name, or null: the server stamps an unnamed node's id as its label when the
// diagram is saved ("k7"), which is no name to show anyone (EDU-J04).
// Only an id the builder makes up counts ("k7"): a sheet's own id ("Z5", "A") is the point's name.
const MADE_ID = /^k\d+$/;
export function voteLabel(id, data) {
  const label = String(data?.label ?? "").trim();
  return label && !(label === id && MADE_ID.test(id)) ? label : null;
}

// What an unnamed vote node says it is, in plain words with the textbook's k of n beside MooN:
// "Voting node: 2 of 3 must work".
export function voteWords(need, inputs) {
  return `Voting node: ${Number.isFinite(need) ? need : "M"} of ${inputs || "N"} must work`;
}

// The junction dot's tooltip (a vote node needing 1): what it is and how to make it a k of n
// (EDU-J03: the dot was the way to a 2-of-3 and said nothing). ``editable`` adds the how.
export function junctionTip(label, inputs, editable = true) {
  return [
    label,
    `Junction (voting node: any 1${inputs ? ` of ${inputs}` : ""} must work): merges branches back into one path.`,
    editable ? "Double-click to set how many must work, e.g. 2 of 3." : null,
  ].filter(Boolean).join("\n");
}
