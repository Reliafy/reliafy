// The planned/unplanned downtime split of two compared repairable diagrams (MNE-AVL-01), as the
// rows of Compare with…'s table: each design's unplanned, planned and total downtime as a share of
// the time, with the time a year where the diagram's unit is a time, and the difference (B − A).
import { formatWithUnit } from "./format.js";
import { pointsAt } from "./components/availabilityPrecision.js";
import { shareWithYearly } from "./rbdDowntimeRisk.js";
import { unitInText } from "./components/unitText.js";

const PARTS = ["unplanned", "planned", "total"];

// The signed difference: "+0.024 points · +2.1 hours a year".
function diffText(v, perYear, unit) {
  if (v == null || !Number.isFinite(v)) return "—";
  const pts = `${pointsAt(v, 3)} points`;
  if (!(perYear > 0)) return pts;
  const h = v * perYear;
  const sign = h > 0 ? "+" : h < 0 ? "−" : "";
  return `${pts} · ${sign}${formatWithUnit(Math.abs(h), unitInText(unit || ""))} a year`;
}

// null unless both designs carry an exact long-run split.
export function downtimeSplitRows(comparison, unit) {
  const a = comparison?.designs?.a?.downtime;
  const b = comparison?.designs?.b?.downtime;
  if (!a || !b) return null;
  const perYear = a.units_per_year ?? b.units_per_year ?? null;
  const row = (d) => Object.fromEntries(PARTS.map((k) => [k, shareWithYearly(d[k], d.units_per_year, unit)]));
  return {
    yearly: perYear > 0,
    a: row(a),
    b: row(b),
    diffLabel: "Difference (B − A)",
    diff: Object.fromEntries(PARTS.map((k) => [k, diffText(b[k] - a[k], perYear, unit)])),
  };
}
