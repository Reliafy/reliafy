// Systems › RBDs (views/RbdHome.jsx): the saved diagrams as a tree. A diagram built for another
// carries `parent_id` (GET /api/rbds: a sub-assembly's diagram that Build from what's inside made,
// or a mission's copy of a position's diagram) and is listed under that one, not at the top.
// Each row comes back with `depth` and its `children`; a row whose parent isn't in the list, or one
// caught in a loop, stays at the top, so nothing is ever left out.
export function nestRbds(rows = []) {
  const byId = new Map(rows.map((r) => [r.id, r]));
  const kids = new Map();
  const top = [];
  for (const r of rows) {
    const p = r.parent_id && r.parent_id !== r.id && byId.has(r.parent_id) ? r.parent_id : null;
    if (p) kids.set(p, [...(kids.get(p) || []), r]);
    else top.push(r);
  }
  const reached = new Set();
  const walk = (r, depth) => {
    if (reached.has(r.id)) return null;
    reached.add(r.id);
    return { ...r, depth, children: (kids.get(r.id) || []).map((c) => walk(c, depth + 1)).filter(Boolean) };
  };
  const out = top.map((r) => walk(r, 0)).filter(Boolean);
  for (const r of rows) if (!reached.has(r.id)) out.push(walk(r, 0));
  return out;
}

// A nested row and everything under it, for the list's search: finding "Propulsion" finds the
// drone's diagram it sits under.
export const rbdNames = (r) => [r.name, ...(r.children || []).flatMap(rbdNames)];

// The sub-system picker's rows: the diagrams whose name holds every word typed, sorted by
// name (A to Z) or by when they were last changed (newest first). ``exclude`` is the diagram
// being edited (a diagram can't be its own sub-system).
// ``repairable``: the diagram being edited is repairable, so a non-repairable
// one can't be its sub-system (ANA-RBD-34): each row says its kind, and one
// that can't be used here carries ``reason`` (shown greyed, not pickable).
export const SUBSYSTEM_NOT_REPAIRABLE = "Non-repairable: a repairable diagram needs a repairable sub-system";
export function subsystemRows(rows, { query = "", sort = "updated", exclude = null, repairable = false } = {}) {
  const words = String(query || "").toLowerCase().split(/\s+/).filter(Boolean);
  const out = (rows || []).filter((r) => r && r.id !== exclude
    && words.every((w) => String(r.name || "").toLowerCase().includes(w)))
    .map((r) => ({ ...r, kind: r.repairable ? "Repairable" : "Non-repairable",
                   reason: repairable && !r.repairable ? SUBSYSTEM_NOT_REPAIRABLE : null }));
  const when = (r) => Date.parse(r.updated_at || r.created_at || "") || 0;
  return out.sort(sort === "name"
    ? (a, b) => String(a.name || "").localeCompare(String(b.name || ""), "en", { sensitivity: "base" })
    : (a, b) => when(b) - when(a));
}

// A diagram's blocks: its nodes without Input, Output and its junctions and votes, as the server
// counts them (routers/rbds.py block_count). Three blocks read as 5 in the list of diagrams.
export const blocksIn = (graph) =>
  (graph?.nodes || []).filter((n) => !["input", "output", "knode"].includes(n?.type)).length;
