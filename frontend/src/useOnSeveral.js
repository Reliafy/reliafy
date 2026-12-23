import { formatCount } from "./format.js";

// Use on several positions… (#1011): one saved life model (a supplier's MTBF, a data sheet's
// Weibull) attached to many positions at once: eight motors, four landing legs. Pure: the
// positions it can go on, the name match, and the words. The pane is UseOnSeveralPane.jsx.

// A name pattern to a test: "Motor *" (a * is any text, the whole name matched) or plain words (a
// name containing them); case doesn't matter. Blank matches every name.
export function nameMatcher(pattern) {
  const p = String(pattern || "").trim().toLowerCase();
  if (!p) return () => true;
  if (!p.includes("*")) return (name) => String(name || "").toLowerCase().includes(p);
  const re = new RegExp(`^${p.split("*").map((s) => s.replace(/[.+?^${}()|[\]\\]/g, "\\$&")).join(".*")}$`);
  return (name) => re.test(String(name || "").trim().toLowerCase());
}

// The positions in the tree it can go on, in tree order: [{id, name, path, has}]. `rows` is the
// Explorer's row map (each {key, type, parent, kids, ref: {name}}), `top` the keys at the top,
// `links` the models on positions (each {position_id, model_id, model_type}); `has` is true where
// this model is on it already. A design's own product row and anything not a position is left out.
export function placesFor(rows, top, link, links = []) {
  const has = new Set((links || [])
    .filter((l) => l.model_id === link.model_id && l.model_type === link.model_type)
    .map((l) => l.position_id));
  const out = [];
  const walk = (key, trail) => {
    const r = rows.get(key);
    if (!r) return;
    const name = r.ref?.name || "(no name)";
    if (r.type === "pos") out.push({ id: r.key, name, path: trail.join(" › "), has: has.has(r.key) });
    for (const k of r.kids || []) walk(k, r.type === "pos" ? [...trail, name] : trail);
  };
  for (const k of top || []) walk(k, []);
  return out;
}

// The same from the register's flat list of positions ({id, name, parent_id, design}), for a page with no tree on
// it: each asset's under it, in the order given; a design's say so, as what's built from it copies its models.
export function placesFromTree(positions, link, links = []) {
  const rows = new Map();
  for (const p of positions || []) rows.set(p.id, { key: p.id, type: "pos", ref: { name: p.design ? `${p.name} (design)` : p.name }, kids: [] });
  const top = [];
  for (const p of positions || []) (rows.has(p.parent_id) ? rows.get(p.parent_id).kids : top).push(p.id);
  return placesFor(rows, top, link, links);
}

// "Attached Motor life to 8 positions." / "… to Motor 3."
export function attachedText(names, model) {
  if (names.length === 1) return `Attached ${model} to ${names[0]}.`;
  return `Attached ${model} to ${formatCount(names.length)} positions.`;
}
// The button: "Attach to 8 positions", "Attach to Motor 3".
export function attachLabel(picked) {
  if (!picked.length) return "Attach";
  if (picked.length === 1) return `Attach to ${picked[0].name}`;
  return `Attach to ${formatCount(picked.length)} positions`;
}
