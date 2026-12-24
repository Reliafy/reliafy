// What's open over the RBD canvas (the right-click menu, a block's dialog and the block it is
// for), opening a block's own dialog, and each dialog's answer put on the diagram.
import { useCallback, useEffect, useRef, useState } from "react";
import { applyBlockExtras } from "../../../components/RbdBlockCosts.jsx";
import { BLOCK_TYPES } from "../../../components/RbdNodes.jsx";
import { originalId } from "../../../rbdRepeats.js";
import { inputCounts } from "../../../rbdVotes.js";
import { fillUnits } from "../../../rbdBuilderOps.js";

// ``liveRef``: the canvas as it is now (useDiagramState). The block makers are useBlockOps'.
export default function useBlockDialogs({
  liveRef, setTab, setNodes, getEdges, makeKNode, addKNode, makeBlock, dropBlock, setUnits = null, unitsOf, showBlock,
}) {
  const [menu, setMenu] = useState(null); // { kind, x, y, flow?, id? }
  const [modal, setModal] = useState(null); // 'lifemodel'|'knode'|'count'|...|null
  const [modalNodeId, setModalNodeId] = useState(null);
  const [togetherIds, setTogetherIds] = useState(null); // blocks edited together: the dialog's answer goes on each, names kept
  const [unitIds, setUnitIds] = useState(null); // units added together ("2 of 3"): the open block's model goes on each
  const [connectFrom, setConnectFrom] = useState(null); // Connect to › Another block…: the block the line starts at
  const [knodeCtx, setKnodeCtx] = useState(null); // { mode, flowPos?, nodeId?, n, k }
  const [countCtx, setCountCtx] = useState(null); // { nodeId, kind, label, n }
  const [standbyCtx, setStandbyCtx] = useState(null); // node data for the modal
  const [loadshareCtx, setLoadshareCtx] = useState(null); // load-sharing node data
  const [subsystemNodeId, setSubsystemNodeId] = useState(null);
  // A tab's empty state on a read-only (or unsaved) diagram: the save dialog opens over the Builder.
  const saveFromTab = useCallback((which) => {
    setTab("builder");
    setModal(which);
  }, [setTab]);
  // A block named in the check as needing a life model: open its model on the Builder.
  const openBlockModel = useCallback((id) => {
    const nodes = liveRef.current?.nodes || [];
    const node = nodes.find((x) => x.id === id);
    if (!node) return;
    setTab("builder");
    showBlock(id);
    if (node.type === "standby") {
      setStandbyCtx({ nodeId: id, ...node.data });
      setModal("standby");
      return;
    }
    setModalNodeId(originalId(nodes, id));
    setModal("lifemodel");
  }, [liveRef, setTab, showBlock]);

  // A block just added, not on ``liveRef`` yet: its own dialog, for its name and life. Shut, saved or
  // not, the keyboard is back on that block: the menu it was added from has gone.
  const [freshId, setFreshId] = useState(null);
  const openLife = useCallback((id) => {
    setFreshId(id);
    setModalNodeId(id);
    setModal("lifemodel");
  }, []);
  useEffect(() => {
    if (modal || !freshId) return;
    setFreshId(null);
    window.requestAnimationFrame(() => {
      const el = [...document.querySelectorAll(".react-flow__node")].find((n) => n.dataset.id === freshId);
      if (el && (!document.activeElement || document.activeElement === document.body)) el.focus({ preventScroll: true });
    });
  }, [modal, freshId]);

  // Apply the n/k from the modal: add a new node or update the edited one.
  const placeNewRef = useRef(null);
  const placeVoteRef = useRef(null);
  const submitKnode = useCallback(
    ({ n, k, label, units = null }) => {
      if (knodeCtx?.mode === "edit") {
        if (units != null) setUnits?.(knodeCtx.nodeId, units);
        setNodes((nds) =>
          nds.map((node) => {
            if (node.id !== knodeCtx.nodeId) return node;
            const { label: _old, ...rest } = node.data;
            return { ...node, data: { ...rest, n, ...(k != null ? { k } : {}), ...(label ? { label } : {}) } };
          })
        );
      } else if (knodeCtx?.wire) {
        placeNewRef.current?.(makeKNode(n, k, label), label || "a voting node");
      } else {
        addKNode(knodeCtx?.flowPos, n, k, label);
      }
      setModal(null);
      setKnodeCtx(null);
    },
    [knodeCtx, setNodes, addKNode, makeKNode, setUnits]
  );

  // Set the count n on a series/parallel block; or, for a new one, add it with that n:
  // where the right-click was, or wired in place as + Add block places any block.
  const submitCount = useCallback(
    ({ n, need = 1 }) => {
      if (countCtx?.mode === "add") {
        const block = makeBlock(countCtx.kind);
        block.data.n = n;
        if (need > 1) {
          block.data.label = "Unit";
          const units = placeVoteRef.current(block, need, countCtx.flow);
          setCountCtx(null);
          setUnitIds(units);
          openLife(units[0]);
          return;
        }
        if (countCtx.flow) dropBlock(block, countCtx.flow);
        else placeNewRef.current?.(block, `a ${countCtx.kind} block of ${n}`);
        setCountCtx(null);
        openLife(block.id); // then its name and its units' life
        return;
      }
      setNodes((nds) =>
        nds.map((node) =>
          node.id === countCtx?.nodeId
            ? { ...node, data: { ...node.data, n } }
            : node
        )
      );
      setModal(null);
      setCountCtx(null);
    },
    [countCtx, setNodes, makeBlock, dropBlock, openLife]
  );
  // Ask for n before a Series / Parallel (n identical) block goes in: 2 to start with.
  const askCount = useCallback((kind, flow = null) => {
    setCountCtx({ mode: "add", kind, flow, n: 2, label: BLOCK_TYPES[kind]?.label });
    setModal("count");
  }, []);

  // Apply the standby configuration to the targeted standby node.
  const submitStandby = useCallback(
    (config) => {
      setNodes((nds) =>
        nds.map((node) =>
          node.id === standbyCtx?.nodeId
            ? {
                ...node,
                // A repairable group's costs, priority and own repairer (#156):
                // a null removes the key, as for a component's extras.
                data: applyBlockExtras({ ...node.data, ...config }, {
                  costs: config.costs, crew_priority: config.crew_priority,
                  repair_one_at_a_time: config.repair_one_at_a_time, capacity: config.capacity,
                }),
              }
            : node
        )
      );
      setModal(null);
      setStandbyCtx(null);
    },
    [standbyCtx, setNodes]
  );

  // Apply the load-sharing configuration to the targeted node.
  const submitLoadshare = useCallback(
    (config) => {
      setNodes((nds) =>
        nds.map((node) =>
          node.id === loadshareCtx?.nodeId
            ? { ...node, data: { ...node.data, ...config } }
            : node
        )
      );
      setModal(null);
      setLoadshareCtx(null);
    },
    [loadshareCtx, setNodes]
  );

  // Assign a saved RBD to the targeted sub-system node.
  const pickSubsystem = useCallback(
    (rbd) => {
      setNodes((nds) =>
        nds.map((node) =>
          node.id === subsystemNodeId
            ? { ...node, data: { ...node.data, rbd } }
            : node
        )
      );
      setModal(null);
      setSubsystemNodeId(null);
    },
    [subsystemNodeId, setNodes]
  );

  // Assign a non-repairable model (saved or from parameters) to the node the modal targets.
  const setNodeModel = useCallback(
    ({ model, repair, extras, label, n }) => {
      const fill = (data) => applyBlockExtras({
        ...data, model, ...(repair !== undefined ? { repair } : {}), ...(label ? { label } : {}), ...(n != null ? { n } : {}),
      }, extras);
      setNodes((nds) => (togetherIds ? nds.map((node) => (togetherIds.includes(node.id) ? { ...node, data: fill(node.data) } : node))
        : unitIds ? fillUnits(nds, unitIds, label || "Unit", fill)
        : nds.map((node) => (node.id === modalNodeId ? { ...node, data: fill(node.data) } : node))));
      setModal(null);
      setModalNodeId(null);
      setUnitIds(null);
      setTogetherIds(null);
    },
    [setNodes, modalNodeId, unitIds, togetherIds]
  );

  // Edit several blocks in one go: the dialog opens on the first one's figures.
  const editTogether = useCallback((ids) => {
    setTogetherIds(ids);
    setModalNodeId(ids[0]);
    setModal("lifemodel");
  }, []);

  const closeMenu = useCallback(() => setMenu(null), []);

  // Double-clicking a node opens its primary edit window (the same action the
  // right-click menu offers): the life-model editor for component/series/
  // parallel blocks, and the dedicated editor for knode/standby/sub-system.
  const onNodeDoubleClick = useCallback(
    (event, node) => {
      event.preventDefault();
      closeMenu();
      switch (node.type) {
        case "component":
        case "series":
        case "parallel":
          // A repeated block edits the component it repeats.
          setModalNodeId(originalId(liveRef.current.nodes, node.id));
          setModal("lifemodel");
          break;
        case "units": // identical units drawn as one
          editTogether(unitsOf(node.id));
          break;
        case "knode":
          setKnodeCtx({
            mode: "edit",
            nodeId: node.id,
            n: node.data?.n ?? 1,
            inputs: inputCounts(getEdges())[node.id] || 0,
            label: node.data?.label || "",
          });
          setModal("knode");
          break;
        case "standby":
          setStandbyCtx({ nodeId: node.id, ...node.data });
          setModal("standby");
          break;
        case "loadshare":
          setLoadshareCtx({ nodeId: node.id, ...node.data });
          setModal("loadshare");
          break;
        case "subsystem":
          setSubsystemNodeId(node.id);
          setModal("subsystem");
          break;
        default:
          break; // input/output have nothing to edit
      }
    },
    [closeMenu, liveRef, getEdges, editTogether, unitsOf]
  );

  return {
    menu, setMenu, closeMenu, modal, setModal, modalNodeId, setModalNodeId, connectFrom, setConnectFrom,
    knodeCtx, setKnodeCtx, countCtx, setCountCtx, standbyCtx, setStandbyCtx, loadshareCtx, setLoadshareCtx,
    subsystemNodeId, setSubsystemNodeId, saveFromTab, openBlockModel, openLife, freshId, unitIds, setUnitIds, togetherIds, setTogetherIds, editTogether, placeNewRef, placeVoteRef, submitKnode, submitCount,
    askCount, submitStandby, submitLoadshare, pickSubsystem, setNodeModel, onNodeDoubleClick,
  };
}
