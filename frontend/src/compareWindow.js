import { formatCount, formatDecimals, formatNumber, formatRange, formatWithUnit, roundSig, roundSigToward } from "./format.js";
import { unitInText } from "./components/unitText.js";
import { calendarUnit } from "./friendlyTime.js";
import { ciPct } from "./levels.js";
// Compare groups: the age the groups are compared up to and why, in words. By default it's as far as
// every group's curve still has data: the last time seen in the group whose data ends first. ("Up to",
// never "window": in inspection data that's a unit's own, between two inspections.)

// ``window`` is that age formatted with its unit ("1,233 cycles").
export function windowText(result, window) {
  const g = result.tau_group;
  const ends = g != null ? ` the last time seen in group ${g}, whose data ends first` : "";
  const past = g != null ? `Past it, group ${g}'s curve has no data${result.windows ? "" : ", so averages over longer would be guesses"}.`
    : "Past it, a group's curve has no data.";
  if (result.tau_source === "auto") {
    return `Compared up to ${window}, set automatically:${ends || " the shortest group's last time"}. ${past}`;
  }
  if (result.tau_source === "capped") {
    return `Compared up to ${window}: the age you typed was longer, so it was cut to${ends || " the shortest group's last time"}. ${past}`;
  }
  return `Compared up to ${window}, as you set it.${result.windows ? "" : " Average lives count time up to it only."}`;
}

// The age half of all the units had failed by, every group's curve weighted by its units: an age to compare at
// when the groups are watched until nearly all have failed (or hardly any). To three figures, as it's typed in
// for you; null when half never failed while every group still had data, or it's the age compared up to already.
export function halfFailedAt(result) {
  const groups = (result?.groups || []).filter((g) => g.curve?.x?.length && g.units);
  const units = groups.reduce((n, g) => n + g.units, 0);
  if (!units) return null;
  const end = Math.min(...groups.map((g) => g.curve.x[g.curve.x.length - 1]));
  const ages = [...new Set(groups.flatMap((g) => g.curve.x))].sort((a, b) => a - b);
  const lastStep = (g, t) => g.curve.R[Math.max(0, g.curve.x.findLastIndex((v) => v <= t))];
  const at = ages.find((t) => t > 0 && groups.reduce((sum, g) => sum + g.units * lastStep(g, t), 0) / units <= 0.5);
  if (at == null || at > end) return null;
  const up = roundSigToward(at, 3, "up"); // up, so half have failed by the rounded age too
  const age = up > end ? at : up;
  return age === roundSig(result.tau, 3) ? null : age;
}

// Each group's own Weibull over its curve, as dashes of the group's colour (compare_groups' ``weibull``): drawn
// while there are few enough groups to read.
export const FITS_SHOWN = 4;
export function weibullTraces(result, colorOf) {
  const groups = result?.groups || [];
  if (groups.length > FITS_SHOWN) return [];
  return groups.filter((g) => g.weibull?.alpha > 0 && g.weibull?.beta > 0 && g.curve?.x?.length).map((g) => {
    const end = g.curve.x[g.curve.x.length - 1];
    const x = Array.from({ length: 101 }, (_, i) => (end * i) / 100);
    return { x, y: x.map((t) => Math.exp(-((t / g.weibull.alpha) ** g.weibull.beta))), type: "scatter", mode: "lines",
      name: `${g.group}: Weibull`, showlegend: false, line: { color: colorOf[g.group], width: 1.5, dash: "dash" },
      hovertemplate: `${g.group}, its Weibull<br>t = %{x:,.4~g}<br>R = %{y:.3f}<extra></extra>` };
  });
}

// The fraction failed by the age compared up to, as labelled numbers.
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

// How the fraction failed's ranges were worked out, said under the table. A curve at 0% or 100% has no spread of
// its own (Greenwood's variance is 0), so those groups take the exact binomial's.
export function rangeMethod(result) {
  const exact = (result.groups || []).filter((g) => g.failed_by_tau_exact).map((g) => g.group);
  return `interval from Greenwood's variances${exact.length
    ? `; ${exact.join(", ")}: none or all failed by then, so exact binomial (Clopper–Pearson) bounds` : ""}.`;
}

