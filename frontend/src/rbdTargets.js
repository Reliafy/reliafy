// What each block needs (the Targets tab): how far it is from it, and the furthest first.
import { pctNear1 } from "./rbdCapacity.js";
import { formatNumber, formatPercentDecimals } from "./format.js";
import { pointsAt } from "./components/availabilityPrecision.js";

const decimals = (text) => (/\.(\d+)/.exec(text)?.[1] || "").length;

// Left as it is: fixed, or a block the method doesn't touch.
const same = (a, b) => a != null && b != null && Math.abs(a - b) <= 1e-9 * Math.abs(b);

// What a block needs, as a fraction at the decimals shown: rounded up, so that blocks which only just meet
// the figures on the page still meet the target (99.502% read 99.50%, and five of those came to 98.995%).
// Never up to 100%: that takes more decimals. A block left as it is keeps its own figure, rounded as Now is.
function neededShown(b) {
  const v = b.required;
  let d = decimals(pctNear1(v));
  if (b.fixed || same(b.current, v) || !(v > 0 && v < 1)) return { v, d };
  for (; d <= 10; d += 1) {
    const up = Math.ceil(v * 100 * 10 ** d - 1e-7) / 10 ** d;
    if (up < 100) return { v: up / 100, d };
  }
  return { v, d };
}

export function neededText(b) {
  if (b.required == null || !Number.isFinite(b.required)) return "—";
  // The held block's own figure as the target ("Try 98%") leaves nothing for the rest to give away.
  if (b.required >= 1 && !b.fixed && !same(b.current, b.required)) return "100% (can never fail)";
  const { v, d } = neededShown(b);
  return v < 1 ? formatPercentDecimals(v, { decimals: d }) : pctNear1(v);
}

// The mean life that gives it, rounded up as well, and a repair time rounded down: the side that meets it.
export const neededLife = (v) => formatNumber(v, { round: "up" });
export const neededRepair = (v) => formatNumber(v, { round: "down" });

// Needs less Now, in percentage points, at the figures the two are shown with: "+3.07".
export function toGain(b) {
  if (b.current == null || b.required == null) return "—";
  const need = neededShown(b);
  return pointsAt(need.v - b.current, Math.max(decimals(pctNear1(b.current)), need.d));
}

// The furthest from what it needs first; blocks with no life yet, so nothing to compare, last as drawn.
export function furthestFirst(blocks) {
  const gap = (b) => (b.current == null ? -Infinity : b.required - b.current);
  return blocks.map((b, i) => [b, i]).sort(([a, i], [b, j]) => (gap(a) === gap(b) ? i - j : gap(b) - gap(a))).map(([b]) => b);
}

// The diagram as a picture of the answer: every block a plain card with what it needs.
// ``unweighted``: the ids given a weight of 0, which stay where the method starts them.
export function needsDiagram(graph, blocks, unweighted = []) {
  const need = Object.fromEntries(blocks.map((b) => [b.id, unweighted.includes(b.id) ? `${neededText(b)}, weight 0`
    : `${b.fixed ? "fixed at" : "needs"} ${neededText(b).replace(/ \(.*/, "")}`])); // a card has room for the figure
  const drawn = new Set(["input", "output", "knode"]);
  return {
    nodes: (graph.nodes || []).map((n) => (drawn.has(n.type) ? n : {
      ...n, type: "component",
      data: n.data?.repeat_of ? n.data : { label: n.data?.label || n.id, note: need[n.id] || "" },
    })),
    edges: graph.edges || [],
  };
}

// Why a target is out of reach: the blocks the settings keep where they are, from the server's list.
// ``high``: the most the system can reach, said where the one block held is what sets it.
export function heldWords(held, high = null) {
  const words = (h) => (h.why === "fixed" ? `${h.label} is fixed at ${pctNear1(h.at)}` : `${h.label} has a weight of 0, so it stays at ${pctNear1(h.at)}`);
  const sets = (held || []).length === 1 && high != null && Math.abs(held[0].at - high) < 1e-6;
  return (held || []).length ? `${held.map(words).join("; ")}${sets ? ", and the system can't be better than that" : ""}.` : "";
}
