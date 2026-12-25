// The per-demand panel's words (components/PerDemandPanel.jsx).
import { formatBound, formatPercentDecimals } from "./format.js";

// A chance per demand to its precision: two decimals near 0 or 1, else one.
export const demandPct = (v) => formatPercentDecimals(v, { decimals: v > 0.99 || v < 0.01 ? 2 : 1 });

// A success run (no failures in n demands): the exact one-sided lower bound on
// the reliability at the level asked for, with no point value. The observed
// 100% would read as "certain", so the bound stands alone in the bracket form
// (docs/design-system/components/format.md): "(at least 97.7%, 90% one-sided)".
export function successRunReliability(rLower, level) {
  return formatBound(null, { lower: demandPct(rLower) }, { side: "lower", level, form: "bracket" });
}