// Three groups or more (ANA-NRP-31): the differences from the reference are each pair's own
// interval, not adjusted for the number of comparisons; said under the table.
export const UNADJUSTED_NOTE = "Differences: each pair on its own, not adjusted for multiple comparisons.";

// An age typed in reads back as it was typed ("1,826"); one found in the data to three figures.
export const tauNumber = (result) => formatNumber(result.tau, { sig: result.tau_source === "given" ? 6 : 3 });

// The pairs where the group that fails faster changes with age (the server's ``swaps``), in words: a log-rank
// test adds the two halves up, so such a pair can have a large p-value and very different lives.
const swapAt = (s, unit) => formatWithUnit(s.at, unit);
export const swapText = (s, unit = "") => `${s.a} vs ${s.b}: ${s.faster_before} fails faster up to ${swapAt(s, unit)}, ${s.faster_after} after`;
export const swapCell = (s, unit = "") => (s ? `at ${swapAt(s, unit)}: ${s.faster_before} before, ${s.faster_after} after` : "—");

// Each pair's log-rank test with Holm's adjustment, as table rows: [{key, pair, chi2, p, adjusted, swap}].
export function pairwiseRows(result, fmtP, fmtN) {
  const swap = Object.fromEntries((result?.swaps || []).map((s) => [`${s.a}|${s.b}`, s]));
  return (result?.pairwise?.pairs || []).map((x) => ({
    key: `${x.a}|${x.b}`, pair: `${x.a} vs ${x.b}`, chi2: fmtN(x.statistic), p: fmtP(x.p_value), adjusted: fmtP(x.p_adjusted),
    swap: swapCell(swap[`${x.a}|${x.b}`], unitInText(result.unit || "")),
  }));
}

// A p-value to three places while a third can matter ("0.033", "< 0.001"), two above a tenth ("0.42").
export const pText = (p) => (p == null ? "—" : p < 0.001 ? "< 0.001" : formatDecimals(p, { min: p < 0.1 ? 3 : 2, max: p < 0.1 ? 3 : 2 }));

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
  if (r.found_failed_column) {
    const exact = r.exact_column ? `; an age in “${r.exact_column}” is exact` : "";
    return `Read as ${formatCount(r.failed)} found failed between “${r.last_working_column}” and “${r.found_failed_column}”, `
      + `${formatCount(r.running)} still running${exact}${r.count_column ? `, with “${r.count_column}” units a row` : ""}.`;
  }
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

// What was compared, in a line over a phone's answer, whose settings are folded away: "months by supplier,
// failed or running from still_in_service".
export const askedText = ({ timeCol, endCol, groupCol, censorCol }) =>
  `${timeCol}${endCol ? ` to ${endCol}` : ""} by ${groupCol}${censorCol ? `, failed or running from ${censorCol}` : ""}`;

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

// The 90% band round a group's curve, { x, lower, upper }; null for a curve with none (inspection windows), or
// among many groups, whose bands would only cover each other.
const MOST_BANDS = 3;
export function curveBand(group, count) {
  const { x = [], lower, upper } = group.curve || {};
  if (count > MOST_BANDS || !lower || !upper) return null;
  const at = x.map((_, i) => i).filter((i) => lower[i] != null && upper[i] != null);
  return at.length < 2 ? null : { x: at.map((i) => x[i]), lower: at.map((i) => lower[i]), upper: at.map((i) => upper[i]) };
}

// What the chart draws, in words: the steps, their bands and the Weibulls, whichever are there; "" for many
// groups, whose curves are alone.
export function chartNote(result, bands, fits) {
  if (!bands && !fits) return "";
  return `Steps: each group’s own data, no distribution assumed (${result.windows ? "Turnbull" : "Kaplan–Meier"})`
    + `${bands ? `, with its ${ciPct(result)} two-sided band` : ""}.${fits ? " Dashes: a Weibull fitted to that group alone, hidden where it follows the steps." : ""}`;
}

