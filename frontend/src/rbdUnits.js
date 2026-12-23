// Identical units of a diagram as one number: which blocks are the same unit drawn several times (32
// trains at one vote), and having more or fewer of them. Everything here takes and gives the whole
// graph, one block per unit, as it's saved and calculated.
import { methodOf } from "./ccfModels.js";
import { formatCount } from "./format.js";
import { alikeGroups } from "./rbdAlike.js";
import { STEP_Y, boxOf, copyForAlongside, link, overlap, place } from "./rbdBuilderOps.js";
import { inputCounts } from "./rbdVotes.js";

const NAMES = new Set(["label", "name"]);
// A block's settings, but for its name, as text to compare.
export const own = (data) => JSON.stringify(Object.entries(data || {}).filter(([k]) => !NAMES.has(k)).sort(([a], [b]) => (a < b ? -1 : 1)));

// The groups of blocks that differ in nothing but their names: [{ ids, labels }], in the diagram's order.
// Stricter than "alike" (rbdAlike.js): a pinned state, a position, a serial number or a note of its own
// makes a block one to tell apart. A common cause that couples them all leaves them the same. One drawn
// again elsewhere (a repeated block) or wired to nothing yet isn't one of a group; ``loose``: ids that are,
// whatever their lines.
export function unitGroups({ nodes = [], edges = [], ccf_groups: ccf, ...settings } = {}, loose = new Set()) {
  const alike = alikeGroups({ nodes, edges, ...settings });
  const drawnTwice = new Set(nodes.flatMap((n) => (n.data?.repeat_of ? [n.id, n.data.repeat_of] : [])));
  const wired = new Set(edges.flatMap((e) => [e.source, e.target]));
  const groups = new Map();
  for (const n of nodes) {
    const like = alike.get(String(n.id));
    if (!like || drawnTwice.has(n.id) || !(wired.has(n.id) || loose.has(n.id))) continue;
    const coupled = (ccf || []).flatMap((g, i) => ((g.members || []).includes(n.id) ? [i] : []));
    const key = JSON.stringify([like.ids[0], own(n.data), coupled, n.parentId ?? n.parentNode ?? null]);
    if (!groups.has(key)) groups.set(key, { ids: [], labels: [] });
    groups.get(key).ids.push(n.id);
    groups.get(key).labels.push(n.data?.label || String(n.id));
  }
  return [...groups.values()].filter((g) => g.ids.length > 1);
}

// "Unit 1 to Unit 32"; two are named.
export function unitNames(labels) {
  if (labels.every((l) => l === labels[0])) return labels[0];
  return labels.length <= 2 ? labels.join(" and ") : `${labels[0]} to ${labels[labels.length - 1]}`;
}

// Why the number of units can't be changed on its own, or null: a common cause given as a table for a
// group of this size (alpha factors, MGL letters) says nothing about a group of another.
export function unitsFixed(ids, ccf) {
  const table = (ccf || []).some((g) => (g.members || []).includes(ids[0]) && ["alpha", "mgl"].includes(methodOf(g)));
  return table ? `Their common-cause group's factors are for ${formatCount(ids.length)} units: change the group first.` : null;
}

// The units a voting node is over: every branch into it one of one group, and the whole of the group.
// { ids, labels }, or null when its branches differ, or the number of them can't be changed alone.
export function unitsInto(graph, voteId) {
  const into = graph.edges.filter((e) => e.target === voteId).map((e) => e.source);
  const group = into.length > 1 ? unitGroups(graph).find((g) => g.ids.includes(into[0])) : null;
  if (!group || group.ids.length !== into.length || !into.every((id) => group.ids.includes(id))) return null;
  return unitsFixed(group.ids, graph.ccf_groups) ? null : group;
}

const countInputs = (nodes, edges, ids) => {
  const into = inputCounts(edges);
  return nodes.map((n) => (n.type === "knode" && ids.has(n.id) && n.data?.k !== into[n.id] ? { ...n, data: { ...n.data, k: into[n.id] || 0 } } : n));
};

