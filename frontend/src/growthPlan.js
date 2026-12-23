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

// The time on the curve at which the MTBF reaches a target: the inverse of mtbfAt.
export function timeToMtbf({ alpha, beta }, target) {
  return positive(target) && beta < 1 ? alpha * (alpha / (beta * Number(target))) ** (1 / (beta - 1)) : null;
}

const POINTS = 120;

// The plan as MtbfPlot and targetStats (mtbfTarget.js) read it, the same shape as a saved model's answer: the curve
// past the planned time and the target, and when it gets there. ``total``: the planned test time, if it's settled.
export function growthPlanCurve(plan, { target = null, total = null } = {}) {
  if (!plan) return null;
  const at = timeToMtbf(plan, target);
  const end = positive(total) ? Number(total) : null;
  const until = 1.15 * Math.max(end ?? 0, at ?? 0) || 10 * plan.alpha;
  const t = Array.from({ length: POINTS }, (_, i) => (until * (i + 1)) / POINTS);
  return {
    fitted: false, end, mtbf_at_end: end == null ? null : mtbfAt(plan, end),
    reach: at == null ? null : { target: Number(target), at, ci: null, rising: true },
    curve: { t, mtbf: t.map((v) => mtbfAt(plan, v)) },
  };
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
