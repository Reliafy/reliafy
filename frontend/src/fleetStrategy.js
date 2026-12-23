// A fleet forecast's strategy answer, in words and numbers for the card and
// the CSV (FleetStrategy.jsx, fleetCsv.js). Pure, so node --test covers it.

import { formatRange } from "./format.js";
import { periodRange } from "./fleetPeriods.js";

const PERIODS_A_QUARTER = { month: 3, months: 3, quarter: 1, quarters: 1, week: 13, weeks: 13 };

// "44–54": a block's 90% range, each end formatted by ``fmt``.
export function rangeText(block, fmt = String) {
  const [lo, hi] = block?.interval || [];
  if (lo == null || hi == null) return null;
  return formatRange(lo, hi, fmt);
}

// Each period's 90% range: the forecast's own, else the one its strategy's failures carry. Null without.
export function periodBands(forecast) {
  const own = forecast?.per_period_interval;
  if (own?.length) return own;
  const rows = forecast?.strategy?.per_period || [];
  const bands = rows.map((r) => r.failures?.interval);
  return bands.length === (forecast?.per_period || []).length && bands.length && bands.every((b) => b?.length === 2) ? bands : null;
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
