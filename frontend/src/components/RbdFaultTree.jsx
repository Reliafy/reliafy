import { useEffect, useMemo, useRef, useState } from "react";
import ReactFlow, {
  BaseEdge,
  Controls,
  Handle,
  Position,
  ReactFlowProvider,
  useReactFlow,
} from "reactflow";
import { rbdFaultTree } from "../api.js";
import ValidationPanel, { graphSignature } from "./RbdValidation.jsx";
import RbdEmptyState from "./RbdEmptyState.jsx";
import { diagramGap } from "../rbdReadiness.js";
import { formatCount, formatPercent, formatPlain, formatProbability, roundSig } from "../format.js";
import { shareText } from "../faultTree.js";
import "./RbdFaultTree.css";
import ScrollCue from "./ui/ScrollCue.jsx";
import Callout from "./ui/Callout.jsx";
import Field from "./ui/Field.jsx";
import QuantityInput from "./ui/QuantityInput.jsx";
import ColumnTip from "./ui/ColumnTip.jsx";

// The RBD builder's "Fault tree" tab (#101): a read-only view of the diagram's
// failure logic. The server converts the diagram with RePyability's
// FaultTree.from_rbd — a series block is an OR gate, a parallel block an AND
// gate, a k-of-n block a VOTE gate — and evaluates the top event (the system
// failing) at a time t, with the ranked minimal cut sets and each basic
// event's importance. Drawn top-down on its own React Flow canvas; deep or
// wide trees start collapsed and expand gate by gate.

const NODE_W = 184;
// A gate's drawn height: its box, stem and symbol (an event's is less).
const NODE_H = 150;
const GAP_X = 22;
const LEVEL_H = 158;
// Nodes shown before the rest of the tree starts collapsed.
const INITIAL_BUDGET = 48;
// A gate with more inputs than this shows its likeliest few, then "+N more".
const WIDE = 8;
const WIDE_SHOWN = 6;
// The tree is framed no smaller than this: a wide tree is panned, not shrunk
// to specks (its text is drawn large enough to read at this zoom).
const MIN_FRAME_ZOOM = 0.5;
// The canvas is as tall as the framed tree, between these (px), plus a margin
// above and below it.
const CANVAS_MIN = 220;
const CANVAS_MAX = 720;
const CANVAS_MARGIN = 20;
// Rows shown in the tables before "Show all".
const TABLE_ROWS = 15;

// Probabilities: one form on the canvas, the tiles and the tables (format.js formatProbability:
// decimals at 3 significant figures, never scientific). Importance ratios (Birnbaum, RAW, RRW) in
// plain figures too.
const fmtP = (v) => formatProbability(v);
const fmtX = (v) => formatPlain(v);
// The time evaluated at, the same text in the box and in the heading (four figures).
const timeText = (t) => String(roundSig(Number(t), 4));
// Shares of the top event (cut sets, criticality, F-V): one form, a percentage to
// 3 significant figures (faultTree.js shareText).
const fmtPct = shareText;
const fullLabel = (e) => [...(e.path || []), e.label].join(" › ");

// How the tree is read off the diagram (the caption's "?").
const FT_HOW = "Series blocks become OR gates, parallel blocks AND gates, and k-of-n blocks VOTE gates on the failures that defeat them.";
const FT_HOW_REPAIRABLE = "Each basic event is a block's long-run unavailability. The top event is the system's exact long-run unavailability, averaged over the proof-test cycle and with its common-cause groups (the Calculator's figure; for a safety function, the PFDavg).";

// Gate symbols, output at the top and inputs along the bottom, as fault-tree handbooks draw them:
// AND a flat-bottomed dome, OR a curved shield, VOTE the shield with k/n; NOT the shield with an
// inverting circle at its output; PAND the AND dome with a bar across it; SPARE a box with the
// spare's smaller box inside; SEQ a box with an arrow (the order).
const AND_PATH = "M5 34 L5 18 A18 16 0 0 1 41 18 L41 34 Z";
const OR_PATH = "M5 34 Q23 24 41 34 Q40 13 23 2 Q6 13 5 34 Z";
function GateSymbol({ kind, k, n }) {
  let body;
  if (kind === "and") body = <path d={AND_PATH} />;
  else if (kind === "pand") body = <><path d={AND_PATH} /><path className="ft-symbol-line" d="M5 27 L41 27" /></>;
  else if (kind === "not") body = <><path d="M5 34 Q23 24 41 34 Q40 17 23 8 Q6 17 5 34 Z" /><circle cx="23" cy="4.5" r="3.5" /></>;
  else if (kind === "spare") body = <><path d="M5 4 L41 4 L41 34 L5 34 Z" /><path d="M14 20 L32 20 L32 34 L14 34 Z" /></>;
  else if (kind === "seq") body = <><path d="M5 4 L41 4 L41 34 L5 34 Z" /><path className="ft-symbol-line" d="M12 19 L32 19 M27 14 L32 19 L27 24" /></>;
  else body = <path d={OR_PATH} />;
  return (
    <svg className={`ft-symbol ft-symbol-${kind}`} width="46" height="36" viewBox="0 0 46 36" aria-hidden="true">
      {body}
      {kind === "vote" && (
        <text x="23" y="26" textAnchor="middle">{`${k}/${n}`}</text>
      )}
    </svg>
  );
}

