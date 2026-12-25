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

// What a contract's period is called: a month of 28 to 31 days, a week, a quarter… else "period"
// ("months a year", not "periods"). ``year``: how many of them a year holds (null when the
// period is a year or more, or the unit isn't a time).
const SPANS = [["day", 24, 24, 365], ["week", 168, 168, 52], ["month", 672, 744, 12], ["quarter", 2160, 2208, 4], ["year", 8736, 8784, null]];
export function periodName(period, hoursPerUnit) {
  const h = Number(period) * hoursPerUnit;
  if (!(h > 0)) return { one: "period", many: "periods", year: null };
  const s = SPANS.find(([, lo, hi]) => h >= lo - 1e-6 && h <= hi + 1e-6);
  const one = s ? s[0] : "period";
  return { one, many: `${one}s`, year: s ? s[3] : 8760 / h >= 1.5 ? 8760 / h : null };
}

// The most a period could deliver, or what it's asked for: what the output is a share of.
const outputOf = (o) => `${formatNumber(o.against)}${o.unit ? ` ${o.unit}` : ""} ${o.of === "demand" ? "demand" : "full output"}`;

// The target counted on output (contract.output, for blocks with capacities), in the shape of the
// hours' own answer. Null where there is none: no capacities, a run saved before it was counted, or a
// reason it can't be. The penalty is the hours' (that is what it's priced on), so none comes with it.
export function outputContract(c) {
  const o = c?.output;
  if (!o?.met) return null;
  return { ...c, ...o, availability: o.share, penalty_per_point: 0, bonus_per_point: 0, expected_bonus: null };
}

// What a target is counted on, a part each: { by, c }. On a diagram with ``capacities`` that's the
// output, then the hours, where any output counts as up; they can be far apart, so every figure says
// which it is. Without them it's the one availability (by: null). [] until simulated.
export function contractParts(c, capacities = !!c?.output) {
  if (!c?.met || c.met.probability == null) return [];
  if (!capacities) return [{ by: null, c }];
  const made = outputContract(c);
  return [made && { by: "output", c: made }, { by: "hours", c }].filter(Boolean);
}
const said = (by) => (by ? `, by ${by}` : "");

// The contract's answers beside the availability, a line each: { label, value, detail }, or
// { label, note } where the output can't be counted and why.
export function contractAnswers(contract, unit, hoursPerUnit = null, { capacities } = {}) {
  const parts = contractParts(contract, capacities);
  if (!parts.length) return [];
  const pct = (v) => formatChanceSig(v, { sig: 3 });
  const name = periodName(contract.period, hoursPerUnit);
  const label = `Chance a ${name.one} falls below ${formatNumber(contract.target, { sig: 4 })}%`;
  const rows = parts.map(({ by, c }) => {
    const below = 1 - c.met.probability;
    return {
      by,
      label: label + said(by),
      value: pct(below),
      detail: [
        c.met.lower == null ? null : formatBound(below, { upper: 1 - c.met.lower }, { side: "upper", level: c.met.level, fmt: pct }),
        name.year != null && `≈ ${formatNumber(below * name.year, { sig: 2 })} ${name.many} a year`,
        name.one === "period" ? `over ${time(c.period, unit)}` : `a ${name.one} of ${time(c.period, unit)}`,
        by === "output" && `a share of its ${outputOf(c)}`,
        by === "hours" && "any output counts as up",
      ].filter(Boolean).join(" · "),
    };
  });
  const why = contract.output?.note;
  return why ? [{ by: "output", label: label + said("output"), note: why }, ...rows] : rows;
}

// The simulated periods as bars, below the target and at or above it: [{ name, x, y, width }] in
// percent. Null without them (a result saved before they were kept).
export function contractBars(c) {
  const e = c?.periods?.edges;
  const s = c?.periods?.shares;
  if (!e?.length || e.length !== s?.length + 1) return null;
  const target = c.target / 100;
  const bars = s.map((y, i) => ({ x: 50 * (e[i] + e[i + 1]), y: 100 * y, width: 100 * (e[i + 1] - e[i]), below: e[i + 1] <= target + 1e-9 }));
  const pick = (below, name) => {
    const b = bars.filter((x) => x.below === below);
    return { name, below, x: b.map((v) => v.x), y: b.map((v) => v.y), width: b.map((v) => v.width) };
  };
  const t = `${formatNumber(c.target, { sig: 4 })}%`;
  return [pick(true, `Below ${t}`), pick(false, `${t} or more`)].filter((x) => x.x.length);
}

