// Phased missions and undirected networks (#160): the diagram-level settings
// and the small helpers the builder, the Phases editor and the Network panel
// share. A diagram holds
//
//   phases:  [{ name, duration, not_needed?: [blockId], standby?: [blockId], guaranteed?: [blockId],
//              dormancy?: {blockId: 0–1}, start_probability?: {blockId: 0–1}, models?: {blockId: model},
//              votes?: {knodeId: n}, values?: {covariate: value},
//              block_values?: {blockId: {key: value}} }]
//   network: { source, target, terminals? }   (read as an undirected network between the two; terminals,
//              "all" or a list of node ids, asks whether every point or those stay connected instead)
//
// Both ride with the graph wherever it goes (save, validate, analyse, the
// assistant), exactly like the diagram's costs and policies.

import { formatNumber, formatPercentDecimals } from "./format.js";
import { blockName, endName, isJunction, junctionLabels } from "./rbdBuilderOps.js";

//   missions: [{ id, name, phases }]  more named missions over the same blocks, and
//   mission_name: the name of the diagram's own (phases), both set on the Explorer's Missions tab
//   (explorerMissions.js) and carried through the builder untouched.
//   mission_of: { position_id } on a mission's own RBD (one RBD per mission): its own mission is
//   that mission, named by mission_name even before it has phases.
//   mission_setup / mission_start: that mission's start, clock, starting state (New or As today) and
//   a plain mission's starting age, set on the Missions tab. The builder has no control for them but
//   must carry them, or saving the diagram resets the mission to New.
export const MISSION_KEYS = ["phases", "network", "missions", "mission_name", "mission_of", "mission_setup", "mission_start"];

// A mission's own RBD in the RBD list (GET /api/rbds: `mission` {name, position_id, position}): the
// line under its name, "Mission “Lift” on Pump station"; "" for any other diagram.
export function missionRbdLine(row) {
  const m = row?.mission;
  if (!m) return "";
  return `Mission “${m.name || "Mission"}”${m.position ? ` on ${m.position}` : ""}`;
}

// The mission keys a graph has set.
export function missionFields(graph) {
  const out = {};
  if (Array.isArray(graph?.phases) && graph.phases.length) out.phases = graph.phases;
  if (Array.isArray(graph?.missions) && graph.missions.length) out.missions = graph.missions;
  if (graph?.mission_of && typeof graph.mission_of === "object") out.mission_of = graph.mission_of;
  if (graph?.mission_name && (out.phases || out.mission_of)) out.mission_name = graph.mission_name;
  if (out.mission_of) {
    for (const k of ["mission_setup", "mission_start"]) {
      if (graph?.[k] && typeof graph[k] === "object") out[k] = graph[k];
    }
  }
  if (graph?.network && typeof graph.network === "object") out.network = graph.network;
  return out;
}

// The measures besides time (landings, starts) the diagram's own phases or any of its missions count,
// normalised ("landing"): a block whose model is in one runs on that count, so it needs no usage rate
// (the analysis's _mission_counted_units). A Set.
export function countedUnits(graph, normalize = (u) => String(u || "").trim().toLowerCase()) {
  const out = new Set();
  const lists = [graph?.phases, ...((graph?.missions || []).map((m) => m?.phases))];
  for (const phases of lists) {
    for (const p of Array.isArray(phases) ? phases : []) {
      for (const [u, v] of Object.entries(p?.usage || {})) if (v != null && v !== "") out.add(normalize(u) || String(u).trim().toLowerCase());
    }
  }
  return out;
}

export const isNetwork = (graph) => !!(graph?.network && typeof graph.network === "object");

// The network's terminals, Input and Output by default.
export function terminals(graph) {
  const n = graph?.network || {};
  return { source: n.source || "input", target: n.target || "output" };
}

// Which points must stay connected: "two" (From and To), "all" (every point) or "some" (a chosen list).
export function askedPoints(graph) {
  const many = graph?.network?.terminals;
  return many === "all" ? "all" : Array.isArray(many) ? "some" : "two";
}

