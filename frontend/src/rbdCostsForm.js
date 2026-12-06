// The RBD's Costs… dialog: checks and the costs it stores (graph.costs). Pure, tested in
// rbdCostsForm.test.js. The availability contract (gap 4.6) is stored only when a target is set.
export const isBlank = (v) => v == null || String(v).trim() === "";
export const nonNegative = (v) => isBlank(v) || (Number.isFinite(Number(v)) && Number(v) >= 0);

const TERMS = ["target", "penalty_per_point", "bonus_per_point", "cap", "period"];

// Why the contract can't be set as typed, or null (nothing typed is fine: no contract).
export function contractFieldsMissing(c = {}) {
  const typed = TERMS.filter((k) => !isBlank(c[k]));
  if (!typed.length) return null;
  const bad = typed.find((k) => !nonNegative(c[k]));
  if (bad) return "The contract's figures must be non-negative numbers.";
  if (isBlank(c.target)) return "Enter the contract's target availability (%), or clear its other fields.";
  const t = Number(c.target);
  if (!(t > 0 && t <= 100)) return "The target availability is a percentage, more than 0 and up to 100.";
  if (isBlank(c.penalty_per_point)) return "Enter the contract's penalty per point short (0 for none).";
  if (!isBlank(c.cap) && !(Number(c.cap) > 0)) return "A cap per period must be more than 0, or blank for none.";
  if (!isBlank(c.period) && !(Number(c.period) > 0)) return "The contract period must be more than 0, or blank for the window.";
  return null;
}

// The diagram's costs as stored: blanks left out, a 0 discount rate left out, the contract only
// with a target; null when nothing is set.
export function costsFromForm({ rate, horizon, discount, threshold, contract = {} }) {
  const terms = {};
  for (const k of TERMS) if (!isBlank(contract[k])) terms[k] = Number(contract[k]);
  const costs = {
    ...(isBlank(rate) ? {} : { downtime_rate: Number(rate) }),
    ...(isBlank(horizon) ? {} : { horizon: Number(horizon) }),
    ...(isBlank(discount) || Number(discount) === 0 ? {} : { discount_rate: Number(discount) }),
    ...(isBlank(threshold) ? {} : { downtime_threshold: Number(threshold) }),
    ...(terms.target ? { contract: terms } : {}),
  };
  return Object.keys(costs).length ? costs : null;
}
