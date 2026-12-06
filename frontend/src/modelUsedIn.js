// A model page's "Used in" (ANA-RET-01, NEW-J16, Dec 2026): where the model is used, found by its id
// so a rename keeps them. Groups of links, each { label, items: [{ key, text, to }] }, empty ones
// left out. `uses` is GET /api/models/:id/used-in.
import { explorerPath } from "./assetTree.js";

const KIND = {
  optimal_replacement: "Optimal replacement", failure_finding: "Failure finding", compare_two: "Two-model comparison",
  calendar_replacement: "Shutdown calendar", overhaul_replace: "Overhaul and replace",
};

export function usedInGroups(uses) {
  if (!uses) return [];
  const groups = [
    { label: "RBDs", items: (uses.rbds || []).map((r) => ({
      key: `rbd-${r.id}`, to: `/systems/b/${r.id}`,
      text: `${r.name} (${r.blocks.length === 1 ? r.blocks[0] : `${r.blocks.length} blocks`})` })) },
    { label: "Positions", items: (uses.positions || []).map((p) => ({
      key: `pos-${p.id}`, to: explorerPath("positions", { root: p.top_id, sel: p.id, tab: "models" }),
      text: p.top && p.top !== p.name ? `${p.name} (${p.top})` : p.name })) },
    { label: "Fleet forecasts", items: (uses.fleets || []).map((f) => ({ key: `fleet-${f.id}`, to: `/forecasts/${f.id}`, text: f.name })) },
    { label: "Saved analyses", items: (uses.analyses || []).map((a) => ({
      key: `sa-${a.id}`, to: `/strategy/analyses/${a.id}`, text: KIND[a.kind] ? `${a.name} (${KIND[a.kind]})` : a.name })) },
  ];
  return groups.filter((g) => g.items.length);
}