// Their ids: the two terminals; the chosen ones still on the diagram; or every junction, with Input and
// Output where they're wired in (both start on every diagram) but not straight to a junction, which makes
// them that same place. The server's rule: rbd_network.points.
export function networkPoints(graph) {
  const nodes = (graph?.nodes || []).filter((n) => n && typeof n === "object");
  const asked = askedPoints(graph);
  if (asked === "some") return graph.network.terminals.filter((id) => nodes.some((n) => n.id === id));
  if (asked === "two") return Object.values(terminals(graph));
  const junctions = new Set(nodes.filter(isJunction).map((n) => n.id));
  const joined = (id) => (graph.edges || []).flatMap((e) => (e?.source === id ? [e.target] : e?.target === id ? [e.source] : []));
  const all = nodes.filter((n) => junctions.has(n.id) || (isIo(n) && joined(n.id).length)).map((n) => n.id);
  const places = all.filter((id) => junctions.has(id) || !joined(id).some((other) => junctions.has(other)));
  return places.length >= 2 ? places : all;
}

// The network setting with another question asked: "some" starts from the points it was asked about.
export function askNetwork(graph, asked) {
  const two = terminals(graph);
  return asked === "all" ? { ...two, terminals: "all" } : asked === "some" ? { ...two, terminals: networkPoints(graph) } : two;
}

// "Z1, Z2 and Z3 all connected": the points by name, or only how many when there are more than six.
export function connectedWords(names) {
  if (names.length === 2) return `${names[0]} to ${names[1]} connected`;
  return names.length > 6 ? `all ${names.length} points connected` : `${names.slice(0, -1).join(", ")} and ${names.at(-1)} all connected`;
}

// A network's connections drawn straight from point to point, and without arrows: a link works both ways
// (components/NetworkLink.jsx draws type "link").
// Every edge gets markerEnd / markerStart set to undefined as its own keys,
// not only the edges that carry an arrow: React Flow lays its
// defaultEdgeOptions (which add the arrow) under each edge as
// {...defaults, ...edge}, so an edge with no marker of its own (one loaded,
// imported or inserted without it) would otherwise get the default arrow.
export function undirectedEdges(edges) {
  return (edges || []).map((e) => {
    const cls = (e.className || "").split(/\s+/).filter(Boolean);
    return {
      ...e,
      type: "link",
      markerEnd: undefined,
      markerStart: undefined,
      className: (cls.includes("rbd-link") ? cls : [...cls, "rbd-link"]).join(" "),
    };
  });
}

const isIo = (n) => n?.type === "input" || n?.type === "output";
export const nodeLabel = (n) => (isIo(n) ? endName(n) || (n.type === "input" ? "Input" : "Output") : n?.data?.label || n?.id);

// What a network still needs before it can be analysed (null when ready):
// "no_blocks" with nothing but Input and Output, "few_points" with fewer than two points to keep
// connected, "not_connected" when no path of connections (either way) joins them.
export function networkGap(graph) {
  const nodes = (graph?.nodes || []).filter((n) => n && typeof n === "object");
  if (!nodes.some((n) => !isIo(n))) return "no_blocks";
  const points = networkPoints(graph);
  if (points.length < 2) return "few_points";
  const adj = new Map();
  for (const e of graph?.edges || []) {
    if (e?.source == null || e?.target == null) continue;
    if (!adj.has(e.source)) adj.set(e.source, []);
    if (!adj.has(e.target)) adj.set(e.target, []);
    adj.get(e.source).push(e.target);
    adj.get(e.target).push(e.source);
  }
  const seen = new Set([points[0]]);
  const stack = [points[0]];
  while (stack.length) {
    for (const next of adj.get(stack.pop()) || []) {
      if (!seen.has(next)) {
        seen.add(next);
        stack.push(next);
      }
    }
  }
  return points.every((id) => seen.has(id)) ? null : "not_connected";
}

// The nodes a terminal can be: Input, Output, every block and every junction (a point where lines
// meet, which never fails, so a terminal as good as Input or Output: NET-J03). Unnamed junctions are
// told apart by the blocks wired to them (junctionLabels). Never a vote node or a repeated copy.
export function terminalOptions(nodes, edges = []) {
  const junctions = junctionLabels(nodes, edges);
  return (nodes || [])
    .filter((n) => n && (n.type !== "knode" || isJunction(n)) && !n.data?.repeat_of)
    .map((n) => ({ value: n.id, label: junctions.get(n.id) || (n.type === "knode" ? blockName(n) : nodeLabel(n)) }));
}

