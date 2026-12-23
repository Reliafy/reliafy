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

// The diagram as a picture of the answer: every block a plain card with what it needs.
export function needsDiagram(graph, blocks) {
  const need = Object.fromEntries(blocks.map((b) => [b.id, `${b.fixed ? "fixed at" : "needs"} ${pctNear1(b.required)}`]));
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