// A column of units that grew or shrank at its foot, moved so its middle is where it was: level with
// what feeds it and what it feeds. Left alone when they aren't one column, or something is in the way.
function recentred(nodes, before, ids) {
  const units = nodes.filter((n) => ids.has(n.id));
  const xs = new Set([...before, ...units].map((n) => n.position.x));
  const middle = (list) => (Math.min(...list.map((n) => n.position.y)) + Math.max(...list.map((n) => n.position.y))) / 2;
  const dy = xs.size === 1 ? middle(before) - middle(units) : 0;
  if (!dy) return nodes;
  const moved = nodes.map((n) => (ids.has(n.id) ? { ...n, position: { x: n.position.x, y: n.position.y + dy } } : n));
  const others = moved.filter((n) => !ids.has(n.id)).map(boxOf);
  return moved.some((n) => ids.has(n.id) && others.some((b) => overlap(boxOf(n), b))) ? nodes : moved;
}

// The graph with more units like ``ids``: one for each of ``newIds``, a copy of the first, fed by and
// feeding what it does and in the same common-cause group. { nodes, edges, ccf_groups }.
export function addUnits({ nodes, edges, ccf_groups: ccf = [] }, ids, newIds) {
  const first = nodes.find((n) => n.id === ids[0]);
  const before = nodes.filter((n) => ids.includes(n.id));
  if (!first || !newIds.length) return { nodes, edges, ccf_groups: ccf };
  const wires = edges.filter((e) => e.source === first.id || e.target === first.id);
  const taken = new Set(edges.map((e) => e.id));
  let foot = before.reduce((a, n) => (n.position.y > a.position.y ? n : a));
  let out = nodes;
  const added = [];
  for (const id of newIds) {
    const copy = copyForAlongside(out, first.id, id);
    if (first.data?.state) copy.data.state = first.data.state; // pinned with the rest: still one of them
    const spot = place(out, copy, { x: foot.position.x, y: foot.position.y + STEP_Y });
    foot = { ...copy, position: spot.position, selected: !!first.selected };
    out = [...out, foot];
    added.push(...wires.map((e) => (e.source === first.id ? link(e, id, e.target, taken) : link(e, e.source, id, taken))));
  }
  const nextEdges = [...edges, ...added];
  const all = new Set([...ids, ...newIds]);
  return {
    nodes: recentred(countInputs(out, nextEdges, new Set(wires.map((e) => e.target))), before, all),
    edges: nextEdges,
    ccf_groups: ccf.map((g) => ((g.members || []).includes(first.id) ? { ...g, members: [...g.members, ...newIds] } : g)),
  };
}

// The graph with only the first ``keep`` of the units ``ids``: the last ones, their wires and their
// places in a common-cause group (one left with a single member goes). { nodes, edges, ccf_groups }.
export function dropUnits({ nodes, edges, ccf_groups: ccf = [] }, ids, keep) {
  const gone = new Set(ids.slice(Math.max(1, keep)));
  if (!gone.size) return { nodes, edges, ccf_groups: ccf };
  const cut = edges.filter((e) => gone.has(e.source) || gone.has(e.target));
  const nextEdges = edges.filter((e) => !cut.includes(e));
  const before = nodes.filter((n) => ids.includes(n.id));
  const left = nodes.filter((n) => !gone.has(n.id));
  return {
    nodes: recentred(countInputs(left, nextEdges, new Set(cut.map((e) => e.target))), before, new Set(ids.slice(0, Math.max(1, keep)))),
    edges: nextEdges,
    ccf_groups: ccf.some((g) => (g.members || []).some((m) => gone.has(m)))
      ? ccf.map((g) => ({ ...g, members: (g.members || []).filter((m) => !gone.has(m)) })).filter((g) => g.members.length > 1) : ccf,
  };
}
