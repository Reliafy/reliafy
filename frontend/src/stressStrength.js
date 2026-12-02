// Stress-strength on a non-repairable model's Calculator: what the section sends and how it says the
// answer. The server works it out (RePyability's stress_strength); this only words it.
import { formatBound, formatChanceSig, formatNumber } from "./format.js";
import { boundText } from "./components/panel.js";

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

const loadsWords = (n) => (n === 1 ? "one load" : `${formatNumber(n, { sig: 7 })} loads in a row`);

// The answer in plain words first: the chance a part survives, its bound in the sentence form, then
// the chance it fails ("about 1 in 3,640 loads" for one load).
export function answerSentence(r) {
  if (!r) return "";
  const bracket = r.bound ? formatBound(r.reliability, { lower: r.bound.reliability_lower }, { side: "lower", level: r.bound.level, form: "bracket", fmt: (n) => formatChanceSig(n) }) : "";
  const bound = bracket ? ` ${bracket}` : "";
  const lead = `A part survives ${loadsWords(r.n_loads)} with a chance of ${formatChanceSig(r.reliability)}${bound}.`;
  const f = r.failure_probability;
  if (r.n_loads === 1) {
    return f > 0 && f < 0.5
      ? `${lead} It fails at about 1 in ${formatNumber(1 / f)} loads.`
      : `${lead} It fails at a load with a chance of ${formatChanceSig(f)}.`;
  }
  return `${lead} ${formatChanceSig(f)} of parts fail by then.`;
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
