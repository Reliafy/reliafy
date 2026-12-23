// Every position to choose from (the "Inside" box of New position, Move to a position), as the
// PositionPicker takes them: the tree flattened, each with its depth and the names above it, A to Z
// at every level. From the tree read's rows (getMaintenanceTree), which every account with the asset
// tree has; the overview's own tree is the rest of Maintenance's.
export function positionChoices(rows) {
  const list = rows || [];
  const ids = new Set(list.map((p) => p.id));
  const inside = new Map();
  for (const p of list) {
    const above = ids.has(p.parent_id) ? p.parent_id : null;
    if (!inside.has(above)) inside.set(above, []);
    inside.get(above).push(p);
  }
  const byName = (a, b) => a.name.localeCompare(b.name, "en", { sensitivity: "base" });
  const out = [];
  const walk = (above, depth, path) => {
    for (const p of [...(inside.get(above) || [])].sort(byName)) {
      out.push({ id: p.id, name: p.name, depth, tag: p.tag || "", path });
      walk(p.id, depth + 1, [...path, p.name]);
    }
  };
  walk(null, 0, []);
  return out;
}
