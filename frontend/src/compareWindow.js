import { formatCount, formatDecimals, formatNumber, formatRange } from "./format.js";
import { calendarUnit } from "./friendlyTime.js";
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

// How a group's failure rate is quoted: a year's failures as a share of the units for calendar time
// ("1.73%", the annualised failure rate), per million hours for running hours, else per 1,000 or per
// million of the unit. { label, factor, percent }; null with no rate.
const PER_YEAR = { hours: 8766, days: 365.25, weeks: 365.25 / 7, months: 12, years: 1 };
export function rateScale(result) {
  const top = Math.max(0, ...(result.groups || []).map((g) => g.rate?.value || 0));
  if (!top) return null;
  const unit = calendarUnit(result.unit);
  if (unit === "hours") return { label: "Failures per million hours", factor: 1e6 };
  if (unit) return { label: "Failures a year", factor: PER_YEAR[unit] * 100, percent: true };
  const many = top * 1000 >= 0.1 ? 1000 : 1e6;
  return { label: `Failures per ${formatCount(many)} ${result.unit || "time units"}`, factor: many };
}
export function rateText(rate, scale) {
  if (rate?.value == null || !scale) return null;
  const [lo, hi] = (rate.ci || []).map((v) => v * scale.factor);
  const pc = scale.percent ? "%" : "";
  return { value: `${formatNumber(rate.value * scale.factor)}${pc}`, range: hi == null ? "" : `${formatRange(lo, hi)}${pc}` };
}

// How the rows were read, in a line: "Read as 3,396 failed, 116,604 still running (from “failed”), each
// watched from “entry_age_days” (84,067 entered late)."
export function readAsText(r) {
  if (!r) return "";
  const from = r.status_column ? ` (from “${r.status_column}”)`
    : r.cause_column ? ` (a blank “${r.cause_column}” is still running)` : ": every row counted as a failure";
  const many = r.count_column ? `, with “${r.count_column}” units a row` : "";
  const late = r.entry_column ? `, each watched from “${r.entry_column}” (${formatCount(r.entered_late)} entered late)` : "";
  return `Read as ${formatCount(r.failed)} failed, ${formatCount(r.running)} still running${from}${many}${late}.`;
}

// Units the data says were first watched part-way through life, counted from new because "Observed from" was
// cleared: a caution beside the answer, or null.
export function fromNewText(r) {
  const aside = r?.entry_set_aside;
  if (!aside) return null;
  return `${formatCount(aside.entered_late)} units entered late in this data (“${aside.column}”) and are counted here from new, `
    + "as if they had been watched from age 0: failure rates come out lower than they were.";
}

// Failed and still-running units under the status meanings chosen, for the line beside the settings:
// { failed, running, units }. With a count column the units each value stands for (``totals``, the dataset's
// profile), or the rows where it doesn't say, marked by ``units`` false. null while a value has no meaning.
export function statusCounts(values, meaningOf, totals = null, counted = false) {
  const out = { failed: 0, running: 0, units: !counted || !!totals };
  for (const v of values) {
    const m = meaningOf(v.label);
    const k = totals ? Number(totals[v.label] ?? 0) : v.rows;
    if (m === 0) out.failed += k;
    else if (m === 1) out.running += k;
    else return null;
  }
  return out;
}

// Where a reliability chart starts: at 0, or just under the lowest curve when every curve stays above a half.
export function chartFloor(groups) {
  const low = Math.min(1, ...(groups || []).flatMap((g) => g.curve?.R || []));
  return low <= 0.5 ? 0 : Math.floor((low - 0.02) * 10) / 10;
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
    `Failures per unit of time${u}`, "Lower", "Upper",
    "Weibull shape β", "Lower", "Upper", `Weibull scale η${u}`, "Lower", "Upper", `B10 life${u}`, `B10 ${level} one-sided lower${u}`];
  const pair = (d) => [d?.difference, d?.lower, d?.upper];
  const rows = result.groups.map((g) => {
    const w = g.weibull || {};
    return [g.group, g.units, g.failures, g.failed_by_tau, g.failed_by_tau_upper, ...pair(failed[g.group]), g.median, g.rmst, g.rmst_lower,
      g.rmst_upper, ...pair(life[g.group]), g.rate?.value, ...(g.rate?.ci || [null, null]), w.beta, ...(w.beta_ci || [null, null]), w.alpha, ...(w.alpha_ci || [null, null]), w.b10, w.b10_lower]
      .map((v) => v ?? "");
  });
  return [head, ...rows, [], ["Test", "Chi-squared", "Degrees of freedom", "p-value"],
    ...(result.tests || []).map((t) => [t.label, t.statistic, t.dof, t.p_value])];
}
