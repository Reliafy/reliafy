import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import ReactFlow, { Background, Controls, Panel, ReactFlowProvider, getNodesBounds, useNodesInitialized, useReactFlow } from "reactflow";
import "reactflow/dist/style.css";
import { chipValue } from "../ccfModels.js";
import { RBD_NODE_TYPES, RbdCcfContext, RbdCountedContext, RbdRepairableContext, RbdSafetyContext, RbdUnitContext } from "./RbdNodes.jsx";
import { RBD_EDGE_TYPES } from "./NetworkLink.jsx";
import { normalizeRbdGraph } from "../rbdGraph.js";
import { closeColumns } from "../rbdNarrow.js";
import { countedUnits, isNetwork, undirectedEdges } from "../rbdMission.js";
import { normalizeUnit } from "../unitConvert.js";
import { fitPadding, fittedHeight, readableStart } from "../rbdFit.js";

// A diagram drawn read-only (pan and zoom, no dragging, connecting or picking) with the builder's
// own node components: a shared RBD page (PublicRbd.jsx) and a mission's "Show the RBD"
// (MissionPane.jsx) both draw it here, so a block looks the same everywhere it's shown.
//
//   graph   the saved graph (its layout kept when every node is placed)
//   full    in full screen (the diagram fits itself again when it changes)
//   fitted  as tall as its blocks need, up to the height its style gives it (`max-height`)
//   dim     block ids drawn faded: a mission phase's blocks it doesn't need
//   inset   a picture inside a page: no zoom buttons, the wheel scrolls the page (drag or pinch to move
//           it), and on a phone it opens at its start when the whole would be too small to read
//   label   the canvas's name for screen readers

// The whole diagram, filling the box: a third of its width was left blank, so on a phone and on
// paper the block text was under 4 px. A small diagram isn't blown up past its own size.
const FIT = { padding: 0.04, minZoom: 0.1, maxZoom: 1 };

const PHONE = "(max-width: 720px)";

const hasPosition = (n) => n.position && Number.isFinite(n.position.x) && Number.isFinite(n.position.y);

// The persisted graph already carries the owner's layout; keep it when every node is placed,
// otherwise fall back to the shared auto-layout. On a phone the empty columns between blocks are closed up
// (rbdNarrow.js), so the block text is a size to read.
export function canvasGraph(graph) {
  const norm = normalizeRbdGraph(graph);
  const raw = graph.nodes || [];
  if (raw.length && raw.every(hasPosition)) {
    const pos = new Map(raw.map((n) => [n.id, n.position]));
    norm.nodes = norm.nodes.map((n) => ({ ...n, position: pos.get(n.id) }));
  }
  // A network whose points are all its own never uses Input and Output: nothing to show a reader.
  if (isNetwork(graph)) {
    const wired = new Set(norm.edges.flatMap((e) => [e.source, e.target]));
    norm.nodes = norm.nodes.filter((n) => (n.type !== "input" && n.type !== "output") || wired.has(n.id));
  }
  if (window.matchMedia?.(PHONE).matches) norm.nodes = closeColumns(norm.nodes);
  return norm;
}

