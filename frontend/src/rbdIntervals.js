// The Design tab's interval chooser (components/RbdIntervals.jsx): which blocks have an interval to
// choose, and a chosen plan written on the canvas.
import { splitIdentical } from "./rbdBuilderOps.js";
import { dutyWords, hasDuty, unitsOf, withTaskBasis } from "./rbdMaintenancePlan.js";

const KINDS = new Set(["component", "series", "parallel"]);

// The blocks with age replacement and with proof tests (tests that miss some failures included,
// #323). A Series or Parallel (n identical) block's task is every unit's.
export function maintainedBlocks(graph) {
  const out = { replacement: [], proof_test: [] };
  for (const n of graph.nodes || []) {
    if (!KINDS.has(n.type) || n.data?.repeat_of) continue;
    const d = n.data || {};
    if (unfinishedAge(d)) continue; // in unplannedBlocks, with what's still missing
    if (d.preventive && (d.preventive.policy || "age") === "age") out.replacement.push(n);
    else if (d.inspection) out.proof_test.push(n);
  }
  return out;
}

const blank = (v) => v == null || String(v).trim() === "";
// "Replace at age" picked in the Maintenance plan and nothing typed yet: no age, time or cost. There's
// nothing to choose its age by, so it's asked for with the blocks that have no planned work.
export const unfinishedAge = (d = {}) => !!d.preventive && (d.preventive.policy || "age") === "age"
  && ["interval", "duration", "cost"].every((k) => blank(d.preventive[k]));

// The blocks that fail, are repaired and have no planned work yet (or none of its figures): an age can
// be chosen for them once their planned job's time or cost is known.
export function unplannedBlocks(graph) {
  return (graph.nodes || []).filter((n) => KINDS.has(n.type) && !n.data?.repeat_of && n.data?.model && n.data?.repair
    && (!n.data.preventive || unfinishedAge(n.data)) && !n.data.inspection);
}

// Whether the Design tab would work out this block's age or interval: it has one already (a block replacement's
// fixed times aside), or it fails, is repaired and has no planned work yet. ``model`` and ``repair``: as its open
// dialog has them.
export function choosesInterval(type, data, { model, repair } = {}) {
  const d = data || {};
  if (!KINDS.has(type) || d.repeat_of) return false;
  if (d.preventive) return (d.preventive.policy || "age") === "age";
  return !!d.inspection || !!(model && repair);
}

// The groups the Design tab doesn't work on (a repairable diagram), named: "Pumps, Motors stay as drawn:
// Design doesn't work on standby groups." Null with none.
const LEFT_OUT = { standby: "standby groups", loadshare: "load-sharing groups", subsystem: "sub-systems" };
export function designLeavesOut(graph) {
  const out = (graph.nodes || []).filter((n) => LEFT_OUT[n.type]);
  if (!out.length) return null;
  const kinds = [...new Set(out.map((n) => LEFT_OUT[n.type]))].join(" or ");
  const names = out.slice(0, 3).map((n) => n.data?.label || n.id).join(", ") + (out.length > 3 ? ` and ${out.length - 3} more` : "");
  return { kinds, standby: out.some((n) => n.type === "standby"),
    line: `${names} stay${out.length > 1 ? "" : "s"} as drawn: Design doesn't work on ${kinds}.` };
}

// The Design tab's heading and line with nothing for it to work on: {title, body, calc}. With only groups it
// leaves out, the heading says so instead of offering them the cheapest copies; `calc`: the Calculator says
// what one more spare gains.
export function designNeeds(graph) {
  const left = designLeavesOut(graph);
  const calc = !!left?.standby;
  const gains = calc ? " The Calculator's Which change gains most? shows what one more spare gains; give each spare its price there (Add costs to change…) to rank them by benefit per cost." : "";
  if (left && !(graph.nodes || []).some((n) => KINDS.has(n.type))) {
    return { calc, title: `Design doesn't work on ${left.kinds}`,
      body: `${left.line.split(":")[0]}.${gains} Design finds the cheapest copies, and the best maintenance intervals, of single, series and parallel blocks.` };
  }
  return { calc, title: "Design: the cheapest copies of each block, and the best maintenance intervals",
    body: `It needs a single, series or parallel block with a life and a repair, or a purchase price (double-click a block).${left ? ` ${left.line}${gains}` : ""}` };
}

const amount = (v) => (String(v ?? "").trim() !== "" && Number(v) > 0 ? Number(v) : null);
const hasJob = (job) => amount(job?.duration) != null || amount(job?.cost) != null;

// The diagram with the planned jobs typed for its unplanned blocks ({id: {duration, cost}}), each an
// age replacement with its age left blank for the search to choose; and the ids of those blocks. An
// unfinished task left blank here runs to failure, as the table says.
export function withPlannedJobs(graph, jobs) {
  const asked = unplannedBlocks(graph);
  const ids = asked.filter((n) => hasJob(jobs[n.id])).map((n) => n.id);
  const without = asked.filter((n) => n.data.preventive && !ids.includes(n.id)).map((n) => n.id);
  if (!ids.length && !without.length) return { graph, ids };
  const nodes = graph.nodes.map((n) => {
    if (without.includes(n.id)) {
      const { preventive: _none, ...data } = n.data;
      return { ...n, data };
    }
    if (!ids.includes(n.id)) return n;
    const duration = amount(jobs[n.id].duration);
    const cost = amount(jobs[n.id].cost);
    return { ...n, data: { ...n.data, preventive: { ...n.data.preventive, policy: "age", interval: "", ...(duration != null ? { duration } : {}), ...(cost != null ? { cost } : {}) } } };
  });
  return { graph: { ...graph, nodes }, ids };
}

// What a plan's running cost saves on running to failure: {rate, share}, or null without both.
export function savedOn(never, fig) {
  if (!(never?.cost_rate > 0) || fig?.cost_rate == null) return null;
  const rate = never.cost_rate - fig.cost_rate;
  return { rate, share: rate / never.cost_rate };
}

// How many units a block stands for (n of an n-identical block, else 1).
export const unitCount = (n) => (n.type === "component" ? 1 : unitsOf(n.data));

// How the blocks drawn as several identical units are taken to run, beside the ages chosen for them:
// "Transfer pumps: 2 units, each runs all the time". (Standby groups aren't chosen for here.)
export const unitsRunning = (graph) => (graph?.nodes || []).filter((n) => KINDS.has(n.type) && unitCount(n) > 1)
  .map((n) => `${n.data?.label || n.id}: ${unitCount(n)} units, each ${dutyWords(hasDuty(n.data) ? n.data.duty : null).replace(/^R/, "r")}`);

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
