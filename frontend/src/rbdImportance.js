// The rows of an RBD's "Block importance" table, from an availability result:
// one per block, by its label, with the exact measures and (when the
// simulation ran) the simulated criticality.

import { formatNumber } from "./format.js";
import { unitInText } from "./components/unitText.js";

// A block's name from anywhere the result gives one; never its raw id.
export function blockLabel(result, id) {
  const imp = result.importance?.[id];
  if (imp && typeof imp === "object" && imp.label) return imp.label;
  if (result.criticality?.[id]?.label) return result.criticality[id].label;
  const lists = [result.exact?.blocks_by_downtime, result.exact?.per_node, result.per_node,
    result.costs?.blocks];
  for (const list of lists) {
    const hit = (list || []).find((n) => n && String(n.id) === String(id) && n.label);
    if (hit) return hit.label;
  }
  // Last resort: the id as words ("fuel-pump" → "fuel pump").
  return String(id).replace(/[-_]+/g, " ").trim() || "Block";
}

// A shape or spread lever's step holds the model's other parameters, so its mean moves too:
// "48 → 43.7 hours" (rbd_sensitivity.py `mean_moves`).
export function meanMovesText(lever, unit) {
  const [from, to] = lever?.mean_moves || [];
  if (from == null || to == null) return "";
  return `${formatNumber(from, { sig: 3 })} → ${formatNumber(to, { sig: 3 })}${unit ? ` ${unitInText(unit)}` : ""}`;
}

export function importanceRows(result) {
  const imp = result?.importance || {};
  const crit = result?.criticality || {};
  const rows = Object.keys(imp).map((id) => {
    const raw = imp[id];
    // A block with no exact measures (the API says which way it can be had,
    // e.g. "simulation"): named, with a note, never a raw id.
    const i = raw && typeof raw === "object" ? raw : {};
    const c = crit[id] || {};
    return {
      id,
      label: blockLabel(result, id),
      note: raw && typeof raw !== "object" ? "Needs a simulation" : null,
      pinned: i.pinned || null,
      birnbaum: i.birnbaum,
      // Never fall back to the library's success-oriented criticality: under
      // this column's name it would show 100% for every series block.
      crit: i.unavailability_criticality,
      risk_achievement_worth: i.risk_achievement_worth,
      structural: i.structural,
      // No simulation entry means the block never tripped/restored the system.
      failure_criticality: crit[id] ? c.failure_criticality : null,
      restoration_criticality: crit[id] ? c.restoration_criticality : null,
    };
  });
  // A block of n identical units (#1137): one row for the block, never a unit's share repeated
  // per unit. Its share of downtime is the whole block's; the other measures are one unit's
  // (the units are identical, so each unit's are the same).
  const out = [];
  const seen = new Map();
  for (const row of rows) {
    const block = imp[row.id]?.block;
    if (!block || !(block.units > 1)) {
      out.push(row);
      continue;
    }
    if (seen.has(block.id)) continue;
    const merged = {
      ...row,
      id: block.id,
      label: `${block.label || row.label} (${block.units} units)`,
      units: block.units,
      crit: block.unavailability_criticality,
    };
    seen.set(block.id, merged);
    out.push(merged);
  }
  out.sort((a, b) => (b.crit ?? -1) - (a.crit ?? -1) || String(a.label).localeCompare(String(b.label)));
  return out;
}