const KIND_NAMES = { or: "OR", and: "AND", vote: "VOTE", not: "NOT", pand: "PAND", spare: "SPARE", seq: "SEQ" };

function GateNode({ data }) {
  const { gate, title, sub, collapsed, hidden } = data;
  return (
    <div className={"ft-gate" + (collapsed ? " collapsed" : "")} title={data.tip}>
      <Handle type="target" position={Position.Top} isConnectable={false} />
      <div className={"ft-box" + (gate.role === "top" ? " ft-box-top" : "")}>
        <div className="ft-box-title">{title}</div>
        {sub && <div className="ft-box-sub">{sub}</div>}
        <div className="ft-box-meta">
          <span className="ft-code">{gate.id}</span>
          <span className="ft-p">P = {fmtP(gate.probability)}</span>
        </div>
        {gate.repeated && <span className="ft-tag">repeated</span>}
      </div>
      <div className="ft-stem" />
      <GateSymbol kind={gate.kind} k={gate.k} n={gate.inputs.length} />
      {collapsed && <div className="ft-more-below">+{hidden} below</div>}
      <Handle type="source" position={Position.Bottom} isConnectable={false} />
    </div>
  );
}

function EventNode({ data }) {
  const { event } = data;
  const ccf = event.node_type === "ccf";
  return (
    <div className={"ft-event" + (event.pinned ? " pinned" : "")} title={data.tip}>
      <Handle type="target" position={Position.Top} isConnectable={false} />
      <div className={"ft-box" + (ccf ? " ft-box-ccf" : "")}>
        <div className="ft-box-title">{event.label}</div>
        <div className="ft-box-meta">
          <span className="ft-p">P = {fmtP(event.probability)}</span>
        </div>
        {event.pinned && <span className="ft-tag ft-tag-pin">pinned {event.pinned}</span>}
        {!event.pinned && event.repeated && <span className="ft-tag">{ccf ? "shared" : "repeated"}</span>}
        {!event.pinned && event.one_shot && (
          <span className="ft-tag" title={event.one_shot}>{event.fixed_probability ? "fixed probability" : "per demand"}</span>
        )}
      </div>
      <div className="ft-stem" />
      <span className={"ft-circle" + (ccf ? " ft-circle-ccf" : "")}>{ccf ? "CC" : ""}</span>
    </div>
  );
}

function MoreNode({ data }) {
  return (
    <div className="ft-more-node" title="Show every input of this gate">
      <Handle type="target" position={Position.Top} isConnectable={false} />
      +{data.count} more
    </div>
  );
}

const NODE_TYPES = { gate: GateNode, event: EventNode, more: MoreNode };

// A gate's inputs hang off one horizontal bus just above them, so siblings
// share a single rail (React Flow's step edges bend at each pair's midpoint).
function BusEdge({ id, sourceX, sourceY, targetX, targetY }) {
  const bus = targetY - 18;
  return <BaseEdge id={id} path={`M${sourceX},${sourceY} L${sourceX},${bus} L${targetX},${bus} L${targetX},${targetY}`} />;
}

const EDGE_TYPES = { bus: BusEdge };