// Input and Output that a network doesn't use: nothing is wired to them, and they aren't the two points
// asked about. They start on every diagram; on a network drawn or imported without them they'd sit loose
// beside it, so the canvas leaves them out.
export function idleEnds(graph) {
  if (!isNetwork(graph)) return [];
  const used = new Set((graph.edges || []).flatMap((e) => [e?.source, e?.target]));
  const asked = new Set(askedPoints(graph) === "all" ? [] : networkPoints(graph));
  const ends = (graph.nodes || []).filter((n) => isIo(n) && !used.has(n.id) && !asked.has(n.id)).map((n) => n.id);
  return (graph.nodes || []).some((n) => !isIo(n)) ? ends : [];
}

// The boxes to tick for "Some points", and the From and To lists: the points first (junctions, Input and Output once they're wired in),
// then the blocks, which are points of the network too where they stand for a station rather than a line.
export function pointChoices(options, graph, chosen = []) {
  const points = new Set(networkPoints({ ...graph, network: { terminals: "all" } }));
  const io = new Set((graph.nodes || []).filter(isIo).map((n) => n.id));
  return [...options.filter((o) => points.has(o.value)),
    ...options.filter((o) => !points.has(o.value) && (!io.has(o.value) || chosen.includes(o.value)))];
}

// The blocks a phase can do without: every block but vote nodes and
// repeated copies (a copy goes with its original).
export function phaseBlocks(nodes) {
  return (nodes || [])
    .filter((n) => n && !isIo(n) && n.type !== "knode" && !n.data?.repeat_of)
    .map((n) => ({ id: n.id, label: nodeLabel(n) }));
}

// Said when the phases are opened, not after five are typed: a phased mission takes no common-cause
// groups (the server refuses it, services/rbd/phases/build.py). "" with none.
export function phasesCcfNote(groups) {
  const n = (groups || []).filter((g) => (g?.members || []).length >= 2).length;
  if (!n) return "";
  return `This diagram has ${n} common-cause group${n === 1 ? "" : "s"}, which a phased mission doesn't take in yet. `
    + `The mission isn't calculated while ${n === 1 ? "it's" : "they're"} there; the phases are kept.`;
}

// The vote nodes, with how many branches feed each and the n drawn on it.
export function voteNodes(nodes, edges) {
  const feeding = new Map();
  for (const e of edges || []) feeding.set(e.target, (feeding.get(e.target) || 0) + 1);
  return (nodes || [])
    .filter((n) => n?.type === "knode")
    .map((n) => ({
      id: n.id,
      label: n.data?.label || "Vote node",
      n: Math.max(1, Number(n.data?.n) || 1),
      inputs: feeding.get(n.id) || 0,
    }));
}

// Phases as they're stored: trimmed names, numeric durations, no empty or
// unknown entries. Returns { phases, errors } — errors in plain words.
// The measures besides time that the diagram's blocks are counted in (landings, starts, cycles), as
// written: a phase can say how much of each it uses. A block on two clocks (hours and starts) is
// counted in its second clock. Time units (hours, days) aren't among them. Twin of
// rbd_missions.counted_measures.
const TIME_WORDS = /^(s|secs?|seconds?|mins?|minutes?|h|hrs?|hours?|d|days?|wks?|weeks?|mo|mons?|mths?|months?|y|yrs?|years?)$/i;
const capFirst = (s) => (s ? s[0].toUpperCase() + s.slice(1) : s);
export function usageUnits(nodes) {
  const seen = new Map();
  for (const n of nodes || []) {
    if (!["component", "series", "parallel"].includes(n.type)) continue;
    const m = n.data?.model;
    if (m?.kind === "two_clock") {
      if (n.type !== "component") continue;
      const second = String(m.clocks?.second_word || m.second_unit || "starts").trim();
      if (second && !TIME_WORDS.test(second) && !seen.has(second.toLowerCase())) seen.set(second.toLowerCase(), capFirst(second));
      continue;
    }
    if (m?.kind === "per_demand") {
      // A one-shot block called on once per landing: each phase counts its landings.
      const per = String(m.demands_per || "").trim();
      if (n.type === "component" && per && !TIME_WORDS.test(per) && !seen.has(per.toLowerCase())) seen.set(per.toLowerCase(), capFirst(per));
      continue;
    }
    const u = String(m?.unit || "").trim();
    if (!u || TIME_WORDS.test(u)) continue;
    if (!seen.has(u.toLowerCase())) seen.set(u.toLowerCase(), u);
  }
  return [...seen.values()];
}

