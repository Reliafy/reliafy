// The words and the marker an overhaul or replacement interval is given with, one home for the live tool
// (components/RecurrentOverhaul.jsx) and the analysis saved from it (components/OverhaulReplaceResult.jsx), so
// the saved page says what the page it was saved from said. Labelled figures only.
// Pure functions, tested in overhaulAnswer.test.js.
import { formatDecimals, formatNumber, formatWithUnit } from "./format.js";
import { vsBestPct } from "./overhaulReplace.js";
import { MUTED, optimumMarker } from "./plotTheme.js";
import { endNumber, horizonWords } from "./recurrentResults.js";

// An interval beside the end of one system's record: to the unit (a decimal or two when it's short), so that the
// end and the time left add up to it (1,031 + 93 = 1,124 days). Without a record's end, three figures as elsewhere.
const places = (interval) => (interval >= 100 ? 0 : interval >= 10 ? 1 : 2);
export const intervalFigure = (interval, end = null) => (end && interval > 0
  ? formatDecimals(interval, { max: places(interval) }) : formatNumber(interval));
const withUnit = (text, unit) => (unit ? `${text} ${unit}` : text);
export const intervalWords = (interval, end = null, unit = "") => (end && interval > 0
  ? withUnit(intervalFigure(interval, end), unit) : formatWithUnit(interval, unit));

// One system's age where its record ends against the interval, as a labelled figure: { label, value, hint } or null.
// "Past the interval at the end of its record: 38 days", under it "its record ends at 983 days".
export function recordEndWords(end, interval, unit = "") {
  if (!end || !Number.isFinite(end.t) || !(interval > 0)) return null;
  const scale = 10 ** places(interval);
  const left = (Math.round(interval * scale) - Math.round(end.t * scale)) / scale;
  return {
    label: left >= 0 ? "From the end of its record to the interval" : "Past the interval at the end of its record",
    value: withUnit(formatDecimals(Math.abs(left), { max: places(interval) }), unit),
    // As the page's headline has it (1,031 days, not 1,030).
    hint: `its record ends at ${withUnit(endNumber(end.t), unit)}`,
  };
}

// What the interval takes off the cost of repairs alone, over the time those are costed: a labelled figure or null.
// "Cost rate change against repairs only: −16%", under it "repairs only, costed over 3 intervals (3,360 days)".
export function repairsOnlyWords(savingPct, horizon, interval, unit = "") {
  if (savingPct == null) return null;
  return {
    label: "Cost rate change against repairs only",
    value: `${savingPct > 0 ? "−" : savingPct < 0 ? "+" : ""}${formatDecimals(Math.abs(savingPct), { min: 0, max: 0 })}%`,
    hint: `repairs only, costed over ${horizonWords(horizon, interval, unit)}`,
  };
}

// The record's end on the cost curve: the cost of renewing at that age. Labelled under the line, as the optimum is
// labelled over it, on the side away from it and in two lines, which a phone has room for.
export const recordEndMarker = (end, interval) => optimumMarker({
  x: [end.t], y: [end.cost_rate], name: "Record ends", text: [`Record ends<br>${endNumber(end.t)}`],
  textposition: end.t < interval ? "bottom left" : "bottom right", marker: { color: MUTED, symbol: "diamond" }, textfont: { color: MUTED },
});

const ordinal = (n) => {
  const s = ["th", "st", "nd", "rd"];
  const v = n % 100;
  return `${n}${s[(v - 20) % 10] || s[v] || s[0]}`;
};

// "at a failure" with the failure it means: "Run to failure: repair, then replace at the 13th failure".
// ``either``: the renewal may be an overhaul or a replacement, so "renew", and the plan is the best number of failures
// to do it at, as the interval is the best interval. ``had``: the failures already in one system's record, which the
// count includes, so it isn't read as that many more ("23 after the first" where the times count from the first).
const soFar = (had) => (had ? ` (its record has ${had})` : "");
export const planOf = (c, either = false, had = null) => {
  if (either && c.failure_count) return `Best number of failures: renew at the ${ordinal(c.failure_count)}${soFar(had)}`;
  const label = either ? c.label.replace(/\breplace at\b/i, (w) => (w[0] === "R" ? "Renew at" : "renew at")) : c.label;
  return c.failure_count ? label.replace(/at a failure$/, `at the ${ordinal(c.failure_count)} failure${soFar(had)}`) : label;
};

// The best interval beside the other ways to run the system, for the table under its chart: [{ id, label, interval
// (its words) or expected_time, cost_rate, against (% of the best interval's cost rate) }]. ``answer``: the overhaul
// endpoint's (optimal, failure_limit, never_overhaul); ``end``: its at_end, for one system.
export function intervalPlans(answer, { end = null, ut = "", had = null } = {}) {
  const best = answer?.optimal;
  if (!best) return [];
  const limit = answer.failure_limit;
  const never = answer.never_overhaul;
  return [
    { id: "best", label: "Best interval", interval: intervalFigure(best.interval, end), cost_rate: best.cost_rate },
    limit?.failure_count > 0 && { id: "failures", label: planOf(limit, true, had), expected_time: limit.expected_time, cost_rate: limit.cost_rate },
    end && { id: "end", label: "Renewed at the end of its record", interval: endNumber(end.t), cost_rate: end.cost_rate },
    never?.cost_rate != null && { id: "never", label: `Repairs only, over ${horizonWords(never.horizon, best.interval, ut)}`, cost_rate: never.cost_rate },
  ].filter(Boolean).map((p) => ({ ...p, against: p.id === "best" ? null : vsBestPct(p.cost_rate, best.cost_rate) }));
}