// What a gate means, in words: its own name for the top event, a sub-system
// or a common-cause member; otherwise read off its inputs.
function gateText(gate, events, gates, name) {
  const n = gate.inputs.length;
  if (gate.role === "top") {
    // A fault tree built by hand names its own top event (and gates, below).
    if (gate.label) return { title: gate.label, sub: "Top event" };
    return { title: name ? `${name} fails` : "System fails", sub: "Top event" };
  }
  if (gate.role === "gate" && gate.label) return { title: gate.label, sub: null };
  if (gate.role === "subsystem") return { title: `${gate.label} fails`, sub: "Sub-system" };
  // A Series / Parallel (n identical) block, shown as its units. Their failures are independent:
  // for a shared cause, split the block into separate blocks and group them in the builder.
  if (gate.role === "n_identical") {
    return gate.arrangement === "series"
      ? { title: `${gate.label} fails`, sub: `Any of its ${n} identical units fails` }
      : { title: `${gate.label} fails`, sub: `All ${n} identical units fail (independently)` };
  }
  if (gate.role === "ccf_member") {
    return { title: `${gate.label} fails`, sub: `Independently or by common cause (β = ${formatPercent(gate.beta)})` };
  }
  const names = gate.inputs.map((i) => (i.kind === "event" ? events[i.id]?.label : null));
  if (n === 2 && names.every(Boolean) && (gate.kind === "or" || gate.kind === "and")) {
    return gate.kind === "or"
      ? { title: `${names[0]} or ${names[1]} fails`, sub: null }
      : { title: `${names[0]} and ${names[1]} fail`, sub: null };
  }
  if (gate.kind === "or") return { title: `Any of ${n} inputs fails`, sub: null };
  if (gate.kind === "and") return { title: `All ${n} inputs fail`, sub: null };
  if (gate.kind === "not") return { title: names[0] ? `${names[0]} has not failed` : "Its input has not failed", sub: null };
  if (gate.kind === "pand") return { title: `All ${n} inputs fail, in order`, sub: null };
  if (gate.kind === "seq") return { title: `${n} inputs fail in order`, sub: null };
  if (gate.kind === "spare") return { title: `Primary and ${n - 1} spare${n === 2 ? "" : "s"} fail`, sub: null };
  return { title: `${gate.k} of ${n} inputs fail`, sub: null };
}

// The drawn tree: gates expand in place (a repeated gate or event is drawn at
// each use), so node keys are paths from the top.
function buildTree(result, collapsed, showAll) {
  const gates = Object.fromEntries(result.gates.map((g) => [g.id, g]));
  const events = Object.fromEntries(result.events.map((e) => [e.id, e]));
  const prob = (i) => (i.kind === "gate" ? gates[i.id]?.probability : events[i.id]?.probability) ?? 0;
  const countBelow = (id, seen = new Set()) => {
    // Distinct gates + events below a gate (for the "+N below" badge).
    for (const i of gates[id].inputs) {
      const key = `${i.kind}:${i.id}`;
      if (seen.has(key)) continue;
      seen.add(key);
      if (i.kind === "gate") countBelow(i.id, seen);
    }
    return seen.size;
  };
  const build = (input, key) => {
    if (input.kind === "event") return { key, kind: "event", event: events[input.id], children: [] };
    const gate = gates[input.id];
    const node = { key, kind: "gate", gate, children: [], collapsed: collapsed.has(key) };
    if (node.collapsed) {
      node.hidden = countBelow(gate.id);
      return node;
    }
    let inputs = gate.inputs;
    let more = 0;
    if (inputs.length > WIDE && !showAll.has(key)) {
      inputs = [...inputs].sort((a, b) => prob(b) - prob(a)).slice(0, WIDE_SHOWN);
      more = gate.inputs.length - inputs.length;
    }
    node.children = inputs.map((i) => build(i, `${key}/${i.kind}:${i.id}`));
    if (more) node.children.push({ key: `${key}/+more`, kind: "more", count: more, gateKey: key, children: [] });
    return node;
  };
  return { root: build({ kind: "gate", id: result.top }, "TOP"), gates, events };
}

// A tidy layered layout: each subtree gets the width of its leaves, and a
// parent sits centred over its children.
function layout(root) {
  const width = (n) => {
    n.w = n.children.length
      ? Math.max(NODE_W, n.children.reduce((s, c) => s + width(c), 0) + GAP_X * (n.children.length - 1))
      : NODE_W;
    return n.w;
  };
  width(root);
  const placed = [];
  const place = (n, x0, depth) => {
    placed.push({ n, x: x0 + n.w / 2 - NODE_W / 2, y: depth * LEVEL_H });
    const total = n.children.reduce((s, c) => s + c.w, 0) + GAP_X * Math.max(n.children.length - 1, 0);
    let x = x0 + (n.w - total) / 2;
    for (const c of n.children) {
      place(c, x, depth + 1);
      x += c.w + GAP_X;
    }
  };
  place(root, 0, 0);
  return placed;
}

// Start with as much of the tree as fits a readable budget, breadth first;
// the gates beyond it start collapsed.
function initialCollapsed(result) {
  const gates = Object.fromEntries(result.gates.map((g) => [g.id, g]));
  const collapsed = new Set();
  let shown = 1;
  const queue = [{ id: result.top, key: "TOP" }];
  while (queue.length) {
    const { id, key } = queue.shift();
    const inputs = gates[id].inputs;
    const n = Math.min(inputs.length, inputs.length > WIDE ? WIDE_SHOWN + 1 : inputs.length);
    if (key !== "TOP" && shown + n > INITIAL_BUDGET) {
      collapsed.add(key);
      continue;
    }
    shown += n;
    for (const i of inputs) {
      if (i.kind === "gate") queue.push({ id: i.id, key: `${key}/gate:${i.id}` });
    }
  }
  return collapsed;
}