// "50 landings · 2 starts" for a phase's usage.
export function usageText(usage) {
  return Object.entries(usage || {}).filter(([, v]) => v != null && v !== "")
    .map(([u, v]) => `${formatNumber(v, { sig: 6 })} ${String(u).toLowerCase()}`).join(" · ");
}

// The diagram's blocks on a life on two clocks (hours and starts): a phase can set how many starts an
// hour each makes in it. [{ id, label, words }] with the model's clock words.
export function twoClockBlocks(nodes) {
  return (nodes || []).filter((n) => n.type === "component" && n.data?.model?.kind === "two_clock")
    .map((n) => ({ id: n.id, label: n.data?.label || n.id, model: n.data.model }));
}

// The diagram's one-shot blocks called on a number of times (a chance per demand, not at a rate):
// the blocks a phase can count demands for.
export function oneShotBlocks(nodes) {
  return new Set((nodes || []).filter((n) => n.type === "component" && n.data?.model?.kind === "per_demand"
    && (n.data.model.demand_rate == null || n.data.model.demand_rate === "")).map((n) => n.id));
}

export function cleanPhases(rows, nodes) {
  const blocks = new Set(phaseBlocks(nodes).map((b) => b.id));
  const votes = new Map(voteNodes(nodes, []).map((v) => [v.id, v]));
  const errors = [];
  const seen = new Set();
  const phases = (rows || []).map((r, i) => {
    const name = String(r.name || "").trim().slice(0, 80);
    const where = name ? `“${name}”` : `Phase ${i + 1}`;
    if (!name) errors.push(`${where} needs a name.`);
    else if (seen.has(name.toLowerCase())) errors.push(`Two phases are named “${name}”.`);
    seen.add(name.toLowerCase());
    const duration = Number(r.duration);
    if (String(r.duration ?? "").trim() === "" || !Number.isFinite(duration) || duration < 0)
      errors.push(`${where} needs a duration of 0 or more.`);
    const out = { name, duration };
    const notNeeded = (r.not_needed || []).filter((id) => blocks.has(id));
    if (notNeeded.length) out.not_needed = [...new Set(notNeeded)];
    // Blocks on standby (set on the Missions tab) ride along too; not needed wins.
    const standby = (r.standby || []).filter((id) => blocks.has(id) && !notNeeded.includes(id));
    if (standby.length) out.standby = [...new Set(standby)];
    // Guaranteed working (one state per block: not needed and standby win), and how fast a standby
    // block ages while idle (its dormancy, 0–1; kept for standby blocks only).
    const guaranteed = (r.guaranteed || []).filter((id) => blocks.has(id) && !notNeeded.includes(id) && !standby.includes(id));
    if (guaranteed.length) out.guaranteed = [...new Set(guaranteed)];
    const dormancy = {};
    for (const [id, f] of Object.entries(r.dormancy || {})) {
      const x = Number(f);
      if (standby.includes(id) && Number.isFinite(x) && x > 0) dormancy[id] = Math.min(x, 1);
    }
    if (Object.keys(dormancy).length) out.dormancy = dormancy;
    // The chance a standby block starts when called on, and a block's own life model in the phase
    // (both set on the Missions tab or through the API), ride along.
    const starts = {};
    for (const [id, p] of Object.entries(r.start_probability || {})) {
      const x = Number(p);
      if (standby.includes(id) && Number.isFinite(x) && x >= 0 && x < 1) starts[id] = x;
    }
    if (Object.keys(starts).length) out.start_probability = starts;
    const models = Object.fromEntries(Object.entries(r.models || {}).filter(([id, m]) => blocks.has(id) && m));
    if (Object.keys(models).length) out.models = models;
    const v = {};
    for (const [id, n] of Object.entries(r.votes || {})) {
      const num = Number(n);
      if (!votes.has(id) || String(n ?? "").trim() === "") continue;
      if (!Number.isInteger(num) || num < 1) errors.push(`${where}: a vote count must be a whole number of 1 or more.`);
      else v[id] = num;
    }
    if (Object.keys(v).length) out.votes = v;
    // A phase's covariate values (set on the Missions tab) ride along: the blocks' own kept only
    // for blocks still in the diagram.
    // A one-shot block's demands in the phase (how many times it is called on): whole numbers from 0.
    const shots = oneShotBlocks(nodes);
    const d = {};
    for (const [id, n] of Object.entries(r.demands || {})) {
      if (!shots.has(id) || String(n ?? "").trim() === "") continue;
      const num = Number(n);
      if (!Number.isInteger(num) || num < 0) errors.push(`${where}: a one-shot block's demands must be a whole number of 0 or more.`);
      else d[id] = num;
    }
    if (Object.keys(d).length) out.demands = d;
    // How much of a measure besides time the phase uses ({Landings: 50}): numbers of 0 or more.
    const use = {};
    for (const [u, v] of Object.entries(r.usage || {})) {
      if (String(v ?? "").trim() === "") continue;
      const num = Number(v);
      if (!Number.isFinite(num) || num < 0) errors.push(`${where}: its ${String(u).toLowerCase()} must be a number of 0 or more.`);
      else use[u] = num;
    }
    if (Object.keys(use).length) out.usage = use;
    // A two-clock block's rate in the phase (starts per hour), in place of its own.
    const twoClock = new Set(twoClockBlocks(nodes).map((b) => b.id));
    const rates = {};
    for (const [id, v] of Object.entries(r.usage_rates || {})) {
      if (!twoClock.has(id) || String(v ?? "").trim() === "") continue;
      const num = Number(v);
      if (!Number.isFinite(num) || num < 0) errors.push(`${where}: a usage rate must be a number of 0 or more.`);
      else rates[id] = num;
    }
    if (Object.keys(rates).length) out.usage_rates = rates;
    if (r.values && Object.keys(r.values).length) out.values = { ...r.values };
    const bv = Object.fromEntries(Object.entries(r.block_values || {}).filter(([id]) => blocks.has(id)));
    if (Object.keys(bv).length) out.block_values = bv;
    return out;
  });
  return { phases, errors };
}

