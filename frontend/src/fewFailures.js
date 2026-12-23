// One failure or none in a dataset: what the Model step says, and the counts a chance per check starts from
// (components/FewFailures.jsx). `split`: { failed, running, left, interval } units, by the count column where
// there is one, so the words don't say rows. `prior`: whether this data can take one.
import { formatCount } from "./format.js";

export function fewFailures(split, { prior = true } = {}) {
  if (!split) return null;
  const n = (v) => Number(v) || 0;
  const failures = n(split.failed) + n(split.left) + n(split.interval);
  const total = failures + n(split.running);
  if (failures > 1 || total < 2) return null;
  const words = (failures === 1 ? `One failure among ${formatCount(total)}: most distributions need two. `
    : `No failure among ${formatCount(total)}: a distribution can't be fitted to them alone. `)
    + (prior ? "A prior adds a life you already have. " : "") + "If each one is a check or a demand, the counts give the chance per check.";
  return { failures, total, words };
}

// A plain fit made from one failure (one found at a check, say, which the server fits where it refuses one seen at its
// time): what goes above its numbers. Null for a prior's fit, a one-parameter one (a rate can come from one failure),
// and one already said to have no finite estimate.
export function oneFailureFit(result, split = null) {
  const s = split || result?.split;
  if (!s || result?.kind !== "distribution" || result.params_only || result.no_finite_maximum) return null;
  if (String(result.method || "").startsWith("bayes") || (result.params || []).some((p) => p.credible) || (result.params || []).length < 2) return null;
  const n = (v) => Number(v) || 0;
  if (n(s.failed) + n(s.other) !== 1 || n(s.running) < 1) return null;
  const total = 1 + n(s.running);
  return {
    failures: 1, total,
    title: `One failure among ${formatCount(total)}: most distributions need two.`,
    text: "Its shape and its scale can't both come from one failure. The curve here is one of many that fit these rows as well, and the parameters, the B10 and the mean go with it.",
  };
}
