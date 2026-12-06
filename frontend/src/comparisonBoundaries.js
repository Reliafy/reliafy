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

// What the "without the change" crossing column holds (TQE-J05). Without the change, any crossing is a
// false finding. On a two-sided test the boundary is crossed in either direction (a false drop or a false
// rise), so the column adds up to the whole false-finding chance (5% at 95% confidence), not half of it.
// Returns { title, unit, note }: the column heading, its unit line and the sentence for the note.
export function falseFindingColumn(result) {
  const twoSided = (result?.alternative || "two-sided") !== "one-sided";
  const conf = Number(result?.confidence);
  const total = Number.isFinite(conf) && conf > 0 && conf < 1
    ? formatPercentDecimals(1 - conf, { decimals: 1, trim: true }) : null;
  if (twoSided) {
    return {
      title: "Chance of a false finding",
      unit: "without the change, drop or rise",
      note: "Two-sided: without the change, the boundary can be crossed either way (|z| at or above it), so the "
        + `false-finding column counts a false drop and a false rise${total ? ` and adds up to ${total}` : ""}.`,
    };
  }
  return {
    title: "Chance of a false finding for the change",
    unit: "without it",
    note: `One-sided: without the change, the false-finding column counts crossings towards the change only${total ? ` and adds up to ${total}` : ""}.`,
  };
}
