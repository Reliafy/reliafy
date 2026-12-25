import { qs, request } from "../core.js";

// A work package strategy (Reliafy Maintenance; the Explorer's Maintenance › Strategy view): every
// live top package on the asset a position is in, longest interval first, with its window and its
// links to the others (covers, joins, needs), its next visits and what becomes of each, and flags about
// those links.
export function getPackageStrategy(positionId) {
  return request(`/api/maintenance/packages/strategy${qs({ position_id: positionId })}`);
}
