// Strategy results: the 90% interval on the optimum in words (gap 1.5) and what their CSV downloads hold
// (gap 3.4). The replacement's CSV is the cost-rate curve the chart draws; the failure-finding answer has no
// chart, so its CSV is its labelled figures.
import { formatBound, formatNumber, formatPercent, formatRange, formatWithUnit } from "./format.js";
import { LEVEL_TEXT } from "./levels.js";
import { formatCostRate } from "./money.js";

const RTF = "run to failure";

// The optimum's 90% two-sided interval as a tile hint (the row form): "317–439 h · 90% two-sided", or with an
// end where the minimum-cost policy is run to failure, "317 h – run to failure · 90% two-sided". "" without one.
export function optimumInterval(ci, unit = "") {
  if (!ci) return "";
  const lowRtf = !!ci.lower_run_to_failure || ci.lower == null;
  const highRtf = !!ci.upper_run_to_failure || ci.upper == null;
  const u = (s) => (unit ? `${s} ${unit}` : s);
  if (lowRtf && highRtf) return `${RTF} at both ends · ${LEVEL_TEXT} two-sided`;
  if (highRtf) return `${u(formatNumber(ci.lower))} up to ${RTF} · ${LEVEL_TEXT} two-sided`;
  return formatBound(null, { lower: ci.lower, upper: ci.upper }, { unit });
}

// The one-at-a-time check, named for what it is (never as a confidence interval): "1,760–2,270 h".
export function sensitivityRange(span, unit = "") {
  if (!span || span.lower == null || span.upper == null) return "";
  const text = formatRange(span.lower, span.upper, (v) => formatNumber(v));
  return unit ? `${text} ${unit}` : text;
}

// The replacement interval in use now (the result's ``current``), beside the optimum: its tile, "Cost rate now
// vs the optimum: +14%" with the rate and the interval as its hint, and the row for Details. The interval of a
// task in another unit is given as it's planned, then in the model's ("10 days (240 hours)"). null without one.
export function currentInterval(current, unit = "", currency = undefined) {
  if (!current || current.cost_rate == null) return null;
  const model = formatWithUnit(current.interval, unit);
  const { task_interval: every, task_unit: per } = current;
  const planned = every != null && per && per !== unit ? `${formatWithUnit(every, per)} (${model})` : model;
  const rate = formatCostRate(current.cost_rate, currency, unit, { sig: 3 });
  // At the optimum the difference is what the arithmetic leaves (5e-13), not a cost: none under 0.005%.
  const share = current.above_minimum != null && Math.abs(current.above_minimum) < 5e-5 ? 0 : current.above_minimum;
  const against = current.minimum === "run_to_failure" ? "run to failure" : "the optimum";
  const stat = share == null
    ? { label: "Cost rate now", value: rate, hint: `at ${planned}` }
    : { label: `Cost rate now vs ${against}`, value: `${share < 0 ? "−" : share > 0 ? "+" : ""}${formatPercent(Math.abs(share))}`, hint: `${rate} at ${planned}` };
  return { stat, row: { label: `Cost rate now, at ${planned}`, value: formatCostRate(current.cost_rate, currency, unit, { sig: 4 }) } };
}

// The saving a year of replacing at the best age: against run to failure as the answer gives it and, with the
// interval in use now, against that too, for ``units`` of them (1 for one unit). { rtf, now }, null where unknown.
export function savingsAYear(result, units = 1) {
  const y = result?.yearly;
  const now = result?.current?.cost_per_year;
  if (y?.saving_per_year == null) return { rtf: null, now: null };
  return { rtf: y.saving_per_year * units, now: now == null || y.cost_per_year == null ? null : (now - y.cost_per_year) * units };
}

const n = (v) => (v == null || !Number.isFinite(Number(v)) ? "" : Number(v));

// Optimal replacement: the curve drawn, age by age, with run to failure beside it.
export function replacementCsvRows(result) {
  const unit = result?.unit ? ` (${result.unit})` : "";
  const t = result?.curve?.t || [];
  const rate = result?.curve?.cost_rate || [];
  return [[`replacement_age${unit}`, "age_replacement_cost_rate", "run_to_failure_cost_rate"],
    ...t.map((x, i) => [n(x), n(rate[i]), n(result.run_to_failure_cost_rate)])];
}

// Failure finding: its figures as quantity, value, unit (an interval's ends on rows of their own).
export function ffiCsvRows(result) {
  const unit = result?.unit || "";
  const ci = result?.interval_ci;
  const rows = [["quantity", "value", "unit"],
    ["target_availability", n(result.target_availability), ""],
    ["test_interval", n(result.interval), unit]];
  if (ci) {
    rows.push(["test_interval_lower_90_two_sided", n(ci.lower), unit], ["test_interval_upper_90_two_sided", n(ci.upper), unit]);
  }
  rows.push(["mttf", n(result.mttf), unit], ["renewed_at_test", result.renewed_at_test ? "yes" : "no", ""]);
  if (result.test_duration) rows.push(["test_duration", n(result.test_duration), unit]);
  if (result.other_interval != null) rows.push(["other_interval", n(result.other_interval), unit]);
  rows.push(["constant_rate_shortcut", n(result.shortcut_interval), unit]);
  if (result.tests_cost_per_year != null) rows.push(["tests_cost_per_year", n(result.tests_cost_per_year), ""]);
  return rows;
}

// The calculator's inputs as the Python download takes them: the fields its export route knows.
const PY_FIELDS = {
  "optimal-replacement": ["distribution_id", "params", "planned_cost", "unplanned_cost", "unit", "extras", "use_per_year", "units", "current_interval", "model_id", "model_name"],
  "failure-finding": ["distribution_id", "params", "target_availability", "unit", "extras", "test_duration", "test_cost", "renewed_at_test", "model_id", "model_name"],
};

export function pythonBody(kind, inputs) {
  const out = {};
  for (const k of PY_FIELDS[kind] || []) if (inputs?.[k] !== undefined && inputs[k] !== null) out[k] = inputs[k];
  return out;
}
