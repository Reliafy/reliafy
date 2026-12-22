// The Design tab's interval chooser (components/RbdIntervals.jsx): which blocks have an interval to
// choose, and a chosen plan written on the canvas.
import { splitIdentical } from "./rbdBuilderOps.js";
import { unitsOf, withTaskBasis } from "./rbdMaintenancePlan.js";

const KINDS = new Set(["component", "series", "parallel"]);

// The blocks with age replacement and with proof tests (tests that miss some failures included,
// #323). A Series or Parallel (n identical) block's task is every unit's.
export function maintainedBlocks(graph) {
  const out = { replacement: [], proof_test: [] };
  for (const n of graph.nodes || []) {
    if (!KINDS.has(n.type) || n.data?.repeat_of) continue;
    const d = n.data || {};
    if (d.preventive && (d.preventive.policy || "age") === "age") out.replacement.push(n);
    else if (d.inspection) out.proof_test.push(n);
  }
  return out;
}

// How many units a block stands for (n of an n-identical block, else 1).
export const unitCount = (n) => (n.type === "component" ? 1 : unitsOf(n.data));

// The rows a plan can't write here: a block inside a sub-system is set in that diagram.
export const setElsewhere = (rows) => rows.filter((r) => r.inside);
// The n-identical blocks whose units are tested at different times: written, each is drawn as its units.
export const drawnApart = (rows) => [...new Map(rows.filter((r) => r.unit_of && !r.inside).map((r) => [r.unit_of.id, r.unit_of])).values()];

// The diagram with the blocks in ``apart`` drawn as their units, and the plan's rows for those units
// named by the blocks they became.
function unitsDrawn(graph, rows, apart) {
  let { nodes = [], edges = [] } = graph;
  const became = {};
  let next = 1 + Math.max(0, ...nodes.map((n) => parseInt(String(n.id).replace(/^\D+/, ""), 10)).filter(Number.isFinite));
  for (const block of apart) {
    const ids = Array.from({ length: block.n + 1 }, (_, i) => `${i < block.n ? "c" : "k"}${next + i}`);
    const out = splitIdentical({ nodes, edges }, block.id, ids);
    if (!out) continue;
    next += block.n + 1;
    ({ nodes, edges } = out);
    rows.filter((r) => r.unit_of?.id === block.id).forEach((r, i) => { became[r.id] = out.units[i]; });
  }
  return { nodes, edges, rows: rows.map((r) => (became[r.id] ? { ...r, id: became[r.id] } : r)) };
}

// The diagram with a plan's rows on its blocks (as rbd_intervals.apply_plan): each interval, a proof
// test's first test, and "never" removing the schedule.
export function applyIntervals(graph, planned) {
  const { nodes, edges, rows } = unitsDrawn(graph, planned, drawnApart(planned));
  const byId = Object.fromEntries(rows.map((r) => [r.id, r]));
  const written = nodes.map((n) => {
    const r = byId[n.id];
    if (!r) return n;
    const data = { ...n.data };
    if (data.preventive) {
      if (r.never) delete data.preventive;
      // In the task's own unit, as the plan answers: a running-hours task stays one (#365).
      else data.preventive = { ...withTaskBasis(data).preventive, interval: r.interval };
    } else if (data.inspection) {
      const test = { ...data.inspection, interval: r.interval };
      if (r.offset) test.offset = r.offset;
      else delete test.offset;
      data.inspection = test;
    }
    return { ...n, data };
  });
  return { ...graph, nodes: written, edges };
}
