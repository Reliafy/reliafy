// A fleet forecast's strategy answer, in words and numbers for the card and
// the CSV (FleetStrategy.jsx, fleetCsv.js). Pure, so node --test covers it.

import { formatRange } from "./format.js";
import { formatDate } from "./dates.js";
import { periodAxis, periodBounds, periodLabels, periodRange, periodStep, shortYear, yearDetail } from "./fleetPeriods.js";

const PERIODS_A_QUARTER = { month: 3, months: 3, quarter: 1, quarters: 1, week: 13, weeks: 13 };

// "44–54": a block's 90% range, each end formatted by ``fmt``.
export function rangeText(block, fmt = String) {
  const [lo, hi] = block?.interval || [];
  if (lo == null || hi == null) return null;
  return formatRange(lo, hi, fmt);
}

// The forecast's first year as a budget reads it: { when: "2027–28 (Jul to Jun)", failures, cost } (each a block
// with its range; cost null without one; planned where items are replaced at an age), or null where the horizon is a year or less.
export function firstYear(forecast) {
  const years = (forecast?.strategy?.yearly || []).filter(Boolean);
  if (years.length < 2) return null;
  const [y] = years;
  const short = shortYear(periodRange(forecast.start_date, forecast.period_label, y.from_period, y.to_period));
  return { when: short ? `${short.name}${short.months ? ` (${short.months})` : ""}` : `year 1 (${yearDetail(forecast, y)})`,
           failures: y.failures || null, cost: y.cost || null,
           ...(forecast.strategy.kind === "age" && y.planned ? { planned: y.planned } : {}) };
}

// Each period's 90% range: the forecast's own, else the one its strategy's failures carry. Null without.
export function periodBands(forecast) {
  const own = forecast?.per_period_interval;
  if (own?.length) return own;
  const rows = forecast?.strategy?.per_period || [];
  const bands = rows.map((r) => r.failures?.interval);
  return bands.length === (forecast?.per_period || []).length && bands.length && bands.every((b) => b?.length === 2) ? bands : null;
}

// More bars than this can't be told apart, so a long horizon is drawn by year (its periods are in the table
// under the chart), when it makes enough years to show a shape.
export const MOST_BARS = 36;
const LEAST_YEARS = 3;

// The years of a horizon: [{ from, to, expected, range }], from the forecast's own by-year answer, or its
// months or quarters added up where that isn't given (a shared copy). Null when its periods don't make years.
function yearSpans(forecast) {
  const own = (forecast?.strategy?.yearly || []).filter(Boolean);
  if (own.length) {
    return own.map((y) => ({ from: y.from_period, to: y.to_period, expected: y.failures?.expected, range: y.failures?.interval || null,
      planned: y.planned?.expected ?? null }));
  }
  const months = periodStep(forecast?.period_label)?.months;
  if (!months || months === 12) return null;
  const values = forecast.per_period;
  const each = 12 / months;
  return Array.from({ length: Math.ceil(values.length / each) }, (_, k) => {
    const part = values.slice(k * each, (k + 1) * each);
    return { from: k * each + 1, to: k * each + part.length, expected: part.reduce((a, v) => a + (Number(v) || 0), 0), range: null };
  });
}

// The planned replacements beside the failures, where the plan replaces items at an age: null without, or when a
// shared copy doesn't have them.
const plannedBars = (forecast, values) =>
  (forecast?.strategy?.kind === "age" && values.length > 0 && values.every((v) => v != null) ? values : null);

// A forecast's chart: { byYear, word, values, planned, ranges, x, xaxis }, a bar for each period, or for each year of
// a long horizon. ``word`` is what a bar covers ("month", "year"), ``ranges`` each one's 90% range (null
// without them). A year is named as in the years table ("2027–28"), or by the day it starts.
export function chartBars(forecast) {
  const values = forecast?.per_period || [];
  const start = forecast?.start_date;
  const label = forecast?.period_label || "period";
  const axis = (title, count) => ({ x: Array.from({ length: count }, (_, i) => i + 1),
    xaxis: { title: { text: title }, tick0: 1, dtick: Math.max(1, Math.ceil(count / 12)) } });
  const years = values.length > MOST_BARS ? yearSpans(forecast) : null;
  if (!years || years.length < LEAST_YEARS) {
    const dated = periodLabels(start, label, values.length);
    const title = label[0].toUpperCase() + label.slice(1);
    return { byYear: false, word: label.replace(/s$/i, "").toLowerCase(), values, ranges: periodBands(forecast),
      planned: plannedBars(forecast, (forecast?.strategy?.per_period || []).map((r) => r.planned?.expected)),
      ...(dated ? { x: dated, xaxis: periodAxis(dated, title) } : axis(title, values.length)) };
  }
  const last = years[years.length - 1];
  const part = last.to - last.from < years[0].to - years[0].from; // the horizon stops within its last year
  const spans = years.map((y) => periodRange(start, label, y.from, y.to));
  const whole = (part ? spans.slice(0, -1) : spans).every(shortYear);
  const x = whole ? spans : spans.map((_, i) => {
    const day = periodBounds(start, label, years[i].from);
    return day && `${formatDate(day[0])}${part && i === years.length - 1 ? ", part year" : ""}`;
  });
  return { byYear: true, word: "year", values: years.map((y) => y.expected), planned: plannedBars(forecast, years.map((y) => y.planned)),
    ranges: years.every((y) => y.range) ? years.map((y) => y.range) : null,
    ...(x[0] ? { x, xaxis: periodAxis(x, whole ? "Year" : "Year from") } : axis("Year", years.length)) };
}

// A chart of expected counts always reaches this far up: bars of 0.0001 failures a month filled the plot.
export const COUNT_AXIS_FLOOR = 0.1;

// The y-axis range for a chart whose every bar and range end is under that floor: { range }; else {} (the
// chart's own fit, from 0).
export function countAxisRange(values, bands = null) {
  const top = Math.max(0, ...(values || []).map(Number).filter(Number.isFinite), ...(bands || []).map((b) => Number(b?.[1]) || 0));
  return top < COUNT_AXIS_FLOOR ? { range: [0, COUNT_AXIS_FLOOR] } : {};
}

// The forecast period by period: [{ period, dates, expected, range, total }], ``dates`` "Jul 2027" (null when a
// period has no calendar length) and ``total`` the expected count so far.
export function periodRows(forecast) {
  const bands = periodBands(forecast);
  let total = 0;
  return (forecast?.per_period || []).map((v, i) => {
    total += Number(v) || 0;
    return { period: i + 1, dates: periodRange(forecast.start_date, forecast.period_label, i + 1), expected: v, range: bands?.[i] || null, total };
  });
}

// The parts the first quarter needs (the lead time most parts are ordered
// on): { periods, parts }, or null when the periods aren't months, weeks or
// quarters, or the horizon is shorter.
export function firstPeriodsParts(strategy, periodLabel) {
  const n = PERIODS_A_QUARTER[String(periodLabel || "").trim().toLowerCase()];
  const rows = strategy?.per_period || [];
  if (!n || rows.length < n) return null;
  return { periods: n, parts: rows.slice(0, n).reduce((a, r) => a + (r.parts?.expected || 0), 0) };
}
