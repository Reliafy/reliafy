// A block diagram's blocks in words, a line each, as its picture shows them: for a table beside it, where
// a phone's reader can read them, and for saying which blocks two designs don't share.
import { blockUnit, lifeLine, repairLine } from "./components/rbdModelText.js";
import { NOT_BLOCKS } from "./rbdGraph.js";
import { standbyCounts, standbyWaiting } from "./standbyWords.js";

function lifeOf(node, unit, repairable) {
  const data = node.data || {};
  const kind = data.kind || node.type;
  if (kind === "subsystem") return data.rbd?.name || "no diagram chosen";
  const n = Number(data.n) > 1 && (kind === "parallel" || kind === "series") ? Number(data.n) : null;
  const units = kind === "standby" ? [standbyCounts(data), standbyWaiting(data)].filter(Boolean).join(" · ") : n ? `${n} in ${kind}` : null;
  const life = data.model ? lifeLine(data.model, blockUnit(data.model, unit), { repairable }) + (n || units ? " each" : "")
    : data.state === "working" ? "never fails" : "no failure data";
  const repair = !repairable ? null : data.instant_repair ? "repaired instantly" : repairLine(data.repair, unit) || null;
  return [units, life, repair].filter(Boolean).join(" · ");
}

// [{ id, name, life, source }], in the order they're drawn, a block drawn twice once. ``source``: where its
// figures came from, as typed on the block, or "".
export function blockList(graph) {
  return (graph?.nodes || []).filter((n) => !NOT_BLOCKS.has(n.type) && !n.data?.repeat_of).map((n) => ({
    id: n.id, name: n.data?.label || "Block", life: lifeOf(n, graph.unit || "", !!graph.repairable), source: n.data?.model_source || "",
  }));
}

// The blocks that aren't the same in every design, matched by name: [{ name, cells }], a design a cell,
// null where it has no such block. Nothing for designs with every block alike, or with none alike (two
// systems, not two versions of one).
export function blocksThatDiffer(graphs) {
  const lists = graphs.map(blockList);
  const names = [...new Set(lists.flatMap((l) => l.map((b) => b.name)))];
  const differ = names.map((name) => ({ name, cells: lists.map((l) => l.filter((b) => b.name === name).map((b) => b.life).join("; ") || null) }))
    .filter((row) => new Set(row.cells).size > 1);
  return differ.length < names.length ? differ : [];
}
