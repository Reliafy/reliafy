// Stress-strength on a non-repairable model's Calculator: what the section sends and how it says the
// answer. The server works it out (RePyability's stress_strength); this only labels its figures.
import { formatChanceSig, formatNumber } from "./format.js";
import { boundText } from "./components/panel.js";
import { PARAMS } from "./paramLabels.js";
import { percentFraction } from "./percent.js";

export const MAX_LOADS = 1_000_000;

// The loads in a row as typed: a whole number from 1 to a million.
export function checkLoads(text) {
  const s = String(text ?? "").trim().replace(/,/g, "");
  if (s === "") return { ok: false, message: "Enter how many loads in a row, e.g. 1." };
  const n = Number(s);
  if (!Number.isInteger(n) || n < 1 || n > MAX_LOADS) {
    return { ok: false, message: `Enter a whole number of loads from 1 to ${formatNumber(MAX_LOADS, { sig: 7 })}.` };
  }
  return { ok: true, value: n };
}

// The request for the open model in ``role`` ("strength" or "stress") against the picked ``other``
// (ModelPicker's value: a saved model, or typed parameters), or null while something is missing.
export function requestBody({ role = "strength", other = null, loads = "1" } = {}) {
  const n = checkLoads(loads);
  if (!other || !n.ok) return null;
  if (other.source === "saved" && other.modelId) return { role, other_model_id: other.modelId, n_loads: n.value };
  if (other.source === "params" && other.distribution_id && (other.params || []).length) {
    return { role, other: { distribution_id: other.distribution_id, params: other.params }, n_loads: n.value };
  }
  return null;
}

// The figures as the Panel's ruled rows: survive and fail with their one-sided bounds, then which
// model is which, each with its unit.
export function answerFacts(r) {
  if (!r) return [];
  const level = r.bound?.level ?? 0.9;
  const loads = r.n_loads === 1 ? "one load" : `${formatNumber(r.n_loads, { sig: 7 })} loads`;
  const side = (s) => `${s.name}${s.unit ? ` · ${s.unit}` : ""}`;
  return [
    { key: "survive", label: `Survives ${loads}`, value: formatChanceSig(r.reliability),
      bound: r.bound ? boundText({ lo: formatChanceSig(r.bound.reliability_lower), level, side: "lower" }) : null },
    { key: "fail", label: `Fails within ${loads}`, value: formatChanceSig(r.failure_probability),
      bound: r.bound ? boundText({ hi: formatChanceSig(r.bound.failure_upper), level, side: "upper" }) : null },
    { key: "strength", label: "Strength", value: side(r.strength) },
    { key: "stress", label: "Stress", value: side(r.stress) },
  ];
}

// ---- A strength that changes with age (#1067) ------------------------------------------------
// The strength's model at two ages or more (coupons pulled over the years), the stress fixed; the
// server runs each parameter on a straight line between the ages and gives the chance of failing at
// each age and the age at which it reaches a target (RePyability's stress_strength_over_time).

export const MAX_AGES = 20;

// The distributions a strength can be typed in by age (one for every row, so its parameters can run
// on straight lines between them), as the server's fitting.DISTRIBUTIONS names them.
export const AGE_DISTRIBUTIONS = [
  { value: "normal", label: "Normal" },
  { value: "lognormal", label: "Lognormal" },
  { value: "weibull", label: "Weibull" },
  { value: "gamma", label: "Gamma" },
  { value: "loglogistic", label: "LogLogistic" },
  { value: "gumbel", label: "Gumbel (smallest EV)" },
  { value: "gumbel_lev", label: "Gumbel (largest EV)" },
  { value: "logistic", label: "Logistic" },
  { value: "exponential", label: "Exponential" },
  { value: "rayleigh", label: "Rayleigh" },
];

// A distribution's parameter names, in SurPyval's order ([] for one that can't be typed by age).
export const paramNames = (distId) => Object.keys(PARAMS[distId] || {});

// The rows a table starts with: the open model new (when it is the strength), then one empty age.
export function startRows({ role = "strength", distribution = "normal" } = {}) {
  const blank = (key, age) => ({ key, age, params: Object.fromEntries(paramNames(distribution).map((n) => [n, ""])) });
  return role === "strength"
    ? [{ key: 0, age: "0", thisModel: true }, blank(1, "")]
    : [blank(0, "0"), blank(1, "")];
}

