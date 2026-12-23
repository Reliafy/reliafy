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
