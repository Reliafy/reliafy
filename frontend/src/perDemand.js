// The per-demand panel's words (components/PerDemandPanel.jsx).
import { formatBound, formatPercentDecimals } from "./format.js";

// A chance per demand to its precision: two decimals near 0 or 1, else one.
export const demandPct = (v) => formatPercentDecimals(v, { decimals: v > 0.99 || v < 0.01 ? 2 : 1 });

// A success run (no failures in n demands): the reliability seen (100%) with its
// exact one-sided lower bound at the level asked for, in the sentence form
// (docs/design-system/components/format.md): "100% (at least 97.73%, 90% one-sided)".
export function successRunReliability(rLower, level) {
  return formatBound(demandPct(1), { lower: demandPct(rLower) }, { side: "lower", level, form: "sentence" });
}