function allGateKeys(result) {
  const gates = Object.fromEntries(result.gates.map((g) => [g.id, g]));
  const keys = [];
  const walk = (id, key) => {
    keys.push(key);
    if (keys.length > 5000) return; // a pathological tree: stop listing
    for (const i of gates[id].inputs) if (i.kind === "gate") walk(i.id, `${key}/gate:${i.id}`);
  };
  walk(result.top, "TOP");
  return keys;
}

export function TreeCanvas({ result, name, active }) {
  const [collapsed, setCollapsed] = useState(() => initialCollapsed(result));
  const [showAll, setShowAll] = useState(() => new Set());
  const [ready, setReady] = useState(false);
  const [frameRequest, setFrameRequest] = useState(1);
  const [height, setHeight] = useState(null);
  const framed = useRef(0);
  const box = useRef(null);
  const { setViewport } = useReactFlow();

  const { nodes, edges } = useMemo(() => {
    const { root, gates, events } = buildTree(result, collapsed, showAll);
    const nodes = [];
    const edges = [];
    for (const { n, x, y } of layout(root)) {
      if (n.kind === "gate") {
        const { title, sub } = gateText(n.gate, events, gates, name);
        nodes.push({
          id: n.key, type: "gate", position: { x, y },
          data: {
            gate: n.gate, title, sub, collapsed: n.collapsed, hidden: n.hidden,
            tip: `${KIND_NAMES[n.gate.kind]} gate ${n.gate.id} — click to ${n.collapsed ? "expand" : "collapse"}`,
          },
        });
      } else if (n.kind === "event") {
        const imp = n.event.importance || {};
        nodes.push({
          id: n.key, type: "event", position: { x, y },
          data: {
            event: n.event,
            tip: `${fullLabel(n.event)}\nP = ${fmtP(n.event.probability)} · criticality ${fmtPct(imp.criticality)} · Birnbaum ${fmtX(imp.birnbaum)}`,
          },
        });
      } else {
        nodes.push({ id: n.key, type: "more", position: { x, y }, data: { count: n.count, gateKey: n.gateKey } });
      }
      for (const c of n.children) {
        edges.push({ id: `${n.key}->${c.key}`, source: n.key, target: c.key, type: "bus", className: "ft-edge" });
      }
    }
    return { nodes, edges };
  }, [result, collapsed, showAll, name]);

  // Frame the tree with the top event at the top: the whole width when it
  // fits at a readable zoom, else centred on the top event (pan to see the
  // rest). The canvas is then as tall as the tree at that zoom, so a shallow
  // tree leaves no empty area under it.
  useEffect(() => {
    const el = box.current;
    if (!ready || !active || framed.current === frameRequest || !el?.clientWidth) return;
    const W = el.clientWidth;
    let minX = Infinity;
    let maxX = -Infinity;
    let maxY = 0;
    for (const n of nodes) {
      minX = Math.min(minX, n.position.x);
      maxX = Math.max(maxX, n.position.x + NODE_W);
      maxY = Math.max(maxY, n.position.y + NODE_H);
    }
    const fit = W / (maxX - minX + 24);
    const zoom = Math.min(1, Math.max(MIN_FRAME_ZOOM, fit));
    const top = nodes.find((n) => n.id === "TOP");
    const cx = fit >= MIN_FRAME_ZOOM ? (minX + maxX) / 2 : top.position.x + NODE_W / 2;
    setHeight(Math.round(Math.min(CANVAS_MAX, Math.max(CANVAS_MIN, maxY * zoom + 2 * CANVAS_MARGIN))));
    setViewport({ x: W / 2 - cx * zoom, y: CANVAS_MARGIN, zoom });
    framed.current = frameRequest;
  }, [ready, active, frameRequest, nodes, setViewport]);

  const onNodeClick = (_, node) => {
    if (node.type === "gate" && node.id !== "TOP") {
      setCollapsed((prev) => {
        const next = new Set(prev);
        if (next.has(node.id)) next.delete(node.id);
        else next.add(node.id);
        return next;
      });
    } else if (node.type === "more") {
      setShowAll((prev) => new Set(prev).add(node.data.gateKey));
    }
  };

  return (
    <div className="ft-canvas-wrap">
      <div className="ft-canvas-tools cluster gap-1">
        <button
          className="ghost sm"
          onClick={() => {
            setCollapsed(new Set());
            setFrameRequest((r) => r + 1);
          }}
          title="Expand every gate"
        >
          Expand all
        </button>
        <button
          className="ghost sm"
          onClick={() => {
            setCollapsed(new Set(allGateKeys(result).filter((k) => k !== "TOP")));
            setFrameRequest((r) => r + 1);
          }}
          title="Show only the top event's inputs"
        >
          Collapse all
        </button>
        <span className="text-muted sm">Click a gate to fold it; drag to pan.</span>
      </div>
      <div className="ft-canvas" ref={box} style={height ? { height } : undefined}>
        <ReactFlow
          nodes={nodes}
          edges={edges}
          nodeTypes={NODE_TYPES}
          edgeTypes={EDGE_TYPES}
          onNodeClick={onNodeClick}
          nodesDraggable={false}
          nodesConnectable={false}
          elementsSelectable={false}
          zoomOnDoubleClick={false}
          onInit={() => setReady(true)}
          minZoom={0.1}
          maxZoom={1.5}
          proOptions={{ hideAttribution: true }}
        >
          {/* Top right: the one corner the tree never reaches (the top event is centred, its
              inputs spread the full width under it), so the buttons sit over no node. */}
          <Controls showInteractive={false} position="top-right" />
        </ReactFlow>
      </div>
    </div>
  );
}

