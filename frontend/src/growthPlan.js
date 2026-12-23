// A reliability-growth plan from what its writer knows: the average MTBF over the first test phase and the
// growth rate (MIL-HDBK-189's planning curve). It's the power law the repairable models use, MCF(t) = (t/α)^β,
// with β = 1 − growth rate, and α set so the curve has seen first phase ÷ MTBF failures by the phase's end.
// Tested in growthPlan.test.js.
const positive = (v) => String(v ?? "").trim() !== "" && Number.isFinite(Number(v)) && Number(v) > 0;

// → { alpha, beta }, or null until all three can be used.
export function growthPlanParams({ hours, mtbf, rate }) {
  if (!positive(hours) || !positive(mtbf) || String(rate ?? "").trim() === "") return null;
  const beta = 1 - Number(rate);
  if (!(beta > 0 && beta < 1)) return null;
  const failures = Number(hours) / Number(mtbf);
  const alpha = Number(hours) / failures ** (1 / beta);
  return Number.isFinite(alpha) && alpha > 0 ? { alpha, beta } : null;
}

// The MTBF at a time on the curve: one over its failure rate there, not the average so far.
export function mtbfAt({ alpha, beta }, t) {
  return positive(t) ? 1 / ((beta / alpha) * (Number(t) / alpha) ** (beta - 1)) : null;
}

// What each field still needs, for the line beside Save.
export function growthPlanMissing({ hours, mtbf, rate }) {
  const r = Number(rate);
  return [
    !positive(hours) && "the first phase's test time",
    !positive(mtbf) && "the average MTBF in it",
    !(String(rate ?? "").trim() !== "" && r > 0 && r < 1) && "a growth rate between 0 and 1",
  ].filter(Boolean);
}