// The contract tiles: the chance a period meets the target (90% one-sided lower bound), the
// expected penalty (and bonus) per period, and the availability per period with its 90% band.
// ``by``: "output" or "hours" on a diagram with capacities, said in every label; null otherwise.
export function contractStats(c, hoursPerUnit = null, by = null) {
  if (!c?.met) return [];
  const { one } = periodName(c.period, hoursPerUnit);
  const pct = (v) => formatChanceSig(v, { sig: 3 });
  const target = `${formatNumber(c.target, { sig: 4 })}%`;
  const below = c.met.probability == null ? null : 1 - c.met.probability;
  const stats = [
    {
      label: `Chance a ${one} meets ${target}${said(by)}`,
      value: pct(c.met.probability),
      hint: formatBound(c.met.probability, { lower: c.met.lower }, { side: "lower", level: c.met.level, fmt: pct }),
    },
    // The other side, with its upper bound (FLT-J07: how often a month falls short of 92%).
    {
      label: `Chance a ${one} falls below ${target}${said(by)}`,
      value: pct(below),
      hint: c.met.lower == null ? undefined
        : formatBound(below, { upper: 1 - c.met.lower }, { side: "upper", level: c.met.level, fmt: pct }),
    },
  ];
  // A target with no penalty (a guarantee to check, not a contract to price) shows no penalty.
  if (c.penalty_per_point > 0) {
    stats.push({ label: `Expected penalty per ${one}${said(by)}`, value: money(c.expected_penalty),
                 hint: `95th percentile ${money(c.penalty_upper)}` });
  }
  if (c.expected_bonus != null) stats.push({ label: `Expected bonus per ${one}${said(by)}`, value: money(c.expected_bonus) });
  const what = { output: `Output per ${one}, median`, hours: `Availability per ${one}, any output, median` };
  stats.push({ label: what[by] || `Availability per ${one}, median`, value: pct(c.availability.median),
               hint: band(c.availability, { fmt: pct }) });
  return stats;
}

// What a part's figures count, in a sentence.
function countsText(by, c, hoursPerUnit) {
  if (by === "output") {
    return `Counts what each ${periodName(c.period, hoursPerUnit).one} delivers, as a share of its ${outputOf(c)}: an hour at half output counts as half.`;
  }
  return by === "hours" ? "Counts the hours with any output: an hour at half output counts in full." : "Counts the hours the system is up.";
}

// The method note under the contract tiles: what they count, the terms, then how they're priced.
export function contractNote(c, unit, hoursPerUnit = null, by = null) {
  if (!c?.met) return "";
  const { one, many, year } = periodName(c.period, hoursPerUnit);
  const counts = countsText(by, c, hoursPerUnit);
  if (by === "output") return `${counts} Simulated: ${formatCount(c.n_simulations)} ${many}, played out as the ones by hours are.`;
  const priced = c.penalty_per_point > 0 || c.bonus_per_point > 0;
  const terms = [
    `${formatNumber(c.target, { sig: 4 })}% over ${time(c.period, unit)}${c.period_basis === "window" ? " (the window)" : ""}`,
    c.penalty_per_point > 0 ? `${money(c.penalty_per_point)} a point short` : "no penalty",
    c.bonus_per_point > 0 && `${money(c.bonus_per_point)} a point over`,
    c.cap != null && `at most ${money(c.cap)} a ${one}`,
  ].filter(Boolean).join(", ");
  return `${counts} Terms: ${terms}. Simulated: ${formatCount(c.n_simulations)} ${many}, each from the same start as the availability above.`
    + (year != null ? ` The number a year takes all ${formatNumber(year, { sig: 3 })} ${many} as like this one.` : "")
    + (priced ? " A point is one percentage point of availability, and part points pay in proportion. "
      + `Expected payment per ${one}, bonus less penalty: ${money(c.expected_payment)}. Not discounted.` : "");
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

// How those chances are found, for "How each figure is computed": { figure, how, why } a line.
export function contractRoutes(contract, unit, hoursPerUnit = null, { capacities } = {}) {
  const shown = contractAnswers(contract, unit, hoursPerUnit, { capacities }).filter((r) => !r.note);
  return contractParts(contract, capacities).map(({ by, c }, i) => (
    { figure: shown[i].label, how: "simulated", why: `${countsText(by, c, hoursPerUnit)} The share of ${formatCount(c.n_simulations)} simulated ${periodName(c.period, hoursPerUnit).many} below the target.` }
  ));
}
