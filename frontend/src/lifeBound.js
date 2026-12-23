// Life bounds shown as the workspace rule has them: 90% one-sided, a lower bound on
// life (the time left, the crossing time). A degradation item's prediction carries a
// two-sided interval at 1 - alpha_ci (equal tails), so its lower end is a one-sided
// lower bound at 1 - alpha_ci / 2: an 80% interval's lower end is the 90% bound.
import { formatBound, formatWithUnit } from "./format.js";

import { LEVEL, LEVEL_TEXT, levelPct } from "./levels.js";

// The one-sided level a stored two-sided interval's lower end has: 0.2 → 0.9.
export function oneSidedLevel(alpha, fallback = 0.05) {
  const a = Number(alpha);
  return 1 - (Number.isFinite(a) && a > 0 && a < 1 ? a : fallback) / 2;
}

// The two-sided confidence to ask for, for a one-sided lower bound at `level`: 0.9 → 0.8.
export const twoSidedFor = (level) => Math.round((2 * Number(level) - 1) * 1000) / 1000;

// Whether a stored prediction is already at the one-sided `level` (no round trip needed).
export const atLevel = (pred, level) => pred?.alpha_ci != null
  && Math.abs(oneSidedLevel(pred.alpha_ci) - Number(level)) < 1e-6;

// "90%", "97.5%".
export const levelText = (level) => levelPct(level);

// A tracked item's life left: "4,590 hours (at least 4,290, 90% one-sided)". Never the interval's upper
// end: life bounds are lower bounds.
export function rulBoundText(pred, unit = "") {
  if (!pred || pred.method === "error" || pred.rul == null) return "—";
  const lo = (pred.rul_interval || [])[0];
  return formatBound(pred.rul, { lower: lo == null ? null : Math.max(0, lo) },
    { side: "lower", level: oneSidedLevel(pred.alpha_ci), unit, form: "sentence" });
}

// Its 90% lower bound alone, for a table's own column: "5.42 years", rounded down. "—" with none at 90%.
export function rulLowerText(pred, unit = "") {
  const lo = (pred?.rul_interval || [])[0];
  if (lo == null || !atLevel(pred, 0.9)) return "—";
  return formatWithUnit(Math.max(0, lo), unit, { round: "down" });
}

// The crossing's one-sided lower bound: {level ("90%"), lower} (the page labels it), or null.
export function crossingBound(pred) {
  const lo = (pred?.failure_time_interval || [])[0];
  if (lo == null) return null;
  return { level: levelText(oneSidedLevel(pred.alpha_ci)), lower: lo };
}

// A tracked fleet as CSV: each item's life left after its last reading and its crossing, each with the 90%
// one-sided lower bound (blank where the prediction has none at 90%).
export function trackedCsvRows(items, unit = "", health = () => "") {
  const u = unit ? ` (${unit})` : "";
  const low = (pred, key) => (atLevel(pred, LEVEL) ? pred[key]?.[0] ?? "" : "");
  return [
    ["Item", "Health", `Life left after the last reading${u}`, `Life left, at least (${LEVEL_TEXT} one-sided)${u}`,
      `Predicted crossing${u}`, `Crossing, not before (${LEVEL_TEXT} one-sided)${u}`, `Last read at${u}`, "Readings"],
    ...(items || []).map((it) => {
      const pred = it.prediction && it.prediction.method !== "error" ? it.prediction : {};
      const left = low(pred, "rul_interval");
      return [it.name, health(it.prediction), pred.rul ?? "", left === "" ? "" : Math.max(0, left), pred.failure_time ?? "",
        low(pred, "failure_time_interval"), pred.last_t ?? it.measurements?.at(-1)?.t ?? "", it.n_measurements ?? ""];
    }),
  ];
}

// Tracked items by the life they have left, the least first: who needs attention is at the top, not whoever
// was registered last. One with no prediction goes last.
export const soonestFirst = (items) => [...(items || [])].sort((a, b) => {
  const [x, y] = [a, b].map((it) => it.prediction?.rul ?? Infinity);
  return x === y ? 0 : x - y;
});