// Where a reliability chart starts: at 0, or just under the lowest curve (and its band) when all stay above a half.
export function chartFloor(groups) {
  const drawn = (g) => [...(g.curve?.R || []), ...(curveBand(g, groups.length)?.lower || [])];
  const low = Math.min(1, ...(groups || []).flatMap(drawn));
  return low <= 0.5 ? 0 : Math.floor((low - 0.02) * 10) / 10;
}

// The comparison as a file: one row per group, every range's ends naming their level, the failure rate as the
// page quotes it (percent a year, per million hours), then the tests, each pair's own and where a pair's
// rates swap (csv.js's toCsv takes rows of cells).
export function comparisonRows(result) {
  const u = result.unit ? ` (${result.unit})` : "";
  const level = `${Math.round((result.ci_level ?? 0.9) * 100)}%`;
  const by = `Failed by ${result.tau}${u}`;
  const failed = Object.fromEntries((result.failed_by_tau_differences || []).map((d) => [d.group, d]));
  const life = Object.fromEntries((result.rmst_differences || []).map((d) => [d.group, d]));
  const scale = rateScale(result);
  const rate = scale ? `${scale.label}${scale.percent ? " (% of units)" : ""}` : `Failures per unit of time${u}`;
  const quoted = (v) => (v == null || !scale ? v : v * scale.factor);
  const ranged = (name) => [name, `${name}: ${level} lower`, `${name}: ${level} upper`];
  const head = [result.group_column || "Group", "Units", "Failed", by, `${by}: ${level} one-sided upper`,
    ...ranged(`${by}, difference from ${result.reference}`), ...(result.windows ? [`Median, from${u}`, `Median, to${u}`] : [`Median${u}`]), ...ranged(`Average life within ${result.tau}${u}`),
    ...ranged(`Average life, difference from ${result.reference}${u}`), ...ranged(rate),
    ...ranged("Weibull shape β"), ...ranged(`Weibull scale η${u}`), `B10 life${u}`, `B10 life${u}: ${level} one-sided lower`,
    `${by}, from the Weibull`, `${by}, from the Weibull: ${level} one-sided upper`];
  const pairs = result.pairwise?.pairs || [];
  const pair = (d) => [d?.difference, d?.lower, d?.upper];
  const rows = result.groups.map((g) => {
    const w = g.weibull || {};
    return [g.group, g.units, g.failures, g.failed_by_tau, g.failed_by_tau_upper, ...pair(failed[g.group]), ...(result.windows ? [g.median_from] : []), g.median, g.rmst, g.rmst_lower,
      g.rmst_upper, ...pair(life[g.group]), quoted(g.rate?.value), ...(g.rate?.ci || [null, null]).map(quoted), w.beta, ...(w.beta_ci || [null, null]), w.alpha, ...(w.alpha_ci || [null, null]), w.b10, w.b10_lower,
      w.failed_by_tau, w.failed_by_tau_upper]
      .map((v) => v ?? "");
  });
  return [head, ...rows, [], ["Test", "Chi-squared", "Degrees of freedom", "p-value"],
    ...(result.tests || []).map((t) => [t.label, t.statistic, t.dof, t.p_value]),
    ...(result.trend ? [[`Log-rank for trend (scores: ${result.trend.scores})`, result.trend.statistic, result.trend.dof, result.trend.p_value]] : []),
    ...(pairs.length ? [[], ["Pair (log-rank)", "Chi-squared", "p-value", `p-value, ${result.pairwise.method}-adjusted`],
      ...pairs.map((p) => [`${p.a} vs ${p.b}`, p.statistic, p.p_value, p.p_adjusted])] : []),
    ...(result.swaps?.length ? [[], ["Failure rates swap", `At${u}`, "Fails faster before", "Fails faster after"],
      ...result.swaps.map((s) => [`${s.a} vs ${s.b}`, s.at, s.faster_before, s.faster_after])] : [])];
}
