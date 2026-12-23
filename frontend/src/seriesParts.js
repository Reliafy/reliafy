// The Calculator's table of a diagram's parts in series (backend/services/rbd_analysis/stages.py): each
// part's name, how many of it must work and its reliability at the time asked, which multiply to the
// system's. Pure, tested in seriesParts.test.js.

const NAMED = 3;

function partName(part, labels) {
  if (part.name) return part.name;
  const names = part.blocks.map((id) => labels[id] || id);
  return names.length > NAMED + 1 ? `${names.slice(0, NAMED).join(", ")} and ${names.length - NAMED} more` : names.join(", ");
}

// "2 of 3"; a block on its own is "1 of 1"; blocks wired in more than one way have no such number.
export function partNeed(part) {
  if (part.of) return `${part.need} of ${part.of}`;
  return part.blocks.length === 1 ? "1 of 1" : "One path through";
}

// [{ key, name, need, r, unit }] (`unit`: one unit's own, where the part is several alike) at the grid's point for ``t`` (its first point where the time doesn't
// matter), or null: no parts, or a time the result wasn't worked out at.
export function seriesPartRows(result, t, { anyTime = false } = {}) {
  const parts = result?.parts;
  if (!parts?.length) return null;
  const i = anyTime ? 0 : (result.time || []).findIndex((x) => Math.abs(x - Number(t)) <= 1e-9 * Math.max(1, Math.abs(x)));
  if (i < 0 || t == null && !anyTime) return null;
  const labels = Object.fromEntries((result.nodes || []).map((n) => [n.id, n.label]));
  return parts.map((p) => ({ key: p.blocks.join("|"), name: partName(p, labels), need: partNeed(p), r: p.sf[i], unit: p.unit_sf?.[i] ?? null }));
}
