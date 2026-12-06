import { formatDecimals } from "./format.js";
// Compare groups: what the average-life window is and why, in words. The
// window is where every group's curve still has data: by default the last
// time seen in the group whose data ends first.

// ``window`` is the formatted window with its unit ("1,233 cycles").
export function windowText(result, window) {
  const g = result.tau_group;
  const ends = g != null ? ` the last time seen in group ${g}, whose data ends first` : "";
  const past = g != null ? `Past it, group ${g}'s curve has no data, so averages over longer would be guesses.`
    : "Past it, a group's curve has no data.";
  if (result.tau_source === "auto") {
    return `Window ${window}, set automatically:${ends || " the shortest group's last time"}. ${past} `
      + "Type a shorter Window to compare over less time.";
  }
  if (result.tau_source === "capped") {
    return `Window ${window}: the one you typed was longer, so it was cut to${ends || " the shortest group's last time"}. ${past}`;
  }
  return `Window ${window}, as you set it. Average lives count time up to it only.`;
}

// The fraction failed by the end of the window, as labelled numbers.
// ``failedPct(0.18384)`` → "18.4%"; ``pointsText(0.09066)`` → "+9.07 points"
// (a difference of two percentages, in percentage points).
const sig3 = (v) => {
  const a = Math.abs(v);
  if (a === 0) return "0";
  const d = Math.max(0, Math.min(6, 2 - Math.floor(Math.log10(a))));
  return formatDecimals(a, { max: d });
};

export function failedPct(f) {
  if (f == null || !Number.isFinite(Number(f))) return "—";
  return `${sig3(Number(f) * 100)}%`;
}

export function pointsText(d, { signed = true } = {}) {
  if (d == null || !Number.isFinite(Number(d))) return "—";
  const p = Number(d) * 100;
  const sign = signed && p > 0 ? "+" : p < 0 ? "−" : "";
  return `${sign}${sig3(p)} points`;
}

// A difference's interval in points: "1.59 to 16.5 points" (signs kept).
export function pointsRange(lo, hi) {
  if (lo == null || hi == null) return "—";
  const one = (v) => `${v < 0 ? "−" : ""}${sig3(Number(v) * 100)}`;
  return `${one(lo)} to ${one(hi)} points`;
}

// Three groups or more (ANA-NRP-31): the differences from the reference are each pair's own
// interval, not adjusted for the number of comparisons; said under the table.
export const UNADJUSTED_NOTE = "Differences: each pair on its own, not adjusted for multiple comparisons.";

// Each pair's log-rank test with Holm's adjustment, as table rows: [{key, pair, chi2, p, adjusted}].
export function pairwiseRows(result, fmtP, fmtN) {
  return (result?.pairwise?.pairs || []).map((x) => ({
    key: `${x.a}|${x.b}`, pair: `${x.a} vs ${x.b}`, chi2: fmtN(x.statistic), p: fmtP(x.p_value), adjusted: fmtP(x.p_adjusted),
  }));
}
