// When a repairable model's MTBF gets to a target: what's typed, the figures and the chart's lines, as Plan ahead
// and Test planning show them. On success or failure trials the clock counts trials, so the target is a
// reliability: 1 less the failures a trial, which is 1 − 1 ÷ MTBF. Pure, tested in mtbfTarget.test.js.
import { formatPercentDecimals, formatPlain, formatRange, formatWithUnit } from "./format.js";
import { levelPct } from "./levels.js";

// The figure and the target's name in a model page's address, so a reload, Back or a link shows the same answer.
export const TARGET_ASKS = Object.freeze({ target: "mtbf_target", beside: "beside" });

const isTrials = (unit) => String(unit || "").trim().toLowerCase() === "trials";

// The words for a clock: the figure, its short form, and the time axis.
export function targetWords(unit) {
  const ut = String(unit || "").trim().toLowerCase();
  return isTrials(unit)
    ? { trials: true, figure: "Reliability, each trial", short: "reliability", axis: "Trials", unit: ut }
    : { trials: false, figure: "MTBF", short: "MTBF", axis: ut ? `Time (${ut})` : "Time", unit: ut };
}

// The target typed, as an MTBF: hours as they are, a reliability in % as the MTBF in trials. null when it can't be.
export function targetMtbf(unit, typed) {
  const v = String(typed ?? "").trim() === "" ? NaN : Number(typed);
  if (!Number.isFinite(v) || v <= 0) return null;
  if (!isTrials(unit)) return v;
  return v < 100 ? 100 / (100 - v) : null;
}

// The target as typed, not rounded.
const TYPED = { sig: 6 };

// An MTBF as the chart's y value, and as words.
export const targetValue = (unit, mtbf) => (mtbf == null ? null : isTrials(unit) ? Math.max(0, 1 - 1 / mtbf) : mtbf);
export function targetText(unit, mtbf, opts = {}) {
  if (mtbf == null || !Number.isFinite(Number(mtbf))) return "—";
  return isTrials(unit) ? formatPercentDecimals(targetValue(unit, mtbf), { decimals: 1 }) : formatWithUnit(mtbf, String(unit || "").toLowerCase(), opts);
}

// A time's two-sided range, said even where it has no upper end: too many of the curves the fit allows never get there.
export function timeRange(ci, res, ut) {
  if (!ci || ci[0] == null) return ci ? `no range: too few of the curves the fit allows get there` : null;
  if (ci[1] == null) return `from ${formatWithUnit(ci[0], ut)}, with no upper end · ${levelPct(res?.level)} two-sided`;
  // Plain figures: an upper end can run to millions of hours, and 1.23e7 reads as a slip.
  return `${formatRange(ci[0], ci[1], formatPlain)}${ut ? ` ${ut}` : ""} · ${levelPct(res?.level)} two-sided`;
}

// The figures beside the chart: [{ label, value, hint }] for StatTile.
export function targetStats(res, unit) {
  if (!res) return [];
  const w = targetWords(unit);
  const { reach } = res;
  const time = w.trials ? "trials" : "test time";
  const when = { label: res.fitted ? `${w.figure} at the end of the data` : `${w.figure} at the end of the plan`,
    value: targetText(unit, res.mtbf_at_end), hint: res.end ? `at ${formatWithUnit(res.end, w.unit)}` : undefined };
  const target = reach && (reach.at == null
    ? { label: `Reaches ${targetText(unit, reach.target, TYPED)}`, value: "Never", hint: reach.reason }
    : { label: `${reach.rising === false ? "Falls to" : "Reaches"} ${targetText(unit, reach.target, TYPED)} at`, value: formatWithUnit(reach.at, w.unit),
      hint: timeRange(reach.ci, res, w.unit) || "from the start" });
  const more = reach?.at != null && reach.more != null && {
    label: w.trials ? "More trials than the data" : `More ${time} than the data`, value: formatWithUnit(reach.more, w.unit),
    hint: reach.more > 0 ? timeRange(reach.more_ci, res, w.unit) : `the data runs to ${formatWithUnit(res.end, w.unit)}` };
  return [target, more, when].filter(Boolean);
}

// This model beside another one (a growth plan beside what the test achieved): { heads, rows: [{ label, values }] }.
export function besideTable(res, other, unit, names) {
  if (!res || !other) return null;
  const w = targetWords(unit);
  const at = (r) => (r.reach?.at == null ? (r.reach ? "Never" : "—") : formatWithUnit(r.reach.at, w.unit));
  const rows = [
    res.end && { label: `${w.figure} at ${formatWithUnit(res.end, w.unit)}`, values: [targetText(unit, res.mtbf_at_end), targetText(unit, other.mtbf_at)] },
    res.reach && { label: `${targetText(unit, res.reach.target, TYPED)} at`, values: [at(res), at(other)] },
  ].filter(Boolean);
  return { heads: names, rows };
}

// The top of the chart: the curve, the target and a range that doesn't squash them (an upper bound can run away).
export function chartTop(res, unit, other = null) {
  const main = Math.max(...[...(res?.curve?.mtbf || []), ...(other?.curve?.mtbf || []), res?.reach?.target ?? 0].filter(Number.isFinite), 0);
  if (targetWords(unit).trials) return 1.02;
  return Math.min(Math.max(main * 1.08, topOf(res) * 1.02), main * 2.2) || 1;
}

const topOf = (res) => Math.max(...(res?.curve?.upper || [0]).filter(Number.isFinite), 0);

// The range's name in the legend, saying so where its top is off the chart.
export function rangeName(res, unit, other = null) {
  const cut = !targetWords(unit).trials && topOf(res) > chartTop(res, unit, other);
  return `${levelPct(res.level)} range${cut ? ", continues above the chart" : ""}`;
}

// The chart as rows for a CSV.
export function targetCsvRows(res, unit, { name = "This model", other = null, otherName = null } = {}) {
  const w = targetWords(unit);
  const c = res?.curve;
  if (!c) return [];
  const v = (m) => (m == null ? "" : targetValue(unit, m));
  const figure = w.trials ? w.figure : `MTBF${w.unit ? ` (${w.unit})` : ""}`;
  const head = [w.axis, `${figure}: ${name}`, ...(c.lower ? ["Lower", "Upper"] : []), ...(other ? [`${figure}: ${otherName || "the other model"}`] : [])];
  return [head, ...c.t.map((t, i) => [t, v(c.mtbf[i]), ...(c.lower ? [v(c.lower[i]), v(c.upper[i])] : []), ...(other ? [v(other.curve.mtbf[i])] : [])])];
}
