// What each block needs (the Targets tab): how far it is from it, and the furthest first.
import { pctNear1 } from "./rbdCapacity.js";
import { pointsAt } from "./components/availabilityPrecision.js";

const decimals = (text) => (/\.(\d+)/.exec(text)?.[1] || "").length;

// Needs less Now, in percentage points, at the figures the two are shown with: "+3.07".
export function toGain(b) {
  if (b.current == null || b.required == null) return "—";
  return pointsAt(b.required - b.current, Math.max(decimals(pctNear1(b.current)), decimals(pctNear1(b.required))));
}

// The furthest from what it needs first; blocks with no life yet, so nothing to compare, last as drawn.
export function furthestFirst(blocks) {
  const gap = (b) => (b.current == null ? -Infinity : b.required - b.current);
  return blocks.map((b, i) => [b, i]).sort(([a, i], [b, j]) => (gap(a) === gap(b) ? i - j : gap(b) - gap(a))).map(([b]) => b);
}
