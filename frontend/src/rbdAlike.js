// Blocks of a diagram that are alike: the same settings, fed by and feeding the same blocks (32 identical units
// at one vote). Swapping two of them changes nothing, so no one of them is weaker, or better to improve, than
// the rest, and a simulation that ranks them ranks chance. Shown as one row: "any one of the 32".
import { formatCount } from "./format.js";

const OWN = new Set(["label", "name", "position_id", "item_id", "serial", "note"]);

// Map of node id → { ids, labels }: only for blocks with at least one other like them.
export function alikeGroups(graph) {
  const { nodes = [], edges = [], ...rest } = graph || {};
  const settings = JSON.stringify(rest);
  const ends = (id, from, to) => edges.filter((e) => e[from] === id).map((e) => String(e[to])).sort().join("|");
  const groups = new Map();
  for (const n of nodes) {
    if (n.type !== "component" || settings.includes(`"${n.id}"`)) continue; // named in a setting of its own (common cause, say)
    const data = JSON.stringify(Object.entries(n.data || {}).filter(([k]) => !OWN.has(k)).sort(([a], [b]) => (a < b ? -1 : 1)));
    const key = [data, ends(n.id, "target", "source"), ends(n.id, "source", "target")].join("\n");
    if (!groups.has(key)) groups.set(key, { ids: [], labels: [] });
    groups.get(key).ids.push(String(n.id));
    groups.get(key).labels.push(n.data?.label || String(n.id));
  }
  // The units of one block of n identical, which the server ranks one by one ("inv/1" to "inv/4").
  for (const n of nodes) {
    const units = Number(n.data?.n);
    if (!["series", "parallel"].includes(n.type) || !(units > 1)) continue;
    const each = Array.from({ length: units }, (_, i) => i + 1);
    groups.set(`units of ${n.id}`, { ids: each.map((i) => `${n.id}/${i}`), labels: each.map((i) => `${n.data?.label || n.id} ${i}`) });
  }
  return new Map([...groups.values()].filter((g) => g.ids.length > 1).flatMap((g) => g.ids.map((id) => [id, g])));
}

// "any one of the 32 (Unit 1 to Unit 32)"; two or three are named.
export function alikeWords(group) {
  const all = group.labels;
  return `any one of the ${formatCount(all.length)} (${all.length <= 3 ? all.join(", ") : `${all[0]} to ${all[all.length - 1]}`})`;
}

// What to improve's levers with each change to alike blocks once, in the ranking's order and numbered again.
// Of a simulated group it's the middle one that stands for them all: the first would be the luckiest.
export function leversOnce(levers, groups) {
  const kept = new Map();
  for (const lever of levers || []) {
    const group = groups.get(String(lever.block_id));
    const key = group ? `${group.ids[0]} ${lever.lever}` : lever.id;
    if (!kept.has(key)) kept.set(key, { group, rows: [] });
    kept.get(key).rows.push(lever);
  }
  const out = [...kept.values()].map(({ group, rows }) => {
    if (!group || rows.length < 2) return rows[0];
    const own = rows.find((r) => r.cost_to_change || r.limit); // the one a cost or a limit was typed for
    return { ...(own || rows[Math.floor((rows.length - 1) / 2)]), block: alikeWords(group).replace(/^a/, "A"), alike: rows.length };
  });
  const place = new Map((levers || []).map((l, i) => [l.id, i]));
  let rank = 0;
  return out.sort((a, b) => place.get(a.id) - place.get(b.id)).map((r) => (r.rank == null ? r : { ...r, rank: (rank += 1) }));
}
