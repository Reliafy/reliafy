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

// A difference's interval in points: "1.59 to 16.5 points" (signs kept); ``unit`` "" beside a difference that says it.
export function pointsRange(lo, hi, unit = " points") {
  if (lo == null || hi == null) return "—";
  const one = (v) => `${v < 0 ? "−" : ""}${sig3(Number(v) * 100)}`;
  return `${one(lo)} to ${one(hi)}${unit}`;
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

// The comparison as a file: one row per group, then the tests (csv.js's toCsv takes rows of cells).
export function comparisonRows(result) {
  const u = result.unit ? ` (${result.unit})` : "";
  const level = `${Math.round((result.ci_level ?? 0.9) * 100)}%`;
  const by = `Failed by ${result.tau}${u}`;
  const failed = Object.fromEntries((result.failed_by_tau_differences || []).map((d) => [d.group, d]));
  const life = Object.fromEntries((result.rmst_differences || []).map((d) => [d.group, d]));
  const head = [result.group_column || "Group", "Units", "Failed", by, `${by}: ${level} one-sided upper`,
    `Difference from ${result.reference}`, "Lower", "Upper", `Median${u}`, `Average life within ${result.tau}${u}`, "Lower", "Upper",
    `Difference from ${result.reference}${u}`, "Lower", "Upper",
    "Weibull shape β", "Lower", "Upper", `Weibull scale η${u}`, "Lower", "Upper", `B10 life${u}`, `B10 ${level} one-sided lower${u}`];
  const pair = (d) => [d?.difference, d?.lower, d?.upper];
  const rows = result.groups.map((g) => {
    const w = g.weibull || {};
    return [g.group, g.units, g.failures, g.failed_by_tau, g.failed_by_tau_upper, ...pair(failed[g.group]), g.median, g.rmst, g.rmst_lower,
      g.rmst_upper, ...pair(life[g.group]), w.beta, ...(w.beta_ci || [null, null]), w.alpha, ...(w.alpha_ci || [null, null]), w.b10, w.b10_lower]
      .map((v) => v ?? "");
  });
  return [head, ...rows, [], ["Test", "Chi-squared", "Degrees of freedom", "p-value"],
    ...(result.tests || []).map((t) => [t.label, t.statistic, t.dof, t.p_value])];
}
