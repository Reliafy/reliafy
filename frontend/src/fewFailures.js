// One failure or none in a dataset: what the Model step says, and the counts a chance per check starts from
// (components/FewFailures.jsx). `split`: { failed, running, left, interval } rows.
import { formatCount } from "./format.js";

export function fewFailures(split) {
  if (!split) return null;
  const n = (v) => Number(v) || 0;
  const failures = n(split.failed) + n(split.left) + n(split.interval);
  const total = failures + n(split.running);
  if (failures > 1 || total < 2) return null;
  const words = (failures === 1 ? `One failure in ${formatCount(total)} rows: most distributions need two. `
    : `No failure in ${formatCount(total)} rows: a distribution can't be fitted to them alone. `)
    + "A prior adds a life you already have. If each row is one check or one demand, the counts give the chance per check.";
  return { failures, total, words };
}
