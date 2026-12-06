// The group-sequential comparison's stopping-boundaries table (DES-J11): each column at one set of
// decimals, so the figures line up and read alike, and a true minus on every negative z. Pure, so
// `node --test` covers it.
import { SMALL_FLOOR, formatDecimals, formatFixed, formatPercentDecimals } from "./format.js";

// A nominal p at 4 decimals; anything above 0 below 0.0001 reads "< 0.0001".
function pText(p) {
  if (p == null || !Number.isFinite(Number(p))) return "—";
  const v = Number(p);
  return v > 0 && v < SMALL_FLOOR ? "< 0.0001" : formatDecimals(v, { min: 4, max: 4 });
}

// A row's cells as text: { look, events, efficacyHr, efficacyZ, p, futilityHr, futilityZ,
// crossWith, crossWithout, endWith, endWithout }. Hazard ratios at 3 decimals, z at 2, chances
// as percentages at 1 decimal.
export function boundaryCells(r) {
  const chance = (v) => formatPercentDecimals(v, { decimals: 1 });
  return {
    look: String(r.look),
    events: formatDecimals(r.events, { max: 0 }),
    efficacyHr: formatFixed(r.efficacy_hazard_ratio, { decimals: 3 }),
    efficacyZ: formatFixed(r.efficacy_z, { decimals: 2 }),
    p: pText(r.efficacy_p),
    futilityHr: formatFixed(r.futility_hazard_ratio, { decimals: 3 }),
    futilityZ: formatFixed(r.futility_z, { decimals: 2 }),
    crossWith: chance(r.efficacy_with_change),
    crossWithout: chance(r.efficacy_no_change),
    endWith: chance(r.stop_with_change),
    endWithout: chance(r.stop_no_change),
  };
}
