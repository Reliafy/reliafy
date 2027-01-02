// When an answer lies outside the data it came from, the words that say so.
// One wording everywhere (the ExtrapolationNote): a life model's Calculator
// (a time before the first failure, or past the oldest unit seen) and an
// accelerated life model's use stress (outside the tested stresses).
import { formatNumber } from "./format.js";

const rests = (from) => `The answer comes from ${from}, not from failures seen there: `
  + "treat it as a rough guide, and quote it with that caveat.";

// A life model's answer against where its data sit in time. ``range``:
// { first_failure, last_seen } from the fit (data_range); ``lo`` / ``hi``: the
// earliest and latest times the answer stands on (a time typed, a time found,
// or the bound on it); ``unit``: the time unit in words; ``prior``: a fit with a prior, whose answer
// there is the prior's too. Null when inside.
export function timeExtrapolation(range, lo, hi, unit = "", { prior = false } = {}) {
  const RESTS = rests(prior ? "the prior and the fitted curve's shape" : "the fitted curve's shape alone");
  const first = Number(range?.first_failure);
  const last = Number(range?.last_seen);
  const u = unit ? ` ${unit}` : "";
  const t = (v) => `${formatNumber(v)}${u}`;
  if (Number.isFinite(first) && Number.isFinite(lo) && lo < first) {
    return `${t(lo)} is before the first failure in the data (${t(first)}). ${RESTS}`;
  }
  if (Number.isFinite(last) && Number.isFinite(hi) && hi > last) {
    return `${t(hi)} is past the oldest age in the data (${t(last)}). ${RESTS}`;
  }
  return null;
}

// A repairable model's answer past the end of its record: ``end``, how far the systems were followed;
// ``at``, the time asked. Null when inside, or when the end isn't known (a model typed in).
export function recordExtrapolation(end, at, unit = "") {
  const last = end == null ? NaN : Number(end);
  if (!(last > 0) || !Number.isFinite(at) || at <= last) return null;
  const t = (v) => `${typedNum(v)}${unit ? ` ${unit}` : ""}`;
  return `${t(at)} is past the end of the record (${t(last)}). The answer carries the fitted trend on: `
    + "it holds only if use and repairs stay as they were.";
}

// An accelerated life model's use stress outside the tested ones: ``parts``,
// one phrase per stress ("20 kV is well below the tested 30–36 kV");
// ``factor``: the acceleration factor, if known.
export function stressExtrapolation(parts, factor = null) {
  if (!parts?.length) return null;
  const af = Number.isFinite(factor) ? ` (an acceleration factor of ${formatNumber(factor, { sig: 4 })}×)` : "";
  return `${parts.join("; ")}${af}. The life here rests on the life-stress relationship holding that far, `
    + "not on failures seen there: treat it as a rough guide, and test nearer the use stress if the decision "
    + "depends on it.";
}

// A number as typed (to six figures), not rounded to three: "1,635", not "1,640".
const typedNum = (v) => formatNumber(v, { sig: 6 });

// A regression or accelerated life model's covariate typed outside the data's range (ANA-DEG-04):
// "hours_aged 1,635 is past the data's range (0 to 1,000)". ``covariates``: the calculator's
// covariate fields ({name, type, min, max, unit?}); ``valuesList``: each combination's values.
// Null when every number is inside its range (or the range isn't known).
export function covariateExtrapolation(covariates, valuesList) {
  const parts = [];
  for (const c of covariates || []) {
    if (c.type === "category" || c.flag) continue;
    const lo = Number(c.min);
    const hi = Number(c.max);
    if (!Number.isFinite(lo) || !Number.isFinite(hi)) continue;
    const u = c.unit ? ` ${c.unit}` : "";
    const range = `${typedNum(lo)} to ${typedNum(hi)}${u}`;
    const typed = (valuesList || []).map((v) => Number(v?.[c.name])).filter(Number.isFinite);
    const above = typed.filter((v) => v > hi);
    const below = typed.filter((v) => v < lo);
    if (above.length) parts.push(`${c.name} ${typedNum(Math.max(...above))}${u} is past the data's range (${range})`);
    else if (below.length) parts.push(`${c.name} ${typedNum(Math.min(...below))}${u} is below the data's range (${range})`);
  }
  if (!parts.length) return null;
  return `${parts.join("; ")}. The answer there rests on the fitted relationship holding that far, not on data `
    + "seen there: treat it as a rough guide, and quote it with that caveat.";
}

// The covariate values an answer used, as labelled inputs beside it (ANA-CVR-14):
// "hours_aged 1,635 · site East". "" without covariates.
export function covariateInputsText(covariates, values) {
  if (!values) return "";
  return (covariates || []).filter((c) => values[c.name] != null && values[c.name] !== "")
    .map((c) => {
      const v = values[c.name];
      const num = c.type !== "category" && Number.isFinite(Number(v));
      return `${c.name} ${num ? typedNum(Number(v)) : String(v)}${num && c.unit ? ` ${c.unit}` : ""}`;
    }).join(" · ");
}
