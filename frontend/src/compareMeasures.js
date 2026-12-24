// The figures a comparison gives for each group, once, for both ways its table is laid out: a column for each group
// when there are two or three (every figure in sight, on a phone too), a row for each when there are more.
import { LEVEL_TEXT, ciPct } from "./levels.js";
import { medianText } from "./compareInspections.js";
import { failedPct, pointsRange, pointsText, rateScale, rateText } from "./compareWindow.js";
import { formatCount, formatNumber, formatRange } from "./format.js";

const MOST_ACROSS = 3;
export const groupsAcross = (result) => (result?.groups || []).length <= MOST_ACROSS;

const REFERENCE = { value: "reference", quiet: true };
const four = (v) => formatNumber(v, { sig: 4 });

// [{ key, head, sub, against, cell(group) → { value, range, quiet } }]. ``upTo`` is the age the groups are compared up to, with its
// unit ("24 months"); ``against`` marks a difference from the reference group, whose name the caller may let be chosen.
export function groupMeasures(result, upTo) {
  const u = result.unit ? ` (${result.unit})` : "";
  const ci = `(${ciPct(result)} CI)`;
  const found = !!result.windows; // failures found at inspections: no exact ages, so no average life
  const share = result.groups.some((g) => g.failed_by_tau != null);
  const by = (list) => Object.fromEntries((list || []).map((d) => [d.group, d]));
  const shares = by(result.failed_by_tau_differences);
  const lives = by(result.rmst_differences);
  return [
    { key: "units", head: "Units", cell: (g) => ({ value: formatCount(g.units) }) },
    { key: "failed", head: "Failed", cell: (g) => ({ value: formatCount(g.failures) }) },
    share && { key: "share", head: `Failed by ${upTo}`, sub: `(${LEVEL_TEXT} upper, one-sided)`,
      cell: (g) => ({ value: failedPct(g.failed_by_tau), range: g.failed_by_tau_upper == null ? "" : `≤ ${failedPct(g.failed_by_tau_upper)}` }) },
    share && { key: "share-vs", head: `Failed by ${upTo}, vs ${result.reference}`, sub: ci,
      cell: (g) => {
        const d = shares[g.group];
        return d ? { value: pointsText(d.difference), range: d.lower == null ? "" : pointsRange(d.lower, d.upper, "") } : REFERENCE;
      } },
    { key: "median", head: `Median${u}`, cell: (g) => ({ value: medianText(g) }) },
    !found && { key: "life", head: `Average life within ${upTo}`, sub: ci,
      cell: (g) => ({ value: four(g.rmst), range: formatRange(g.rmst_lower, g.rmst_upper, four) }) },
    !found && { key: "life-vs", head: `Average life vs ${result.reference}`, sub: ci, against: true,
      cell: (g) => {
        const d = lives[g.group];
        return d ? { value: `${d.difference > 0 ? "+" : ""}${formatNumber(d.difference)}`.replace("-", "−"), range: formatRange(d.lower, d.upper) } : REFERENCE;
      } },
  ].filter(Boolean);
}

// Each group's failure rate and a Weibull of its own rows, or [] when no group has one. Its fraction failed by the
// age compared up to is the model's, beside the curve's own in the other table: the two are close, not equal.
export function weibullMeasures(result, upTo) {
  if (!result.groups.some((g) => g.weibull)) return [];
  const u = result.unit ? ` (${result.unit})` : "";
  const ci = `(${ciPct(result)} CI)`;
  const scale = rateScale(result);
  const range = (v) => (v?.length === 2 ? formatRange(v[0], v[1]) : "");
  const fit = (cell) => (g) => (!g.weibull || g.weibull.reason ? { value: "—" } : cell(g.weibull));
  return [
    result.groups.some((g) => g.weibull?.failed_by_tau != null) && { key: "share", head: `Failed by ${upTo}, Weibull`, sub: `(${LEVEL_TEXT} upper, one-sided)`,
      cell: fit((w) => ({ value: failedPct(w.failed_by_tau), range: w.failed_by_tau_upper == null ? "" : `≤ ${failedPct(w.failed_by_tau_upper)}` })) },
    scale && { key: "rate", head: scale.label, sub: ci, cell: (g) => rateText(g.rate, scale) || { value: "—" } },
    { key: "beta", head: "Shape β", sub: ci, cell: fit((w) => ({ value: formatNumber(w.beta), range: range(w.beta_ci) })) },
    { key: "alpha", head: `Scale η${u}`, sub: ci, cell: fit((w) => ({ value: formatNumber(w.alpha), range: range(w.alpha_ci) })) },
    { key: "b10", head: `B10 life${u}`, sub: `(${LEVEL_TEXT} lower, one-sided)`,
      cell: fit((w) => ({ value: formatNumber(w.b10), range: w.b10_lower == null ? "" : `≥ ${formatNumber(w.b10_lower)}` })) },
  ].filter(Boolean);
}

// Why a group has no Weibull (too few failures), said under the table: "B: needs …".
export const noWeibull = (result) => result.groups.filter((g) => g.weibull?.reason).map((g) => `${g.group}: ${g.weibull.reason}`);
