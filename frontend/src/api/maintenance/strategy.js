import { qs, request } from "../core.js";

// A work package strategy (Reliafy Maintenance; the Explorer's Maintenance › Strategy view): every
// live top package on the asset a position is in, longest interval first, with its window and its
// links to the others (covers, joins, needs), and flags about those links. No dates.
export function getPackageStrategy(positionId) {
  return request(`/api/maintenance/packages/strategy${qs({ position_id: positionId })}`);
}