// The target chance of failing as typed (a percentage: 1 for 1 in 100), as a fraction, or a message.
export function checkTarget(text) {
  const q = percentFraction(text, { fractionCheck: false });
  if (q == null || q >= 1) return { ok: false, message: "Enter a percentage above 0 and below 100, e.g. 1 for 1 in 100." };
  return { ok: true, value: q };
}

const number = (text) => {
  const s = String(text ?? "").trim().replace(/,/g, "");
  return s === "" ? NaN : Number(s);
};

// The table as typed: each row's age (0 or more, each once) and, unless it is the open model, every
// parameter. ``{ ok, rows }`` for the request, or ``{ ok: false, message }`` saying what to fix.
export function checkAges(rows, distribution) {
  const names = paramNames(distribution);
  if (!names.length) return { ok: false, message: "This distribution can't be typed by age: pick another." };
  if ((rows || []).length < 2) return { ok: false, message: "Give the strength at two ages or more." };
  if (rows.length > MAX_AGES) return { ok: false, message: `Give at most ${MAX_AGES} ages.` };
  const out = [];
  const seen = new Set();
  for (const row of rows) {
    const age = number(row.age);
    if (!Number.isFinite(age) || age < 0) return { ok: false, message: "Enter each age: a number, 0 or more." };
    if (seen.has(age)) return { ok: false, message: "Each age can appear once." };
    seen.add(age);
    if (row.thisModel) { out.push({ age, this_model: true }); continue; }
    const params = names.map((name) => ({ name, value: number(row.params?.[name]) }));
    if (params.some((p) => !Number.isFinite(p.value))) {
      return { ok: false, message: `Enter every parameter of the strength at age ${formatNumber(age, { sig: 6 })}.` };
    }
    out.push({ age, distribution_id: distribution, params });
  }
  return { ok: true, rows: out };
}

// The request for a strength by age, or null while something is missing. With ``role`` "strength"
// the open model is one of the ages and ``other`` is the stress; with "stress" the open model is it.
export function ageRequestBody({ role = "strength", other = null, loads = "1", rows = [], distribution,
  target = "1", ageUnit = "" } = {}) {
  const n = checkLoads(loads);
  const q = checkTarget(target);
  const ages = checkAges(rows, distribution);
  if (!n.ok || !q.ok || !ages.ok) return null;
  const body = { role, strength_by_age: ages.rows, n_loads: n.value, target_failure: q.value,
    age_unit: String(ageUnit || "").trim() };
  if (role === "stress") return body;
  if (other?.source === "saved" && other.modelId) return { ...body, other_model_id: other.modelId };
  if (other?.source === "params" && other.distribution_id && (other.params || []).length) {
    return { ...body, other: { distribution_id: other.distribution_id, params: other.params } };
  }
  return null;
}

// The figures by age as the Panel's rows: the chance of failing at each age, then the age at which it
// reaches the target (or that it doesn't within the ages), then which model is which.
export function ageAnswerFacts(r) {
  if (!r) return [];
  const loads = r.n_loads === 1 ? "one load" : `${formatNumber(r.n_loads, { sig: 7 })} loads`;
  const au = r.age_unit ? ` ${r.age_unit}` : "";
  const ageText = (a) => `${formatNumber(a, { sig: 4 })}${au}`;
  const target = formatChanceSig(r.target_failure);
  const last = r.by_age?.length ? r.by_age[r.by_age.length - 1].age : null;
  let reached;
  if (r.target_where === "between") reached = ageText(r.target_age);
  else if (r.target_where === "by_first") reached = `By ${ageText(r.target_age)} (the first age)`;
  else reached = `Not reached by ${ageText(last)}`;
  const side = (s) => `${s.name}${s.unit ? ` · ${s.unit}` : ""}`;
  const first = r.strength_by_age?.[0];
  return [
    ...(r.by_age || []).map((row) => ({
      // Short, for the rail: "Fails at age 5 years" (one load), "Fails in 1,000 loads at age 5 years".
      key: `age-${row.age}`, label: r.n_loads === 1 ? `Fails at age ${ageText(row.age)}` : `Fails in ${loads} at age ${ageText(row.age)}`,
      value: formatChanceSig(row.failure_probability),
    })),
    { key: "target", label: `Age at a ${target} chance of failing`, value: reached },
    first && { key: "strength", label: "Strength", value: `${side(first)}, ${r.strength_by_age.length} ages` },
    { key: "stress", label: "Stress", value: side(r.stress) },
  ];
}