// A reliability as a percentage that never rounds up to 100% (#160): enough
// decimals that its complement keeps two significant figures near 1.
export function reliabilityPercent(v) {
  const r = Number(v);
  if (v == null || !Number.isFinite(r)) return "—";
  const q = 1 - r;
  if (q <= 0) return "100%";
  // From 90% up, four significant figures, so a week-on-week change shows (FLT-J08: 97.85% and
  // 97.79% both read "97.8%"); trailing zeros dropped ("98%").
  if (r < 0.9) return `${formatNumber(r * 100)}%`;
  if (r < 0.99) return formatPercentDecimals(r, { decimals: 2, trim: true });
  const decimals = Math.min(8, Math.max(1, Math.ceil(-Math.log10(q * 100)) + 1));
  return formatPercentDecimals(r, { decimals });
}

// A network's importance rows, the most to gain first (a server that gave no gains: as it sent them).
export function networkRows(importance) {
  return [...(importance || [])].sort((a, b) => (b.improvement ?? 0) - (a.improvement ?? 0));
}

// The blocks tied for the most on one measure ("birnbaum", "improvement"), within a part in a million: a
// symmetric network often has several. None when nothing scores above zero.
export function tiedTop(importance, key) {
  const best = Math.max(0, ...(importance || []).map((r) => r[key] ?? 0));
  return best > 0 ? importance.filter((r) => (r[key] ?? 0) >= best * (1 - 1e-6)) : [];
}

