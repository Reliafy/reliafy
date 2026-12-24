// "+ Add block" on the RBD toolbar: a new block wired in where the selection says (after it, on
// the line, alongside it), gathered under a junction, vote or standby group, or dropped in the
// middle of the canvas.
import { useCallback, useMemo, useRef } from "react";
import {
  addParallelPair, allInstant, blockName, clearSpot, copyForAlongside, gatherable, inPlaceItems, insertAfter,
  insertAlongside, insertOnEdge, nextLabel, splitIdentical, unwiredBlocks, voteFedBy, wireNewBlock, wrapInStandby,
} from "../../../rbdBuilderOps.js";
import { makeRepeat } from "../../../rbdRepeats.js";
import { BESIDE_HINT, EDGE_OPTIONS, HORIZONTAL, WIRING_HINT } from "./constants.js";

// ``placeNewRef`` and ``placeVoteRef`` are given the current placeNew and placeVote each render: the
// dialogs' answers add through them (useBlockDialogs). ``openLife(id)``: the block's own dialog, opened as an
// empty component goes in, since it needs a name and a life before anything can be calculated (Escape
// leaves it empty, for a sketch). ``clickOrder``: the order the selection was clicked in (useConnectBlocks).
export default function useAddBlock({
  wrapper, screenToFlowPosition, nodes, edges, setNodes, setEdges, repairable, network, idRef, newId,
  fitWhenMeasured, setConnectHint, dropBlock, makeBlock, placeNewRef, placeVoteRef, clickOrder, setCcfGroups, inView = (list) => list,
  openLife,
}) {
  // "+ Add block" (#299): the block lands in the middle of the canvas in view,
  // a step down and right of the last one so a few in a row don't stack.
  const addOffset = useRef(0);
  const centrePos = useCallback(() => {
    const r = wrapper.current?.getBoundingClientRect();
    if (!r) return undefined;
    const step = (addOffset.current++ % 5) * 40;
    const p = screenToFlowPosition({ x: r.left + r.width / 2, y: r.top + r.height / 2 });
    return clearSpot(inView(nodes), { x: p.x - 80 + step, y: p.y - 30 + step });
  }, [screenToFlowPosition, nodes, wrapper, inView]);

  // "+ Add block" in place (#282): with a block, a line of blocks or a
  // connection selected, the new component is wired in — after the block or
  // on the connection (in series), or alongside the block or line (in
  // parallel, merged through a junction; a network shares the connections).
  // It becomes the selection.
  const inPlace = useMemo(() => inPlaceItems(nodes, edges, { repeats: !repairable && !network }), [nodes, edges, repairable, network]);
  const gathering = useMemo(() => (network ? null : gatherable(nodes)), [nodes, network]);
  const unwired = useMemo(() => unwiredBlocks(nodes, edges, { network }), [nodes, edges, network]);
  // ``at``: the block it's for (its right-click menu), else what's selected.
  const addInPlace = useCallback((key, at = null) => {
    const picked = at ? nodes.map((x) => ({ ...x, selected: x.id === at })) : nodes;
    const choice = inPlaceItems(picked, edges, { repeats: !repairable && !network });
    const item = choice?.items.find((i) => i.key === key);
    if (!item || item.reason) return;
    if (key === "repeat") {
      // The same unit drawn again (a linked copy), left unwired below it: it goes where the unit
      // appears again (the second train), never beside itself, so there's nothing to guess.
      const copy = makeRepeat(nodes, choice.ids[0], newId("component"));
      if (!copy) return;
      const spot = clearSpot(nodes, copy.position);
      const placed = { ...copy, position: spot, ...HORIZONTAL };
      setNodes([...nodes.map((x) => (x.selected ? { ...x, selected: false } : x)), { ...placed, selected: true }]);
      fitWhenMeasured([placed]);
      setConnectHint(`Added ↺ ${copy.data.label}, the same unit drawn again: it works or fails everywhere it's drawn. `
        + "Connect it where the unit appears again (for example, into the second train).");
      return;
    }
    const n = idRef.current++;
    // Alongside one block: a copy of it (model and all), the usual "another
    // of these" redundancy; anything else starts as an empty component.
    const copy = key === "alongside" ? copyForAlongside(nodes, choice.ids[0], newId(nodes.find((x) => x.id === choice.ids[0])?.type || "component")) : null;
    const block = copy ? { ...copy, ...HORIZONTAL } : {
      id: `c${n}`,
      type: "component",
      data: { label: `Component ${n}`, model: null, ...(repairable && allInstant(nodes) ? { instant_repair: true } : {}) },
      position: { x: 0, y: 0 },
      ...HORIZONTAL,
    };
    const graph = { nodes, edges };
    // "beside" and "bypass" are a new, different block in parallel; "alongside" a copy.
    const out = key === "after" ? insertAfter(graph, choice.ids[0], block)
      : key === "split" ? insertOnEdge(graph, choice.edge, block)
      : insertAlongside(graph, choice.ids, block, { junctionId: newId("knode"), junctions: !network, joinVote: key === "alongside" });
    setNodes(out.nodes);
    setEdges(out.edges.map((e) => (e.type ? e : { ...EDGE_OPTIONS, ...e })));
    // The canvas is as tall as the diagram: fit it again with the new block in.
    fitWhenMeasured([block]);
    const name = (id) => nodes.find((x) => x.id === id)?.data?.label || "the block";
    const vote = network ? null : voteFedBy(nodes, edges, choice.ids[0]);
    setConnectHint(
      key === "after" ? `Added ${block.data.label} after ${name(choice.ids[0])}, in series. ${BESIDE_HINT}`
        : key === "split" ? `Added ${block.data.label} on the line, in series. ${BESIDE_HINT}`
        : key === "beside" ? `Added ${block.data.label} beside ${name(choice.ids[0])}, in parallel: either one is enough${vote ? ` for that input of the vote, still ${vote.need} of ${vote.of}` : ""}. Give it its model.`
        : key === "alongside" && vote ? `Added ${block.data.label}, a copy of ${name(choice.ids[0])}, as one more into the vote: ${vote.need} of ${vote.of + 1} needed now. A partner for ${name(choice.ids[0])} alone? Use New block beside it.`
        : key === "alongside" ? `Added ${block.data.label}, a copy of ${name(choice.ids[0])}, in parallel: a separate unit. The same unit drawn twice? Use Repeat it elsewhere.`
        : `Added ${block.data.label} beside the ${choice.ids.length} selected blocks, in parallel.`
    );
    if (!copy) openLife(block.id);
  }, [nodes, edges, repairable, network, newId, setNodes, setEdges, fitWhenMeasured, idRef, setConnectHint, openLife]);

  // "+ Add block > Parallel" on a repairable diagram: a block for n identical units can't go there
  // (each unit is repaired on its own), so two components side by side through a junction, each
  // its own block to give a failure and repair model.
  const addPairFromMenu = useCallback(() => {
    const instant = repairable && allInstant(nodes) ? { instant_repair: true } : {};
    const i = idRef.current;
    idRef.current += 2;
    const mk = (k) => ({ id: `c${i + k}`, type: "component", data: { label: `Component ${i + k}`, model: null, ...instant },
      position: { x: 0, y: 0 }, ...HORIZONTAL });
    const a = mk(0);
    const b = mk(1);
    const out = addParallelPair({ nodes, edges }, a, b, { junctionId: newId("knode"), look: EDGE_OPTIONS, pos: centrePos() });
    setNodes(out.nodes);
    setEdges(out.edges.map((e) => (e.type ? e : { ...EDGE_OPTIONS, ...e })));
    fitWhenMeasured([a, b]);
    setConnectHint(out.wired
      ? `Added ${a.data.label} and ${b.data.label} side by side (1 of 2 needed). Give each its failure and repair.`
      : `Added ${a.data.label} and ${b.data.label} side by side, joined at a junction (1 of 2 needed). Connect what feeds them and what the junction feeds.`);
  }, [nodes, edges, repairable, newId, centrePos, setNodes, setEdges, fitWhenMeasured, idRef, setConnectHint]);

  // "+ Add block" (any kind: a component, a junction, a voting node, a
  // standby group, load-sharing, series or parallel of n, a sub-system) is
  // wired in the same way (wireNewBlock): after the one selected block or on
  // the one selected connection, between Input and Output on a new diagram,
  // or last in series before Output. Only when none of those applies does it
  // land unwired in the middle of the canvas, with how to connect it.
  const placeNew = useCallback((block, name) => {
    const label = name || block.data?.label || "the block";
    const out = wireNewBlock({ nodes, edges }, block, EDGE_OPTIONS);
    if (!out) {
      dropBlock(block, centrePos());
      setConnectHint(`Added ${label}, not connected yet. ${WIRING_HINT}`);
      return;
    }
    setNodes(out.nodes);
    setEdges(out.edges);
    fitWhenMeasured([block]);
    const name2 = (id) => blockName(nodes.find((x) => x.id === id) || { id });
    setConnectHint(
      out.how === "branches" ? `Added ${label} with the ${out.count} selected blocks wired into it, side by side.`
        : out.how === "after" ? `Added ${label} after ${name2(out.target)}, in series. ${BESIDE_HINT}`
        : out.how === "split" ? `Added ${label} on the line, in series.`
        : out.how === "first" ? `Added ${label} between Input and Output.`
        : `Added ${label} last in series, before Output. Select a block or a line first to put it elsewhere.`
    );
  }, [nodes, edges, dropBlock, centrePos, setNodes, setEdges, fitWhenMeasured, setConnectHint]);

  // "2 of 3" in one step: a parallel block of n with ``need`` working goes in as n blocks joined at
  // a vote, wired as any new block is (or at ``flow``, a right-click). Gives the units' ids: their
  // model is asked for once, for all of them.
  const placeVote = useCallback((block, need, flow = null) => {
    const wired = flow ? null : wireNewBlock({ nodes, edges }, block, EDGE_OPTIONS);
    const base = wired || { nodes: [...nodes, { ...block, position: clearSpot(nodes, flow || centrePos()) }], edges };
    const count = block.data.n;
    const ids = [...Array.from({ length: count }, () => newId("component")), newId("knode")];
    const out = splitIdentical(base, block.id, ids, EDGE_OPTIONS, need);
    setNodes(out.nodes);
    setEdges(out.edges.map((e) => (e.type ? e : { ...EDGE_OPTIONS, ...e })));
    fitWhenMeasured(out.nodes.filter((x) => out.units.includes(x.id)));
    setConnectHint(`Added ${count} blocks side by side, ${need} of ${count} needed${wired ? "" : `, not connected yet. ${WIRING_HINT}`}`);
    return out.units;
  }, [nodes, edges, centrePos, newId, setNodes, setEdges, fitWhenMeasured, setConnectHint]);

  placeNewRef.current = placeNew;
  placeVoteRef.current = placeVote;

  // "Standby group" with two or more components selected wraps them, as Junction and Voting node
  // gather theirs: the first is the duty unit, the rest its spares, in their place on the diagram.
  // Anything else selected (or nothing): a new empty standby block, wired in as any block is.
  const standbyWraps = gathering
    ? wrapInStandby({ nodes, edges }, gathering, { id: "probe", type: "standby", data: {}, position: { x: 0, y: 0 } })
    : null;
  const addStandbyFromMenu = useCallback(() => {
    const made = makeBlock("standby");
    const block = { ...made, data: { ...made.data, label: nextLabel(nodes, made.data.label) } };
    // The duty unit is the one clicked first, when they were clicked one at a time.
    const order = clickOrder.current;
    const ids = gathering && order.ordered && order.ids.length === gathering.length
      && gathering.every((id) => order.ids.includes(id)) ? order.ids : gathering;
    const out = ids ? wrapInStandby({ nodes, edges }, ids, block, { repairable }) : null;
    if (!out) {
      placeNew(block, "a standby group");
      return;
    }
    setNodes(out.nodes);
    setEdges(out.edges.map((e) => (e.type ? e : { ...EDGE_OPTIONS, ...e })));
    // The units are one block now: a common-cause group loses them (and goes, left with one).
    const gone = new Set(gathering);
    setCcfGroups((prev) => prev.map((g) => ({ ...g, members: (g.members || []).filter((m) => !gone.has(m)) }))
      .filter((g) => g.members.length >= 2));
    fitWhenMeasured([out.nodes.find((n) => n.id === block.id)]);
    const [duty, ...spares] = out.units;
    setConnectHint(`${out.units.join(" and ")} are now one cold standby block: ${duty} on duty, ${spares.join(", ")} `
      + `${spares.length === 1 ? "the spare" : "the spares"}${out.differ && repairable ? `, all on ${duty}'s life and repair` : ""}.`);
  }, [gathering, nodes, edges, repairable, makeBlock, placeNew, setNodes, setEdges, fitWhenMeasured, clickOrder, setCcfGroups, setConnectHint]);

  const addComponentFromMenu = useCallback(() => {
    const n = idRef.current++;
    placeNew({
      id: `c${n}`,
      type: "component",
      data: { label: `Component ${n}`, model: null, ...(repairable && allInstant(nodes) ? { instant_repair: true } : {}) },
      position: { x: 0, y: 0 },
      ...HORIZONTAL,
    });
    openLife(`c${n}`);
  }, [nodes, repairable, placeNew, idRef, openLife]);

  return {
    inPlace, gathering, unwired, addInPlace, addPairFromMenu, placeNew, standbyWraps, addStandbyFromMenu,
    addComponentFromMenu,
  };
}
