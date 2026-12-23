// The words and the marker an overhaul or replacement interval is given with, one home for the live tool
// (components/RecurrentOverhaul.jsx) and the analysis saved from it (components/OverhaulReplaceResult.jsx), so
// the saved page says what the page it was saved from said. Labelled figures only.
// Pure functions, tested in overhaulAnswer.test.js.
import { formatNumber, formatWithUnit } from "./format.js";
import { formatCostRate } from "./money.js";
import { vsBestPct, vsBestWords } from "./overhaulReplace.js";
import { MUTED, optimumMarker } from "./plotTheme.js";

// One system's age where its record ends against the interval, as a labelled figure: { label, value, hint } or null.
// "Past the interval at the end of its record: 37.6 days", under it "its record ends at 983 days".
export function recordEndWords(end, interval, unit = "") {
  if (!end || !Number.isFinite(end.t) || !(interval > 0)) return null;
  const left = interval - end.t;
  return {
    label: left >= 0 ? "From the end of its record to the interval" : "Past the interval at the end of its record",
    value: formatWithUnit(Math.abs(left), unit),
    hint: `its record ends at ${formatWithUnit(end.t, unit)}`,
  };
}

// The same on the cost curve: the cost of renewing at the age its record ends. Labelled under the line, as the
// optimum is labelled over it.
export const recordEndMarker = (end) => optimumMarker({
  x: [end.t], y: [end.cost_rate], name: "Record ends", text: [`Record ends ${formatNumber(end.t)}`],
  textposition: "bottom right", marker: { color: MUTED, symbol: "diamond" }, textfont: { color: MUTED },
});

const ordinal = (n) => {
  const s = ["th", "st", "nd", "rd"];
  const v = n % 100;
  return `${n}${s[(v - 20) % 10] || s[v] || s[0]}`;
};

// "at a failure" with the failure it means: "Run to failure: repair, then replace at the 13th failure".
// ``either``: the renewal may be an overhaul or a replacement, so "renew".
export const planOf = (c, either = false) => {
  const label = either ? c.label.replace(/\breplace at\b/i, (w) => (w[0] === "R" ? "Renew at" : "renew at")) : c.label;
  return c.failure_count ? label.replace(/at a failure$/, `at the ${ordinal(c.failure_count)} failure`) : label;
};

// A cheaper plan that counts failures instead of time, or null when the interval is the cheapest:
// "A plan with a lower cost rate: repair, then renew at the 21st failure, about 930 days in. $151.2 per day,
// 2.4% less than this plan."
export function cheaperLimitWords(limit, best, { currency, unit = "", ut = "" }) {
  const pct = vsBestPct(limit?.cost_rate, best);
  if (pct === null || pct > -0.05 || !(limit.failure_count > 0)) return null;
  return `A plan with a lower cost rate: repair, then renew at the ${ordinal(limit.failure_count)} failure`
    + `${limit.expected_time != null ? `, about ${formatWithUnit(limit.expected_time, ut)} in` : ""}. `
    + `${formatCostRate(limit.cost_rate, currency, unit, { sig: 4 })}, ${vsBestWords(pct).replace(/^costs /, "")} than this plan.`;
}
