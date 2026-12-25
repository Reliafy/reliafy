// Edits to the RBD's blocks and lines: add, copy, repeat and delete a block, pin its state, tidy
// the layout, and keep vote nodes and repeated blocks right as lines and blocks go.
import { useCallback, useMemo } from "react";
import { BLOCK_TYPES } from "../../../components/RbdNodes.jsx";
import { STEP_Y, allInstant, bridgeEdges, clearSpot, setInstantRepair } from "../../../rbdBuilderOps.js";
import { makeRepeat, markSeparate, originalId, promoteRepeats, turnIntoRepeat } from "../../../rbdRepeats.js";
import { clampNote, clampVotes, inputCounts } from "../../../rbdVotes.js";
import { markAllNeeded } from "../../../rbdWarnings.js";
import { arrangeNetwork } from "../../../api.js";
import { autoLayoutNodes, isAutoLaid } from "./autoLayout.js";
import { HORIZONTAL } from "./constants.js";

// ``idRef`` and ``newId``: the id counter new blocks take theirs from (useDiagramState). ``getNodes`` and
// ``getEdges``: the diagram's own, now; ``inView``: blocks as they're drawn, where a new one needs a clear spot.
export default function useBlockOps({
  nodes, edges, setNodes, setEdges, onNodesChange, onEdgesChange, getNodes, getEdges, repairable, idRef, newId,
  fitWhenMeasured, setConnectHint, network = false, setMode, inView = (list) => list,
}) {
  // Wires removed below what a vote node needs: it's clamped to the inputs left, and the
  // flash says so (never silently). Wiring in never changes it.
  const onEdgesChangeVotes = useCallback((changes) => {
    const removed = new Set(changes.filter((c) => c.type === "remove").map((c) => c.id));
    if (removed.size) {
      const all = getEdges();
      const { nodes: next, clamped } = clampVotes(getNodes(), inputCounts(all),
        inputCounts(all.filter((e) => !removed.has(e.id))));
      if (clamped.length) {
        const ids = new Set(clamped.map((c) => c.id));
        setNodes((nds) => nds.map((nd) => (ids.has(nd.id) ? next.find((x) => x.id === nd.id) : nd)));
        setConnectHint(clampNote(clamped));
      }
    }
    onEdgesChange(changes);
  }, [getEdges, getNodes, setNodes, onEdgesChange, setConnectHint]);
  // "Make it a Repeat block": a like block on a parallel path becomes the same unit as the first.
  const makeRepeatOf = useCallback((origId, copyId) => {
    setNodes((nds) => turnIntoRepeat(nds, origId, copyId));
    const name = (id) => nodes.find((x) => x.id === id)?.data?.label || "the block";
    setConnectHint(`${name(copyId)} is now ↺ ${name(origId)}: one unit, drawn in both places.`);
  }, [setNodes, nodes, setConnectHint]);
  // "They're separate units": the like pair is two real units; the check stops asking.
  const keepSeparate = useCallback((origId, copyId) => {
    setNodes((nds) => markSeparate(nds, origId, copyId));
    const name = (id) => nodes.find((x) => x.id === id)?.data?.label || "the block";
    setConnectHint(`${name(copyId)} and ${name(origId)} stay two units.`);
  }, [setNodes, nodes, setConnectHint]);
  // "Both needed": like blocks in series really are all needed; the check stops asking (SUP-AVL-02).
  const keepAllNeeded = useCallback((ids) => {
    setNodes((nds) => markAllNeeded(nds, ids));
    const names = ids.map((id) => nodes.find((x) => x.id === id)?.data?.label || "the block");
    setConnectHint(`${names.join(" and ")} stay in series, each needed.`);
  }, [setNodes, nodes, setConnectHint]);
  // "Make it 1 of 2" on a vote node that needs all of its inputs.
  const fixVote = useCallback((id, n) => {
    setNodes((nds) => nds.map((nd) => (nd.id === id ? { ...nd, data: { ...nd.data, n } } : nd)));
  }, [setNodes]);

  // A network is placed by what joins what (the server's rbd_network_layout), a block diagram in columns.
  const arrangeAsNetwork = useCallback(async () => {
    try {
      const { positions } = await arrangeNetwork(getNodes(), getEdges());
      setNodes((nds) => nds.map((n) => (positions[n.id] ? { ...n, position: positions[n.id] } : n)));
      fitWhenMeasured();
    } catch (e) {
      setConnectHint(`The network wasn't rearranged: ${e.message}`);
    }
  }, [getNodes, getEdges, setNodes, fitWhenMeasured, setConnectHint]);
  const autoLayout = useCallback(() => {
    if (network) {
      arrangeAsNetwork();
      return;
    }
    setNodes((nds) => autoLayoutNodes(nds, edges));
    // Recenter/zoom once the new positions have been applied.
    fitWhenMeasured();
  }, [setNodes, edges, fitWhenMeasured, network, arrangeAsNetwork]);
  // Made a network: one still in the columns it was placed in (an import, a new diagram) is placed as one.
  // Blocks somebody moved stay where they are.
  const changeKind = useCallback((kind) => {
    setMode(kind);
    if (kind === "network" && getNodes().length > 3 && isAutoLaid(getNodes(), getEdges())) arrangeAsNetwork();
  }, [setMode, getNodes, getEdges, arrangeAsNetwork]);

  // Manually mark a node working/failed, or clear it (state = null).
  const setNodeState = useCallback(
    (id, state) => {
      setNodes((nds) => {
        const target = originalId(nds, id); // a repeated block pins its original
        return nds.map((node) =>
          node.id === target ? { ...node, data: { ...node.data, state } } : node
        );
      });
    },
    [setNodes]
  );

  // A new block in a diagram whose every block is repaired instantly is too
  // (#299: set once for the whole diagram).
  const addComponent = useCallback(
    (flowPos) => {
      const n = idRef.current++;
      const id = `c${n}`;
      setNodes((nds) =>
        nds.concat({
          id,
          type: "component",
          data: {
            label: `Component ${n}`, model: null,
            ...(repairable && allInstant(nds) ? { instant_repair: true } : {}),
          },
          position: clearSpot(inView(nds), flowPos || { x: 240, y: 40 + ((n * 70) % 200) }),
          ...HORIZONTAL,
        })
      );
    },
    [setNodes, repairable, idRef, inView]
  );

  // A new voting node or junction (n = 1), not yet placed.
  const makeKNode = useCallback(
    (n, k, label = null) => ({
      id: `k${idRef.current++}`,
      type: "knode",
      data: { n, ...(k != null ? { k } : {}), ...(label ? { label } : {}) },
      position: { x: 0, y: 0 },
    }),
    [idRef]
  );

  // A new structural block (standby / load-sharing / series / parallel / sub-system), not yet placed.
  const makeBlock = useCallback(
    (kind) => {
      const id = newId(kind);
      const data = { kind, label: BLOCK_TYPES[kind].label };
      if (BLOCK_TYPES[kind].count) {
        data.n = 2;
        data.model = null;
      } else if (kind === "standby") {
        Object.assign(data, {
          model: null,
          spares: 1,
          // Cold: a duty unit with a spare that starts when it's switched in,
          // the usual standby (a hot one is plain active redundancy). The
          // chance it starts shows on the block and in its dialog.
          cold: true,
          dormancy: 0,
          startProb: 1,
          standbyModel: null,
        });
      } else if (kind === "loadshare") {
        Object.assign(data, { model: null, load: "", units: 2, k: 1 });
      } else if (kind === "subsystem") {
        data.rbd = null;
      }
      return { id, type: kind, data, position: { x: 0, y: 0 }, ...HORIZONTAL };
    },
    [newId]
  );

  // A block dropped where asked (the canvas's right-click menu: at the
  // pointer), unwired, clear of the blocks already there (a vote or a standby
  // group dropped on a neighbour hid it).
  const dropBlock = useCallback(
    (block, flowPos) => {
      setNodes((nds) =>
        nds.concat({ ...block, position: clearSpot(inView(nds), flowPos || { x: 240, y: 40 + ((idRef.current * 70) % 200) }) })
      );
    },
    [setNodes, idRef, inView]
  );
  const addKNode = useCallback(
    (flowPos, n, k, label = null) => dropBlock(makeKNode(n, k, label), flowPos),
    [dropBlock, makeKNode]
  );
  const addBlock = useCallback((kind, flowPos) => dropBlock(makeBlock(kind), flowPos), [dropBlock, makeBlock]);

  // Duplicate a node (offset, deselected, deep-copied data).
  const cloneNode = useCallback(
    (id) => {
      setNodes((nds) => {
        const node = nds.find((n) => n.id === id);
        if (!node) return nds;
        // Below the original, clear of every block (a copy dropped on top of it looked like nothing happened).
        return nds.concat({
          ...node,
          id: newId(node.type),
          position: clearSpot(inView(nds), { x: node.position.x, y: node.position.y + STEP_Y }),
          selected: false,
          data: JSON.parse(JSON.stringify(node.data)),
        });
      });
    },
    [setNodes, newId, inView]
  );

  // Repeated block (#102): a linked copy of a component, drawn again elsewhere
  // (e.g. one power supply feeding two trains) and analysed as the same one.
  const repeatNode = useCallback(
    (id) => {
      const copyId = newId("component");
      setNodes((nds) => {
        const copy = makeRepeat(nds, id, copyId);
        return copy ? nds.concat(copy) : nds;
      });
    },
    [setNodes, newId]
  );

  // Removing a component hands its model to its first copy (see
  // promoteRepeats) — whether it's deleted from the menu or with the keyboard.
  const handleNodesChange = useCallback(
    (changes) => {
      const removed = changes.filter((c) => c.type === "remove").map((c) => c.id);
      if (removed.length) {
        setNodes((nds) => promoteRepeats(nds, removed));
        // A series block deleted with the keyboard leaves its line joined up.
        const bridges = bridgeEdges(getEdges(), removed);
        if (bridges.length) setEdges((eds) => [...eds, ...bridges]);
      }
      onNodesChange(changes);
    },
    [setNodes, setEdges, getEdges, onNodesChange]
  );

  const deleteNode = useCallback(
    (id) => {
      setNodes((nds) => promoteRepeats(nds, [id]).filter((n) => n.id !== id));
      // A block in a series line: the line joins up again across the gap.
      setEdges((eds) => [...eds.filter((e) => e.source !== id && e.target !== id), ...bridgeEdges(eds, [id])]);
    },
    [setNodes, setEdges]
  );

  // Several at once, as the Delete key takes out a selection.
  const deleteBlocks = useCallback((ids) => {
    const gone = new Set(ids);
    onEdgesChangeVotes(getEdges().filter((e) => gone.has(e.source) || gone.has(e.target)).map((e) => ({ id: e.id, type: "remove" })));
    handleNodesChange(ids.map((id) => ({ id, type: "remove" })));
  }, [onEdgesChangeVotes, handleNodesChange, getEdges]);

  // One line, or all those drawn as one.
  const deleteEdge = useCallback(
    (ids) => setEdges((eds) => eds.filter((e) => ![].concat(ids).includes(e.id))),
    [setEdges]
  );

  // "Repaired instantly", once for the whole diagram (#299).
  const everyInstant = useMemo(() => allInstant(nodes), [nodes]);
  const toggleAllInstant = useCallback(() => {
    setNodes((nds) => setInstantRepair(nds, !allInstant(nds)));
  }, [setNodes]);

  // The maintenance groups the blocks name (#157), for the group pickers.
  const groupNames = useMemo(
    () => [...new Set(nodes.map((n) => n.data?.maintenance_group).filter(Boolean))].sort(),
    [nodes]
  );

  return {
    onEdgesChangeVotes, makeRepeatOf, keepSeparate, keepAllNeeded, fixVote, autoLayout, changeKind, setNodeState, addComponent,
    makeKNode, makeBlock, dropBlock, addKNode, addBlock, cloneNode, repeatNode, handleNodesChange, deleteNode, deleteBlocks,
    deleteEdge, everyInstant, toggleAllInstant, groupNames,
  };
}
