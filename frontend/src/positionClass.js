// A position's class (Nov 2026). A position built from a product's design is of
// its design position's class: shown by the product and the path down to it
// ("UAV › Propulsion › Motor 1", following renames), and named to the server by
// a stable key ("design:<id>"). Any other position's class is its free text.
// Tree rows carry `class_key` and `class_label` only for a design class; a
// position read carries `class` ({position_class, class_key, design_position_id,
// product}); the class reads carry `class_key` beside `position_class`.

// The key to group by and to pass to the class reads ("" with no class).
import { formatCount } from "./format.js";
export function classKey(ref) {
  return ref?.class_key || ref?.class?.class_key || (ref?.position_class || "").trim();
}

// The class as shown ("" with none).
export function classLabel(ref) {
  return ref?.class_label || ref?.class?.position_class || (ref?.position_class || "").trim();
}

// Whether the class comes from a product's design (then the free-text class isn't offered).
export function isDesignClass(ref) {
  return classKey(ref).startsWith("design:");
}

const many = (n, one, more) => `${formatCount(n)} ${n === 1 ? one : more}`;

// "Built as 2 positions": the heading over a design position's built positions.
export function builtAsTitle(n) {
  return n ? `Built as ${many(n, "position", "positions")}` : "Not built yet";
}

// "Carried as 2 locations": the heading over a design location's copies on built units.
export function carriedAsTitle(n) {
  return n ? `Carried as ${many(n, "location", "locations")}` : "Not carried yet";
}

// A tree row's class fields, to pass on with a position ({id, name, ...}) to the panes
// that read its class (fitting a class model, a strategy's costs).
export function classFields(ref) {
  return {
    position_class: ref?.position_class || "",
    ...(ref?.class_key ? { class_key: ref.class_key, class_label: ref.class_label || "" } : {}),
  };
}

// Typing a class the workspace already has joins it, with its costs: said under the box, so a new
// position never takes on another's costs silently. `classes`: the workspace's (GET classes);
// "" for a new name or a design class. "Joins the class Dredge impeller (1 position): failure
// $14,000, planned $3,000 apply here too. Type another name for a class of its own."
export function classJoinText(classes, value) {
  const name = String(value || "").trim();
  if (!name) return "";
  const c = (classes || []).find((x) => !String(x.class_key || "").startsWith("design:")
    && String(x.position_class || "").trim() === name);
  if (!c) return "";
  const money = (v) => `$${formatCount(v)}`;
  const costs = c.costs || {};
  const parts = [
    costs.failure_cost != null && `failure ${money(costs.failure_cost)}`,
    costs.planned_cost != null && `planned ${money(costs.planned_cost)}`,
    c.replacement_cost != null && `replacement ${money(c.replacement_cost)}`,
  ].filter(Boolean);
  const n = Number(c.positions) || 0;
  const used = n ? ` (${n} position${n === 1 ? "" : "s"})` : "";
  return `Joins the class ${name}${used}: ${parts.length ? `${parts.join(", ")} apply here too` : "no costs set yet"}. `
    + "Type another name for a class of its own.";
}