// The whole-mission curve a mission result carries (A18), ready to draw: {t, r, lower, upper,
// boundaries: [{t, next}]} — each boundary where a phase begins (after the first), named after it,
// only for missions of up to 8 phases (more would crowd the chart's top). null when the result has
// no curve (a mission still waiting on values, or too large to work out exactly).
export function missionCurve(result) {
  const c = result?.curve;
  if (result?.reliability == null || !c || !Array.isArray(c.t) || c.t.length < 2) return null;
  const t = c.t.map(Number);
  const r = c.reliability.map(Number);
  const band = Array.isArray(c.lower) && Array.isArray(c.upper) && c.lower.length === t.length;
  const rows = (result.phases || []).filter((p) => !p.waiting);
  const boundaries = rows.length <= 8
    ? rows.slice(1).map((p) => ({ t: Number(p.start ?? 0), next: p.name })).filter((b) => b.t > 0 && b.t < t[t.length - 1])
    : [];
  return { t, r, lower: band ? c.lower.map(Number) : null, upper: band ? c.upper.map(Number) : null, boundaries };
}

// The blocks after the first (the weakest) that drive a phase's failures, each at least 1% of them:
// [{label, share}]. ``row``: a mission result's phase.
export function otherDrivers(row) {
  return (row?.drivers || []).slice(1).filter((d) => Number(d.share) >= 0.01);
}

// Where the phases' names go on the mission curve: above the plot, on up to ``rows`` lines, each at its
// boundary's own dashed line, which runs up to it (``row`` lines). They're placed from the last phase back,
// a later one on a lower line, so they read top to bottom in the order they happen and no line runs through
// a name. A name runs right from its line, or left of it at the chart's right edge when that doesn't reach
// the phase before. When one doesn't fit (a phone), every phase takes its number instead, and the chart's
// key says which is which. Widths are estimated from the characters at the chart's 11px label font.
// ``boundaries``: [{t, next}], the first phase at 0 among them; ``span``: the x-axis length in the diagram's
// unit; ``plotPx``: the plot area's width in pixels. Returns { labels: [{...boundary, text, row, side}],
// numbered }; a number with no room either is left off (its line stays, and the key names it).
export const PHASE_LABEL_CHAR_PX = 6.2;
export function phaseLabels(boundaries, span, plotPx, { rows = 3, gapPx = 8 } = {}) {
  const s = Number(span);
  const px = Number(plotPx);
  if (!(s > 0) || !(px > 0)) return { labels: [], numbered: false };
  const phases = [...(boundaries || [])].sort((a, c) => a.t - c.t).map((b, i) => ({ ...b, n: i + 1, x: (Number(b.t) / s) * px }));
  const place = (textOf) => {
    const taken = Array.from({ length: rows }, () => []);
    const clear = (row, a, z) => taken[row].every(([p, q]) => z + gapPx <= p || a >= q + gapPx);
    const out = [];
    for (const { n, x, ...b } of [...phases].reverse()) {
      const text = textOf(b, n);
      const w = text.length * PHASE_LABEL_CHAR_PX + 3;
      const side = x + w <= px ? "right" : "left";
      const [a, z] = side === "right" ? [x, x + w] : [x - w, x];
      if (side === "left" && a < (phases[n - 2]?.x ?? 0) + gapPx) continue;
      const row = taken.findIndex((_, r) => clear(r, a, z));
      if (row < 0) continue;
      taken[row].push([a, z]);
      for (let r = 0; r < row; r += 1) taken[r].push([x, x]); // its line, up through the names below
      out.unshift({ ...b, text, row, side });
    }
    return out;
  };
  const named = place((b) => String(b.next ?? ""));
  return named.length === phases.length ? { labels: named, numbered: false } : { labels: place((_, n) => String(n)), numbered: true };
}

// The key to a chart's numbered phases: "1 Start-up, 2 Commissioning, 3 Full production".
export const phaseKey = (boundaries) => boundaries.map((b, i) => `${i + 1}\u00a0${b.next}`).join(", ");

// A check whose blocks are counted only by the phases of a mission (landings, with no usage rate):
// the Calculator's answers over time have nothing to count them by, so it asks for none (the server
// would refuse it beside the mission's good answer). Returns the measure in words ("landings"), or "".
export function missionOnly(validation) {
  const v = validation || {};
  if (!v.mission_counts?.length || !v.needs_rate?.length) return "";
  return String(v.needs_rate[0].from || v.mission_counts[0] || "");
}
