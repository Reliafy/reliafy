// The RBD canvas's right-click menus (a block's, a line's, the canvas's own), to the menu standard
// (menuStandard.js), and renaming a block in place.
import { useCallback, useMemo, useState } from "react";
import { buildMenu } from "../../../menuStandard.js";
import { blockName, connectMenuItems, connectTargets, copyBesideLabel, splitIdentical, togetherWith, voteFedBy } from "../../../rbdBuilderOps.js";
import { isRepeat, originalId } from "../../../rbdRepeats.js";
import { treePositionPath } from "../../../rbdTreePlan.js";
import { inputCounts } from "../../../rbdVotes.js";
import { boxMenu } from "../../../rbdFold.js";
import { EDGE_OPTIONS, REPAIRABLE_GREYED } from "./constants.js";

export default function useCanvasMenu({
  menu, setMenu, closeMenu, nodes, edges, setNodes, setEdges, getEdges, screenToFlowPosition, liveRef, newId,
  fitWhenMeasured, setConnectHint, network, repairable, treePlan, pane, navigate, addComponent, addKNode, addBlock,
  askCount, autoLayout, deleteNode, deleteEdge, connectTo, setConnectFrom, setNodeState, repeatNode, cloneNode, addInPlaceRef,
  setModal, setModalNodeId, setKnodeCtx, setCountCtx, setStandbyCtx, setLoadshareCtx, setSubsystemNodeId,
  editTogether, units, setCount, deleteBlocks, addBlocked = null,
}) {
  // The canvas's menus, to the standard (menuStandard.js), drawn by the shared RowMenu: a block's
  // Open in the tree and Rename… on top, its edits in the middle, Delete… last after a line; the
  // canvas's adds; a link's Delete….
  // "Split into n blocks" on a Series / Parallel (n identical) block: its units as blocks
  // of their own, left selected, so a common-cause group (or a different model for one) can start
  // from them. The number doesn't change.
  const splitNode = (id) => {
    const node = nodes.find((x) => x.id === id);
    const count = Math.floor(Number(node?.data?.n ?? 2));
    const ids = [...Array.from({ length: count }, () => newId("component")), newId("knode")];
    const out = splitIdentical({ nodes, edges }, id, ids, EDGE_OPTIONS);
    if (!out) return;
    setNodes(out.nodes);
    setEdges(out.edges);
    fitWhenMeasured(out.nodes.filter((x) => out.units.includes(x.id)));
    setConnectHint(`Split ${blockName(node)} into ${count} blocks, selected. Optional: Common-cause group couples them by a shared cause; nothing changes unless you make one.`);
  };
  const splitItem = (id, node) => {
    const count = Math.floor(Number(node?.data?.n ?? 2));
    const repeated = nodes.some((x) => x.data?.repeat_of === id);
    const reason = !(count >= 2) ? "It has one unit: nothing to split."
      : repeated ? "It's drawn again elsewhere (a repeated block): remove the repeat first." : null;
    return { id: "node-split", label: `Split into ${count >= 2 ? count : "n"} blocks`, onSelect: () => splitNode(id),
             ...(reason ? { disabled: true, reason } : {}) };
  };

  // In a team this person can only view, a saved diagram takes no new block: greyed as + Add block is.
  const adding = (item) => (addBlocked ? { ...item, title: undefined, disabled: true, reason: addBlocked } : item);
  const canvasMenuFor = () => {
    if (!menu) return [];
    if (menu.kind === "pane") {
      const flow = menu.flow;
      return buildMenu({
        adds: [
          { id: "add-component", label: "Add component", onSelect: () => addComponent(flow) },
          // In a network a junction is a point where lines meet (it never fails); a vote has no meaning there.
          { id: "add-junction", label: "Add junction", onSelect: () => addKNode(flow, 1, 2) },
          ...(network ? [] : [
            { id: "add-vote", label: "Add voting node (MooN)", onSelect: () => { setKnodeCtx({ mode: "add", flowPos: flow, n: 1 }); setModal("knode"); } },
          ]),
          // A standby group works in both: repairable, its units are each repaired (#156). So do
          // n-identical and sub-system blocks: their units are each repaired on their own.
          { id: "add-standby", label: "Add standby node", onSelect: () => addBlock("standby", flow) },
          repairable
            ? { id: "add-loadshare", label: "Add load-sharing node", disabled: true, reason: REPAIRABLE_GREYED }
            : { id: "add-loadshare", label: "Add load-sharing node", onSelect: () => addBlock("loadshare", flow) },
          { id: "add-series", label: "Add series node…", onSelect: () => askCount("series", flow) },
          { id: "add-parallel", label: "Add parallel node…", onSelect: () => askCount("parallel", flow) },
          { id: "add-subsystem", label: "Add sub-system", onSelect: () => addBlock("subsystem", flow) },
        ].map(adding),
        actions: [{ id: "auto-arrange", label: "Auto-arrange", onSelect: () => autoLayout() }, ...units.items],
      });
    }
    if (menu.kind === "edge") {
      return buildMenu({ destroy: { id: "edge-delete", kind: "delete", onSelect: () => deleteEdge(units.linesOf(menu.id)) } });
    }
    // Connect to ›: a line from this block to the one picked (the way to wire
    // without dragging between dots, and on a phone).
    const connectItem = (from) => {
      const targets = units.drawnList(connectTargets(nodes, edges, from));
      if (menu.nodeType === "output") return null;
      return targets.length
        ? { id: "node-connect", label: "Connect to", items: connectMenuItems(targets).map((tg) => (tg.more
          ? { id: "connect-more", label: tg.label, onSelect: () => setConnectFrom(from) }
          : { id: `connect-${tg.id}`, label: tg.label, onSelect: () => connectTo(from, tg.id) })) }
        : { id: "node-connect", label: "Connect to", disabled: true, reason: "It already feeds every block." };
    };
    const box = units.drawn.boxes.get(menu.id);
    if (box) return buildMenu(boxMenu(box, liveRef.current, { editTogether, setCount, showAll: units.showAll, remove: deleteBlocks }));
    if (menu.nodeType === "units") return []; // its units have been shown one by one since
    if (menu.protectedNode) {
      return buildMenu({
        // A network's two ends are places: they can be named.
        general: { rename: network ? { id: "node-rename", onSelect: () => rename.start(menu.id) } : null },
        actions: [connectItem(menu.id)],
        destroy: { id: "node-delete", kind: "delete", disabled: true, reason: "Input and output can't be removed." },
      });
    }
    const id = menu.id;
    const node = nodes.find((nd) => nd.id === id);
    const t = menu.nodeType;
    const group = togetherWith(nodes, id); // the selected blocks, or those just like this one
    const planned = treePlan?.blocks?.[originalId(nodes, id)];
    const path = planned ? treePositionPath(planned.position.id, repairable ? "maintenance" : "models") : null;
    const openTree = () => {
      const ev = { defaultPrevented: false, preventDefault() { this.defaultPrevented = true; } };
      pane?.onOpenFull?.(ev, path);
      if (!ev.defaultPrevented) navigate(path);
    };
    return buildMenu({
      general: {
        open: path ? { id: "node-open", label: "Open in the tree", onSelect: openTree } : null,
        rename: { id: "node-rename", onSelect: () => rename.start(id) },
      },
      actions: [
        connectItem(id),
        ...(t === "component" || t === "series" || t === "parallel" ? [{ id: "node-model",
          // A repairable diagram's block has a failure model and a repair time (#1205 review).
          label: `${repairable ? "Edit failure and repair" : "Edit non-repairable model"}${menu.repeat ? " (original)" : ""}`,
          onSelect: () => { setModalNodeId(originalId(nodes, id)); setModal("lifemodel"); } }] : []),
        ...(group.ids.length ? [{ id: "node-together", onSelect: () => editTogether(group.ids),
          label: group.selected ? `Edit the ${group.ids.length} selected together` : `Edit all ${group.ids.length} like it together` }] : []),
        units.asOneItem(id),
        ...(t === "series" || t === "parallel" ? [{ id: "node-count", label: "Set count (n)…",
          onSelect: () => { setCountCtx({ nodeId: id, kind: node?.type, label: node?.data.label, n: node?.data.n ?? 2 }); setModal("count"); } },
          splitItem(id, node)] : []),
        ...(t === "knode" && !network ? [{ id: "node-vote", label: "Edit vote (MooN)",
          onSelect: () => { setKnodeCtx({ mode: "edit", nodeId: id, n: node?.data.n ?? 1, inputs: inputCounts(getEdges())[id] || 0, label: node?.data.label || "" }); setModal("knode"); } }] : []),
        ...(t === "standby" ? [{ id: "node-standby", label: "Edit standby", onSelect: () => { setStandbyCtx({ nodeId: id, ...node?.data }); setModal("standby"); } }] : []),
        ...(t === "loadshare" ? [{ id: "node-loadshare", label: "Edit load-sharing", onSelect: () => { setLoadshareCtx({ nodeId: id, ...node?.data }); setModal("loadshare"); } }] : []),
        ...(t === "subsystem" ? [{ id: "node-subsystem", label: "Select RBD…", onSelect: () => { setSubsystemNodeId(id); setModal("subsystem"); } }] : []),
        { id: "node-status", label: "Status", items: [
          { id: "node-working", label: "Working (never fails)", checked: menu.state === "working", onSelect: () => setNodeState(id, "working") },
          { id: "node-failed", label: "Failed", checked: menu.state === "failed", onSelect: () => setNodeState(id, "failed") },
          { id: "node-clear", label: "Not set", checked: !menu.state, onSelect: () => setNodeState(id, null) },
        ] },
        // Worded as "+ Add block" does: a second unit like it, or the same one drawn again. "Repeat
        // block" alone was taken for the first, and dropped an unwired block.
        ...(t !== "knode" && !menu.repeat ? [adding({ id: "node-alongside", label: copyBesideLabel(network ? null : voteFedBy(nodes, edges, id)),
          title: "Another unit like it, with its own failures: a second lamp, say, where one lights the room",
          onSelect: () => addInPlaceRef.current?.("alongside", id) })] : []),
        ...(t === "component" && !repairable && !network ? [adding({ id: "node-repeat", label: "Repeat it elsewhere (the same unit)", onSelect: () => repeatNode(id),
          title: "Draw the same component again elsewhere (e.g. one power supply feeding two trains): it works or fails in every place at once" })] : []),
        adding({ id: "node-copy", label: "Copy (not wired in)", onSelect: () => cloneNode(id) }),
      ],
      destroy: { id: "node-delete", kind: "delete", onSelect: () => deleteNode(id) },
    });
  };

  const onPaneContextMenu = useCallback(
    (event) => {
      event.preventDefault();
      setMenu({
        kind: "pane",
        x: event.clientX,
        y: event.clientY,
        flow: screenToFlowPosition({ x: event.clientX, y: event.clientY }),
      });
    },
    [screenToFlowPosition, setMenu]
  );

  const onNodeContextMenu = useCallback((event, node) => {
    event.preventDefault();
    // A repeated block shows (and sets) its original's pinned state.
    const shown = liveRef.current.nodes.find((n) => n.id === originalId(liveRef.current.nodes, node.id));
    setMenu({
      kind: "node",
      x: event.clientX,
      y: event.clientY,
      id: node.id,
      nodeType: node.type,
      repeat: isRepeat(node),
      state: shown?.data?.state || null,
      protectedNode: node.deletable === false,
    });
  }, [liveRef, setMenu]);

  const onEdgeContextMenu = useCallback((event, edge) => {
    event.preventDefault();
    setMenu({ kind: "edge", x: event.clientX, y: event.clientY, id: edge.id });
  }, [setMenu]);

  // Inline rename (#289): the block's right-click Rename, or select it and
  // press F2. A repeated block renames the block it repeats.
  const [renaming, setRenaming] = useState(null);
  const rename = useMemo(() => ({
    renaming,
    start: (id) => { closeMenu(); setRenaming(id); },
    cancel: () => setRenaming(null),
    commit: (id, label) => {
      const name = String(label || "").trim();
      if (name) {
        setNodes((nds) => {
          const target = originalId(nds, id);
          return nds.map((n) => (n.id === target ? { ...n, data: { ...n.data, label: name } } : n));
        });
      }
      setRenaming(null);
    },
  }), [renaming, closeMenu, setNodes]);

  return { canvasMenuFor, onPaneContextMenu, onNodeContextMenu, onEdgeContextMenu, renaming, rename };
}
