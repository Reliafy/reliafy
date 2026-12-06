// Downtime risk and an availability contract in a repairable RBD's Calculator results (gap 4.6),
// set under the builder's ⋯ › Costs…: the tiles and the method note, as labelled numbers. Pure,
// tested in rbdDowntimeRisk.test.js. The figures come from result.downtime_risk and
// result.contract (backend/services/rbd_downtime_risk.py).
import { formatBound, formatChanceSig, formatCount, formatNumber, formatPercent, formatWithUnit } from "./format.js";
import { prefixCurrency } from "./money.js";
import { unitInText } from "./components/unitText.js";

// A cost with the workspace's currency, as the RBD's other costs ("$12,345", "$255").
const money = (v) =>
  v == null || !Number.isFinite(v) ? "—" : prefixCurrency(Math.abs(v) >= 1000 ? formatCount(v) : formatNumber(v));
const time = (v, unit) => formatWithUnit(v, unitInText(unit || ""));
const band = (s, opts) => formatBound(s.median, { lower: s.lower, upper: s.upper }, { level: 0.9, ...opts });

// What a window is called in the worst-1-in-10 label: "year" when the window is a year in the
// diagram's unit (8,760 or 8,766 hours, 365 days, 52 weeks, 12 months, 1 year), else "window".
const YEAR_IN = { hours: [8760, 8766], days: [365, 365.25], weeks: [52, 52.18], months: [12], years: [1] };
export function windowWord(window, unit) {
  const u = String(unit || "").toLowerCase().trim();
  const key = Object.keys(YEAR_IN).find((k) => u === k || u === k.replace(/s$/, ""));
  return key && YEAR_IN[key].some((y) => Math.abs(Number(window) - y) < 1e-6 * y + 1e-9) ? "year" : "window";
}

// The downtime-risk tiles: the median downtime per window with its 90% band, the mean, the worst
// window in 10 (its 90th percentile), its cost
// and the chance it's above the threshold (90% one-sided upper bound). [] without figures.
export function downtimeRiskStats(risk, unit) {
  if (!risk?.downtime) return [];
  const d = risk.downtime;
  const u = unitInText(unit || "");
  const stats = [
    { label: "Downtime per window, median", value: time(d.median, unit), hint: band(d, { unit: u }) },
    { label: "Downtime per window, mean", value: time(d.mean, unit) },
  ];
  // The bad year: the 90th percentile of the simulated windows (MGR-J14).
  if (d.p90 != null) {
    const w = windowWord(risk.window, unit);
    stats.push({ label: `Downtime in the worst 1 ${w} in 10`, value: time(d.p90, unit), hint: "90th percentile of the simulated windows" });
  }
  if (risk.cost) {
    stats.push({ label: "Downtime cost per window, mean", value: money(risk.cost.mean),
                 hint: band(risk.cost, { fmt: money }) });
  }
  if (risk.above) {
    stats.push({
      label: `Chance of more than ${time(risk.threshold, unit)} down`,
      value: formatPercent(risk.above.probability, { sig: 3 }),
      hint: formatBound(risk.above.probability, { upper: risk.above.upper },
                        { side: "upper", level: risk.above.level, fmt: (v) => formatPercent(v, { sig: 3 }) }),
    });
  }
  return stats;
}

// The method note under the downtime-risk tiles.
export function downtimeRiskNote(risk, unit) {
  if (!risk?.downtime) return "";
  const u = unitInText(unit || "");
  const parts = [
    `Simulated: ${formatCount(risk.n_simulations)} windows of ${time(risk.window, unit)}, from the same start as the window above.`,
    "Downtime counts every hour the system is down, planned and unplanned; the band is the 5th to 95th percentile of the simulated windows.",
  ];
  if (risk.unplanned) {
    parts.push(`Unplanned downtime per window: mean ${time(risk.unplanned.mean, unit)}, median ${band(risk.unplanned, { unit: u, form: "sentence" })}.`);
  }
  if (risk.cost) parts.push(`Cost at ${money(risk.downtime_rate)} per ${(u || "time unit").replace(/s$/, "")} the system is down.`);
  if (risk.above && risk.threshold_cost != null) parts.push(`The threshold costs ${money(risk.threshold_cost)}.`);
  return parts.join(" ");
}

// The contract tiles: the chance a period meets the target (90% one-sided lower bound), the
// expected penalty (and bonus) per period, and the availability per period with its 90% band.
export function contractStats(c) {
  if (!c?.met) return [];
  const pct = (v) => formatChanceSig(v, { sig: 3 });
  const target = `${formatNumber(c.target, { sig: 4 })}%`;
  const below = c.met.probability == null ? null : 1 - c.met.probability;
  const stats = [
    {
      label: `Chance a period meets ${target}`,
      value: pct(c.met.probability),
      hint: formatBound(c.met.probability, { lower: c.met.lower }, { side: "lower", level: c.met.level, fmt: pct }),
    },
    // The other side, with its upper bound (FLT-J07: how often a month falls short of 92%).
    {
      label: `Chance a period falls below ${target}`,
      value: pct(below),
      hint: c.met.lower == null ? undefined
        : formatBound(below, { upper: 1 - c.met.lower }, { side: "upper", level: c.met.level, fmt: pct }),
    },
  ];
  // A target with no penalty (a guarantee to check, not a contract to price) shows no penalty.
  if (c.penalty_per_point > 0) {
    stats.push({ label: "Expected penalty per period", value: money(c.expected_penalty),
                 hint: `95th percentile ${money(c.penalty_upper)}` });
  }
  if (c.expected_bonus != null) stats.push({ label: "Expected bonus per period", value: money(c.expected_bonus) });
  stats.push({ label: "Availability per period, median", value: pct(c.availability.median),
               hint: band(c.availability, { fmt: pct }) });
  return stats;
}

// The method note under the contract tiles: the terms, then how they're priced.
export function contractNote(c, unit) {
  if (!c?.met) return "";
  const terms = [
    `${formatNumber(c.target, { sig: 4 })}% over ${time(c.period, unit)}${c.period_basis === "window" ? " (the window)" : ""}`,
    c.penalty_per_point > 0 ? `${money(c.penalty_per_point)} a point short` : "no penalty",
    c.bonus_per_point > 0 && `${money(c.bonus_per_point)} a point over`,
    c.cap != null && `at most ${money(c.cap)} a period`,
  ].filter(Boolean).join(", ");
  return `Terms: ${terms}. Simulated: ${formatCount(c.n_simulations)} periods, from the same start as the window above; `
    + "a point is one percentage point of availability, part points pay in proportion, and the payment per period is RePyability's. "
    + `Expected payment per period, bonus less penalty: ${money(c.expected_payment)}. Not discounted.`;
}

// A share of the time down (the planned vs unplanned split) with its time a year beside it, where the
// diagram's unit is a time (ANA-RBD-31): "0.338% · 29.6 hours a year". Long-run shares, so the time a
// year is the share of a year; without a unit a year can be read in, the share alone.
export function shareWithYearly(share, unitsPerYear, unit) {
  if (share == null || !Number.isFinite(share)) return "—";
  const pct = formatPercent(share, { sig: 3 });
  if (!(unitsPerYear > 0)) return pct;
  return `${pct} · ${time(share * unitsPerYear, unit)} a year`;
}
