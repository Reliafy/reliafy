// What the other software growth models fitted to the same data say, beside the chosen one: the server's
// `faults.others` (faults left, when 95% are found) and `others` on a release time. Two of them an AIC point
// apart can leave very different numbers of faults. Pure, tested in otherGrowth.test.js.
import { formatNumber, formatWithUnit } from "./format.js";

// "Inflection S-shaped (NHPP)" → "Inflection S-shaped"
export const growthName = (name) => String(name || "").replace(/ \((NHPP|fault count)\)$/, "");

// An AIC against this model's: "AIC +10.3", "AIC −1.47".
export function aicAgainst(delta) {
  if (!Number.isFinite(delta)) return "";
  const v = formatNumber(Math.abs(delta), { sig: 3 });
  return `AIC ${delta === 0 ? "" : delta > 0 ? "+" : "−"}${v}`;
}

// The Faults card's rows: { key, label, value, bound }.
export function otherGrowthFacts(faults, unit = "") {
  return (faults?.others || []).map((o) => ({
    key: o.id,
    label: growthName(o.name),
    value: o.reason ? "—" : o.remaining == null ? "no total" : `${formatNumber(o.remaining, { sig: 3 })} left`,
    bound: o.reason || [o.found_by != null && `95% found by ${formatWithUnit(o.found_by, unit)}`, aicAgainst(o.delta)].filter(Boolean).join(" · "),
  }));
}

// A release time's rows: { id, name, aic, time, cost, left }, null where that model has no best time.
export function otherReleases(result) {
  return (result?.others || []).map((o) => ({
    id: o.id, name: growthName(o.name), aic: aicAgainst(o.delta).replace("AIC ", ""), time: o.time ?? null, cost: o.cost ?? null, left: o.left ?? null,
  }));
}
