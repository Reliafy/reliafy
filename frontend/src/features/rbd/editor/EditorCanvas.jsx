// The RBD canvas: the diagram (React Flow), the common-cause button over a selection, the
// right-click menu and the hint on how to connect. ``nodes`` and ``edges`` are the diagram as it's drawn
// (useFoldedUnits). Its children are the dialogs drawn over it.
import { useMemo } from "react";
import ReactFlow, { Background, Controls, MiniMap, Panel } from "reactflow";
import "reactflow/dist/style.css";
import RowMenu from "../../../components/RowMenu.jsx";
import { BUILDER_NODE_TYPES } from "../../../components/RbdUnitsNode.jsx";
import { RBD_EDGE_TYPES } from "../../../components/NetworkLink.jsx";
import { TipButton, TipText } from "../../../components/ui/Tip.jsx";
import Button from "../../../components/ui/Button.jsx";
import NetworkImport from "../../../components/NetworkImport.jsx";
import { undirectedEdges } from "../../../rbdMission.js";
import { CCF_TIP, EDGE_OPTIONS, PARALLEL_HINT, fitOptionsFor, unwiredText } from "./constants.js";

export default function EditorCanvas({
  wrapper, canvasSized, canvasH, embedded, network, nodes, edges, unwired, handleNodesChange, onEdgesChangeVotes,
  onSelectionChange, onConnect, onPaneContextMenu, onNodeContextMenu, onNodeDoubleClick, onEdgeContextMenu,
  closeMenu, movedRef, fitWhenMeasured, menu, canvasMenuFor, ccfOffered, openCcfForSelection, editTogether, selectedComponentIds,
  ccfTip, onSafety = null, idle = [], children,
}) {
  const picked = nodes.filter((n) => n.selected);
  const one = picked.length === 1 && !["input", "output"].includes(picked[0].type) ? picked[0] : null;
  const bare = nodes.every((n) => n.type === "input" || n.type === "output"); // nothing to connect yet
  // A network's connections are drawn without arrows (#160).
  const flowEdges = useMemo(() => (network ? undirectedEdges(edges) : edges), [network, edges]);
  // ``idle``: In and Out where the network doesn't use them (rbdMission.js idleEnds), left out of the drawing.
  const flowNodes = useMemo(() => (idle.length ? nodes.map((n) => (idle.includes(n.id) ? { ...n, hidden: true } : n)) : nodes), [nodes, idle]);
  return (
    <div
      className={"rbd-canvas" + (canvasSized ? " is-sized" : "")}
      data-wt="rbd-canvas"
      ref={wrapper}
      style={canvasSized ? { height: canvasH } : undefined}
    >
      <ReactFlow
        nodes={flowNodes}
        defaultMarkerColor="var(--border-control)"
        edges={flowEdges}
        nodeTypes={BUILDER_NODE_TYPES}
        edgeTypes={RBD_EDGE_TYPES}
        onNodesChange={handleNodesChange}
        onEdgesChange={onEdgesChangeVotes}
        onSelectionChange={onSelectionChange}
        onConnect={onConnect}
        onPaneContextMenu={onPaneContextMenu}
        onNodeContextMenu={onNodeContextMenu}
        onNodeDoubleClick={onNodeDoubleClick}
        onEdgeContextMenu={onEdgeContextMenu}
        onPaneClick={closeMenu}
        onMoveStart={(e) => {
          if (e) movedRef.current = true; // a drag, wheel or pinch (a fit has no event)
          closeMenu();
        }}
        deleteKeyCode={embedded ? null : ["Backspace", "Delete"]}
        // Shift-click adds to the selection (as the hints/guides say), alongside
        // the platform Cmd/Ctrl. Shift-drag still box-selects.
        multiSelectionKeyCode={["Meta", "Control", "Shift"]}
        defaultEdgeOptions={EDGE_OPTIONS}
        fitView
        fitViewOptions={{ ...fitOptionsFor(typeof window !== "undefined" ? window.innerWidth : 0, embedded), duration: 0 }}
        minZoom={0.2}
        proOptions={{ hideAttribution: true }}
      >
        <Panel position="top-center" className="rbd-float-panel">
        {selectedComponentIds.length > 1 && !network && (
          <div className="rbd-toolbar-float rbd-ccf-float">
            <div className="cluster">
              <button className="secondary sm" onClick={() => editTogether(selectedComponentIds)}>
                Edit {selectedComponentIds.length} together
              </button>
              {ccfOffered && (
                <>
                  <button className="secondary sm ccf" onClick={openCcfForSelection}
                          title="Couple these redundant components by a shared failure cause">
                    ⚭ Common-cause group ({selectedComponentIds.length})
                  </button>
                  <TipButton tip={CCF_TIP} about="Common-cause groups" state={ccfTip} />
                </>
              )}
            </div>
            {ccfTip.open && <div className="rbd-ccf-tip"><TipText tip={CCF_TIP} state={ccfTip} className="m-0" /></div>}
          </div>
        )}
        </Panel>
        <Background gap={22} />
        <Controls showInteractive={false} onFitView={() => fitWhenMeasured()} />
        {/* Only for a large diagram (#314): on a small one it covers blocks. */}
        {nodes.filter((n) => !n.hidden).length > 15 && <MiniMap pannable zoomable />}
      </ReactFlow>

      {menu && (
        <RowMenu items={canvasMenuFor()} at={{ x: menu.x, y: menu.y }} anchorId={null} onClose={closeMenu}
                 label={menu.kind === "pane" ? "Add to the diagram" : menu.kind === "edge" ? "Actions for the link" : "Actions for the block"}
                 onChoose={(id) => {
                   const find = (list) => {
                     for (const it of list) {
                       if (it.id === id && it.onSelect) return it;
                       const got = it.items && find(it.items);
                       if (got) return got;
                     }
                     return null;
                   };
                   find(canvasMenuFor())?.onSelect();
                 }} />
      )}

      {/* With one block selected, how to open it: a click only outlines it.
          Else how to connect, while anything isn't (#314): until the first line, and
          for as long as a block is left unwired. It names both ways with a mouse
          (drag from a dot; select two and press C) and the way on a touch screen
          (tap a dot, then another). What an action did flashes in the toolbar,
          off the canvas, so it never covers the blocks it talks about. With nothing to connect yet
          (only In and Out) it says how to add the first block and no more. */}
      {bare ? (
        <div className="rbd-hint text-muted sm" role="note">
          <span className="rbd-hint-mouse">Add blocks with + Add block, or right-click the canvas</span>
          <span className="rbd-hint-touch">Add a block with the + above</span>
          {network && !embedded && <>{" · "}<NetworkImport /></>}
          {/* Its switch is in the diagram settings, which nobody starting one knows to open. */}
          {onSafety && <>{" · "}<Button variant="link" size="sm" onClick={onSafety}>Make it a safety function (SIL)</Button></>}
        </div>
      ) : one ? (
        <div className="rbd-hint text-muted sm" role="note">
          <span className="rbd-hint-mouse">Double-click {one.data?.label || "the block"} to open it · right-click for more</span>
          <span className="rbd-hint-touch">
            <Button variant="link" size="sm" onClick={(e) => onNodeDoubleClick(e, one)}>Open {one.data?.label || "this block"}</Button>
          </span>
        </div>
      ) : (edges.length === 0 || unwired.length > 0) && (
        <div className="rbd-hint text-muted sm" role="note">
          <span className="rbd-hint-mouse">
            {edges.length === 0 ? "" : `${unwiredText(unwired.length)} · `}
            To connect: drag from a block's dot to another's, or select two blocks and press C · or right-click › Connect to
            {" · "}{PARALLEL_HINT}
          </span>
          <span className="rbd-hint-touch">
            {edges.length === 0 ? "" : `${unwiredText(unwired.length)} · `}
            To connect: tap a block's dot, then another block's dot · {PARALLEL_HINT}
          </span>
        </div>
      )}
      {children}
    </div>
  );
}