export function CutSetTable({ result }) {
  const [all, setAll] = useState(false);
  const cuts = result.cut_sets;
  const events = useMemo(() => Object.fromEntries(result.events.map((e) => [e.id, e])), [result.events]);
  // A tree with dynamic gates has no cut sets (the order of failures matters): the summary says so.
  if (cuts.basis === "none") return null;
  if (cuts.basis === "prime_implicants") return <PrimeImplicantTable result={result} events={events} all={all} setAll={setAll} />;
  const rows = all ? cuts.listed : cuts.listed.slice(0, TABLE_ROWS);
  const count = cuts.count;
  // The count is on the tiles above: the heading says only what's listed.
  const heading =
    cuts.basis === "all"
      ? "most likely first"
      : cuts.basis === "most_likely"
      ? `The ${cuts.listed.length} most likely of ${count != null ? formatCount(count) : "many"} minimal cut sets`
      : `Minimal cut sets of up to ${cuts.max_order} events (${count != null ? formatCount(count) : "too many"} in all — too many to list)`;
  return (
    <div className="ft-section">
      <div className="rbd-section-head">Cut sets, {heading}</div>
      {cuts.listed.length === 0 ? (
        <p className="text-muted">No cut sets of up to {cuts.max_order} events.</p>
      ) : (
        <ScrollCue className="ft-table-scroll">
          <table className="table table-numbers">
            <thead>
              <tr>
                <th>#</th>
                <th className="lbl">Cut set (these fail together)</th>
                <th>Order <ColumnTip about="Order">Number of basic events in the cut set</ColumnTip></th>
                <th>Probability <ColumnTip about="Probability">Probability that every event in the cut set has occurred</ColumnTip></th>
                <th>Share of top event <ColumnTip about="Share of top event">The cut set's probability on its own as a share of the top event probability. Cut sets overlap, so these shares don't add up to 100%.</ColumnTip></th>
              </tr>
            </thead>
            <tbody>
              {rows.map((c, i) => (
                <tr key={i}>
                  <td className="ft-rank">{i + 1}</td>
                  <td className="lbl ft-cut">
                    {c.events.map((id, j) => (
                      <span key={id}>
                        {j > 0 && <span className="ft-and"> + </span>}
                        {events[id]?.node_type === "ccf" && <span className="ft-cc-badge" title="A common-cause group's shared cause">CC</span>}
                        {fullLabel(events[id] || { label: id })}
                      </span>
                    ))}
                  </td>
                  <td>{c.order}</td>
                  <td>{fmtP(c.probability)}</td>
                  <td>
                    <span className="cluster inline-flex flex-nowrap justify-end">
                      <span className="ft-share-bar">
                        <span style={{ width: `${Math.min(100, (c.share || 0) * 100)}%` }} />
                      </span>
                      {fmtPct(c.share)}
                    </span>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </ScrollCue>
      )}
      {cuts.listed.length > TABLE_ROWS && (
        <button className="link ft-show-all" onClick={() => setAll(!all)}>
          {all ? "Show fewer" : `Show all ${cuts.listed.length}`}
        </button>
      )}
      {/* One line; the reasoning is on the "?". */}
      <p className="text-muted sm ft-note">
        Cut sets overlap, so their shares can add to more than 100%.
        <span
          className="ref-link"
          tabIndex={0}
          role="img"
          aria-label="How the shares are found"
          title={
            "A cut set's probability is the product of its events', and its share is that probability alone over " +
            "the top event's. Cut sets overlap (they share events and can happen together), so the shares don't add " +
            "up to 100%." +
            (cuts.basis === "all"
              ? ` Their probabilities' sum (${fmtP(cuts.probability_sum)}) is the rare-event approximation: an upper bound that can exceed the exact top event probability.`
              : "")
          }
        >
          ?
        </span>
      </p>
    </div>
  );
}

// A tree with NOT gates: its prime implicants, the smallest combinations of events occurring and of
// events NOT occurring that make the top event occur (they take the place of minimal cut sets).
function PrimeImplicantTable({ result, events, all, setAll }) {
  const cuts = result.cut_sets;
  const rows = all ? cuts.listed : cuts.listed.slice(0, TABLE_ROWS);
  const more = cuts.count != null && cuts.count > cuts.listed.length;
  return (
    <div className="ft-section">
      <div className="rbd-section-head">
        Prime implicants, most likely first{more ? ` (the ${cuts.listed.length} most likely of ${formatCount(cuts.count)})` : ""}
      </div>
      <ScrollCue className="ft-table-scroll">
        <table className="table table-numbers">
          <thead>
            <tr>
              <th>#</th>
              <th className="lbl">Prime implicant (these occur; “not” ones don't)</th>
              <th>Order <ColumnTip about="Order">Number of basic events in it, occurring or not</ColumnTip></th>
              <th>Probability <ColumnTip about="Probability">Probability that every event listed has occurred and every “not” event hasn't</ColumnTip></th>
              <th>Share of top event <ColumnTip about="Share of top event">Its probability on its own as a share of the top event probability. Prime implicants overlap, so these shares don't add up to 100%.</ColumnTip></th>
            </tr>
          </thead>
          <tbody>
            {rows.map((c, i) => (
              <tr key={i}>
                <td className="ft-rank">{i + 1}</td>
                <td className="lbl ft-cut">
                  {[...c.events.map((id) => ({ id, not: false })), ...(c.not_occurred || []).map((id) => ({ id, not: true }))].map((x, j) => (
                    <span key={`${x.not ? "n" : "o"}:${x.id}`}>
                      {j > 0 && <span className="ft-and"> + </span>}
                      {x.not && <span className="ft-not">not </span>}
                      {fullLabel(events[x.id] || { label: x.id })}
                    </span>
                  ))}
                </td>
                <td>{c.order}</td>
                <td>{fmtP(c.probability)}</td>
                <td>{fmtPct(c.share)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </ScrollCue>
      {cuts.listed.length > TABLE_ROWS && (
        <button className="link ft-show-all" onClick={() => setAll(!all)}>
          {all ? "Show fewer" : `Show all ${cuts.listed.length}`}
        </button>
      )}
      <p className="text-muted sm ft-note">
        The tree has a NOT gate, so an event not occurring can be what causes the top event: these replace minimal cut sets.
      </p>
    </div>
  );
}

// Each common-cause group's shared cause (#229): what it fails, how likely it
// is, and the share of the top event its cut sets carry.
function CommonCause({ result }) {
  const groups = result.common_cause || [];
  if (!groups.length) return null;
  return (
    <div className="ft-section ft-ccf">
      <div className="rbd-section-head">Common cause</div>
      <ul className="ft-ccf-list">
        {groups.map((g) => (
          <li key={g.event}>
            <span className="ft-cc-badge">CC</span>
            <span>
              <b>{g.members.join(", ")}</b>
              {g.path?.length ? <span className="text-muted"> (in {g.path.join(" › ")})</span> : null} fail together by
              their shared cause with P = {fmtP(g.probability)} (β = {formatPercent(g.beta)}, {g.basis} basis). Cut sets holding it
              carry <b>{fmtPct(g.share)}</b> of the top event.
            </span>
          </li>
        ))}
      </ul>
      <p className="text-muted sm ft-note">
        Each member fails on its own or by its group's shared cause, drawn as one event (CC) under every member, so the
        shared cause alone is a cut set, as PRA codes list it.
      </p>
    </div>
  );
}

const IMP_COLS = [
  { key: "criticality", label: "Criticality", fmt: fmtPct,
    help: "Share of the top event this event accounts for: Birnbaum × P(event) ÷ P(top)." },
  { key: "birnbaum", label: "Birnbaum", fmt: fmtX,
    help: "How much the top event probability rises per unit rise in this event's probability." },
  { key: "fussell_vesely", label: "F-V", fmt: fmtPct,
    help: "Fussell–Vesely: the share of the top event carried by the cut sets containing this event." },
  { key: "risk_achievement_worth", label: "RAW", fmt: fmtX,
    help: "Risk achievement worth: how many times likelier the top event is once this event has occurred." },
  { key: "risk_reduction_worth", label: "RRW", fmt: fmtX,
    help: "Risk reduction worth: the factor by which the top event would be less likely if this event could not occur." },
];

// With NOT gates: Birnbaum (negative when an event occurring makes the top event less likely) and the
// top event given each event occurred and not. The other measures assume a coherent tree.
const NON_COHERENT_COLS = [
  { key: "birnbaum", label: "Birnbaum", fmt: fmtX,
    help: "P(top | event occurred) − P(top | event not occurred). Negative when the event occurring makes the top event less likely." },
  { key: "given_occurred", label: "P(top | occurred)", fmt: fmtP,
    help: "The top event probability with this event occurred." },
  { key: "given_not_occurred", label: "P(top | not occurred)", fmt: fmtP,
    help: "The top event probability with this event not occurred." },
];

export function ImportanceTable({ result }) {
  const [all, setAll] = useState(false);
  const nonCoherent = result.logic === "non_coherent";
  const cols = nonCoherent ? NON_COHERENT_COLS : IMP_COLS;
  const sorted = useMemo(
    () => [...result.events].sort(
      nonCoherent
        ? (a, b) => Math.abs(b.importance?.birnbaum ?? 0) - Math.abs(a.importance?.birnbaum ?? 0)
        : (a, b) => (b.importance?.criticality ?? -1) - (a.importance?.criticality ?? -1)
    ),
    [result.events, nonCoherent]
  );
  // Dynamic gates: no importance measures (the summary says so).
  if (result.logic === "dynamic") return null;
  const rows = all ? sorted : sorted.slice(0, TABLE_ROWS);
  const fvPartial = result.cut_sets.basis === "low_order";
  return (
    <div className="ft-section">
      <div className="rbd-section-head">Basic events: importance to the top event</div>
      <ScrollCue className="ft-table-scroll">
        <table className="table table-numbers">
          <thead>
            <tr>
              <th>Basic event</th>
              <th>P(event) <ColumnTip about="P(event)">Probability that the event has occurred</ColumnTip></th>
              {cols.map((c) => (
                <th key={c.key}>
                  {c.label}{c.key === "fussell_vesely" && fvPartial ? "*" : ""}
                <ColumnTip about={c.label}>{c.help + (c.key === "fussell_vesely" && fvPartial ? " (from the cut sets listed above; there are too many to use them all)" : "")}</ColumnTip></th>
              ))}
            </tr>
          </thead>
          <tbody>
            {rows.map((e) => (
              <tr key={e.id}>
                <td>
                  {fullLabel(e)}
                  {e.pinned && <span className="rbd-avail-pin">pinned {e.pinned}</span>}
                  {e.placeholder && <span className="rbd-avail-pin" title="Guessed data">placeholder</span>}
                </td>
                <td>{fmtP(e.probability)}</td>
                {cols.map((c) => (
                  <td key={c.key}>{c.fmt(e.importance?.[c.key])}</td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </ScrollCue>
      {sorted.length > TABLE_ROWS && (
        <button className="link ft-show-all" onClick={() => setAll(!all)}>
          {all ? "Show fewer" : `Show all ${sorted.length}`}
        </button>
      )}
    </div>
  );
}

// `calcTime`: the Calculator's "Evaluate at t" (null until it has one). With nothing typed here the
// tree is worked out at that time, the one the user is working at; with neither, at the design point
// (system reliability about 90%), and it says so.
export default function RbdFaultTree({ graph, validation, stale, active, name, onBuild, calcTime = null }) {
  const [result, setResult] = useState(null);
  const [phase, setPhase] = useState("idle"); // idle | loading | error
  const [error, setError] = useState(null);
  const [tInput, setTInput] = useState(""); // blank = the Calculator's time (else the design point)
  const [fetchedSig, setFetchedSig] = useState(null);
  const [fetchedT, setFetchedT] = useState(undefined);

  // Nothing to draw yet (#271): an empty state, and no request.
  const gap = useMemo(() => diagramGap(graph), [graph]);
  // The tree needs no separate validate step (the server explains what it
  // can't convert) — only a current check that failed holds it back.
  const blocked = !!validation && !stale && !validation.can_calculate;
  const canCalculate = !blocked && !gap;
  const unit = graph.unit || "";
  const u = unit ? ` ${unit}` : "";
  const sig = useMemo(
    () => graphSignature(graph) + JSON.stringify([graph.repairable, graph.ccf_groups]),
    [graph]
  );

  // The time a blank box stands for: the Calculator's, else none (the server's design point).
  const fallbackT = !graph.repairable && calcTime != null && calcTime > 0 ? calcTime : null;
  const load = async (t) => {
    setPhase("loading");
    setError(null);
    const at = t === "" || t == null ? fallbackT : Number(t);
    setFetchedT(t === "" || t == null ? fallbackT : undefined);
    try {
      const res = await rbdFaultTree(graph, at);
      setResult(res);
      setFetchedSig(sig);
      setPhase("idle");
    } catch (err) {
      setError(err.message);
      setResult(null);
      setFetchedSig(sig);
      setPhase("error");
    }
  };

  // Build the tree when the tab is shown and the diagram has changed since.
  // With nothing typed here, the Calculator's time moving (or arriving) moves the tree with it.
  useEffect(() => {
    const moved = tInput === "" && fetchedT !== undefined && fetchedT !== fallbackT;
    if (active && canCalculate && (fetchedSig !== sig || moved) && phase !== "loading") load(tInput);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [active, canCalculate, sig, phase, fallbackT]);

  const availability = result?.kind === "availability";
  const tDirty = result && !availability && tInput !== "" && Number(tInput) !== result.t;

  if (gap) {
    return (
      <div className="rbd-fault-tree">
        <RbdEmptyState gap={gap} goal="see the fault tree" onBuild={onBuild} />
      </div>
    );
  }

  return (
    <div className="rbd-fault-tree">
      {blocked && <ValidationPanel validation={validation} stale={false} />}

      {canCalculate && (
        <div className="ft-head">
          {!graph.repairable && (
            <form
              className="ft-controls"
              onSubmit={(e) => {
                e.preventDefault();
                load(tInput);
              }}
            >
              <Field label="Evaluate at t">
                <QuantityInput
                  unit={unit || null} min="0" chars={8}
                  placeholder={fallbackT != null ? timeText(fallbackT) : result?.t_default != null ? timeText(result.t_default) : "auto"}
                  value={tInput}
                  onChange={setTInput}
                />
              </Field>
              <button type="submit" disabled={phase === "loading"}>
                {phase === "loading" ? "Evaluating…" : "Evaluate"}
              </button>
              {tInput !== "" && (
                <button
                  type="button"
                  className="secondary"
                  onClick={() => {
                    setTInput("");
                    load("");
                  }}
                  title={fallbackT != null ? "Evaluate at the Calculator's time again" : "Evaluate at the design point again"}
                >
                  Reset
                </button>
              )}
            </form>
          )}
          {result && (
            <div className="stats ft-stats">
              <div className="stat">
                <div className="k">
                  {availability ? "Unavailability (top event)" : `Top event F(${timeText(result.t)}${u})`}
                </div>
                <div className="v">{fmtP(result.top_event_probability)}</div>
              </div>
              <div className="stat">
                <div className="k">{availability ? "Availability" : "Reliability R(t)"}</div>
                <div className="v">
                  {fmtP(result.top_event_probability == null ? null : 1 - result.top_event_probability)}
                </div>
              </div>
              <div className="stat">
                <div className="k">Minimal cut sets</div>
                <div className="v">{formatCount(result.cut_sets.count)}</div>
              </div>
            </div>
          )}
        </div>
      )}
      {tDirty && <p className="text-muted sm ft-note">Evaluate to apply the new time.</p>}

      {error && <Callout tone="danger">{error}</Callout>}
      {phase === "loading" && !result && <p className="text-muted">Building the fault tree…</p>}

      {result && canCalculate && (
        <>
          {/* One muted line; how the tree is built is on the "?". */}
          <p className="text-muted sm ft-note">
            {result.n_gates} gate{result.n_gates === 1 ? "" : "s"} and {result.n_events} basic event
            {result.n_events === 1 ? "" : "s"}
            {availability
              ? ", each a block's long-run unavailability"
              : fallbackT != null && result.t === fallbackT
              ? ", at the Calculator's time"
              : result.t === result.t_default
              ? ", at the design point (system reliability about 90%): set a time in the Calculator, or type one here"
              : ""}
            .
            <span
              className="ref-link"
              tabIndex={0}
              role="img"
              aria-label={FT_HOW}
              title={FT_HOW + (availability ? ` ${FT_HOW_REPAIRABLE}` : "")}
            >
              ?
            </span>
            {result.notes?.map((n) => ` ${n}`)}
          </p>

          <ReactFlowProvider>
            <TreeCanvas key={fetchedSig} result={result} name={name} active={active} />
          </ReactFlowProvider>

          <CommonCause result={result} />
          <CutSetTable result={result} />
          <ImportanceTable result={result} />
        </>
      )}
    </div>
  );
}