function Canvas({ graph, full, dim, inset, fitted }) {
  const { nodes, edges } = useMemo(() => canvasGraph(graph), [graph]);
  const shownNodes = useMemo(() => (dim?.size ? nodes.map((n) => (dim.has(n.id) || dim.has(n.data?.repeat_of)
    ? { ...n, className: `${n.className || ""} rbd-node-dim`.trim() } : n)) : nodes), [nodes, dim]);
  const { fitView, getNodes, setViewport } = useReactFlow();
  const measured = useNodesInitialized();
  const box = useRef(null);
  const [cut, setCut] = useState(false); // opened at its start, with the rest off to the side
  // A box of a set height (one that isn't `fitted` to its diagram) keeps the blocks clear of its frame.
  const clear = useCallback(() => fitPadding(getNodesBounds(getNodes()), box.current?.getBoundingClientRect()), [getNodes]);
  const seen = useRef(full);
  useEffect(() => {
    if (seen.current === full) return undefined;
    seen.current = full;
    let id = window.requestAnimationFrame(() => {
      id = window.requestAnimationFrame(() => {
        const start = full ? readableStart(getNodesBounds(getNodes()), box.current?.getBoundingClientRect()) : null;
        if (start) setViewport(start, { duration: 200 });
        else fitView({ ...FIT, ...(fitted ? {} : { padding: clear() }), duration: 200 });
      });
    });
    return () => window.cancelAnimationFrame(id);
  }, [full, fitted, clear, fitView, getNodes, setViewport]);
  useEffect(() => {
    const start = inset && measured ? readableStart(getNodesBounds(getNodes()), box.current?.getBoundingClientRect()) : null;
    if (start) setViewport(start);
    else if (measured && !fitted) fitView({ ...FIT, padding: clear() });
    setCut(!!start);
  }, [inset, fitted, measured, graph, clear, fitView, getNodes, setViewport]);
  // The box takes the diagram's own height once its blocks are measured, then the diagram fits itself again.
  useEffect(() => {
    const frame = fitted && measured ? box.current?.parentElement : null;
    const tall = frame && fittedHeight(getNodesBounds(getNodes()), frame.clientWidth);
    if (!tall) return undefined;
    frame.style.setProperty("--diagram-h", `${tall}px`);
    let id = window.requestAnimationFrame(() => { id = window.requestAnimationFrame(() => fitView(FIT)); });
    return () => window.cancelAnimationFrame(id);
  }, [fitted, measured, fitView, getNodes]);
  // A network's links work both ways: no arrows (#160).
  const shown = useMemo(() => (isNetwork(graph) ? undirectedEdges(edges) : edges), [graph, edges]);
  return (
    <ReactFlow ref={box} nodes={shownNodes} edges={shown} nodeTypes={RBD_NODE_TYPES} edgeTypes={RBD_EDGE_TYPES} nodesDraggable={false} nodesConnectable={false}
               elementsSelectable={false} zoomOnDoubleClick={false} zoomOnScroll={!inset} preventScrolling={!inset} fitView fitViewOptions={FIT} minZoom={0.1}
               defaultMarkerColor="var(--border-control)" proOptions={{ hideAttribution: true }}>
      <Background gap={22} />
      {!inset && <Controls showInteractive={false} />}
      {cut && <Panel position="bottom-left"><span className="text-muted sm">Drag the drawing to see the rest</span></Panel>}
    </ReactFlow>
  );
}

// The canvas alone, inside the caller's own contexts (the unit, repairable, common-cause groups).
export function RbdDiagramCanvas({ graph, full = false, dim = null, inset = false, fitted = false }) {
  return (
    <ReactFlowProvider>
      <Canvas graph={graph} full={full} dim={dim} inset={inset} fitted={fitted} />
    </ReactFlowProvider>
  );
}

// The canvas with the contexts the nodes read, from the graph itself.
export default function RbdDiagramView({ graph, full = false, dim = null, inset = false, label = "The RBD", className = "" }) {
  // Blocks whose measure (landings) its phases count need no usage rate: no "! set …" on them.
  const counted = useMemo(() => countedUnits(graph, normalizeUnit), [graph]);
  const ccfById = useMemo(() => {
    const out = {};
    for (const g of graph?.ccf_groups || []) for (const m of g.members || []) out[m] = chipValue(g);
    return out;
  }, [graph?.ccf_groups]);
  return (
    <RbdUnitContext.Provider value={graph?.unit || ""}>
      <RbdCountedContext.Provider value={counted}>
      <RbdRepairableContext.Provider value={!!graph?.repairable}>
      <RbdSafetyContext.Provider value={!!graph?.repairable && !!graph?.safety_function}>
        <RbdCcfContext.Provider value={ccfById}>
          <div className={"rbd-canvas rbd-diagram-view" + (className ? ` ${className}` : "")} role="img" aria-label={label}>
            <RbdDiagramCanvas graph={graph || { nodes: [], edges: [] }} full={full} dim={dim} inset={inset} />
          </div>
        </RbdCcfContext.Provider>
      </RbdSafetyContext.Provider>
      </RbdRepairableContext.Provider>
      </RbdCountedContext.Provider>
    </RbdUnitContext.Provider>
  );
}
