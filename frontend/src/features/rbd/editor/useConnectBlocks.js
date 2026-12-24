// Connecting blocks on the RBD canvas: a line drawn between two, Connect to ›, and C on the
// selection (in the order clicked, or column to column).
import { useCallback, useEffect, useRef } from "react";
import { addEdge } from "reactflow";
import { blockName, chainPairs, trackSelection } from "../../../rbdBuilderOps.js";
import { COL_GAP, EDGE_OPTIONS } from "./constants.js";

// ``nodes``: the blocks as they're drawn; ``unitsOf``: the blocks one of them stands for (useFoldedUnits), so a line
// to identical units drawn as one is a line to each.
export default function useConnectBlocks({ nodes, unitsOf, setEdges, setConnectHint, tab, modal, menu, ownsKey }) {
  const join = useCallback((eds, line) => {
    const from = unitsOf(line.source);
    const to = unitsOf(line.target);
    if (line.source === line.target && from.length > 1) return eds;
    return from.reduce((all, source) => to.reduce((acc, target) => addEdge({ ...line, ...EDGE_OPTIONS, source, target }, acc), all), eds);
  }, [unitsOf]);
  const onConnect = useCallback(
    (params) => setEdges((eds) => join(eds, params)),
    [setEdges, join]
  );
  // Connect to › on a block's menu: one line from it to the block picked.
  const connectTo = useCallback((source, target) => {
    onConnect({ source, target, sourceHandle: null, targetHandle: null });
    const name = (nid) => blockName(nodes.find((n) => n.id === nid) || { id: nid });
    setConnectHint(`Connected ${name(source)} to ${name(target)}.`);
  }, [onConnect, nodes, setConnectHint]);

  // Wire up the selected blocks without dragging between handles (press C).
  //
  // An RBD is stages in series, each holding components in parallel — so the
  // selection is grouped into columns by x and consecutive columns are joined
  // every-to-every. Two blocks side by side become one link; one block plus two
  // stacked ones becomes a fan-out into a redundant stage; box-select a region
  // and it wires the whole thing up in one press. addEdge skips connections that
  // already exist, so pressing it twice is harmless.
  // Clicked one at a time (#299), the blocks are wired in the order clicked:
  // a series chain, whatever their positions on screen.
  const clickOrder = useRef({ ids: [], ordered: true });
  const onSelectionChange = useCallback(({ nodes: selected }) => {
    clickOrder.current = trackSelection(clickOrder.current, (selected || []).map((n) => n.id));
  }, []);
  const connectSelected = useCallback(() => {
    const chosen = nodes.filter((n) => n.selected);
    if (chosen.length < 2) {
      setConnectHint("Click two or more blocks in order (shift-click), then press C.");
      return;
    }
    const order = clickOrder.current;
    const chosenIds = new Set(chosen.map((n) => n.id));
    if (order.ordered && order.ids.length === chosen.length && order.ids.every((id) => chosenIds.has(id))) {
      let added = 0;
      setEdges((eds) => {
        const next = chainPairs(order.ids).reduce(
          (acc, [source, target]) => join(acc, { source, target }),
          eds
        );
        added = next.length - eds.length;
        return next;
      });
      setConnectHint(
        added
          ? `Connected ${added} link${added === 1 ? "" : "s"} in the order you clicked.`
          : "Those blocks are already connected."
      );
      return;
    }
    const columns = [];
    for (const n of [...chosen].sort((a, b) => (a.position?.x ?? 0) - (b.position?.x ?? 0))) {
      const last = columns[columns.length - 1];
      // Same column if within half a column gap of the one being built.
      if (last && Math.abs((n.position?.x ?? 0) - last.x) < COL_GAP / 2) last.items.push(n);
      else columns.push({ x: n.position?.x ?? 0, items: [n] });
    }
    if (columns.length < 2) {
      setConnectHint("Those blocks are stacked in one column — nothing to connect in series.");
      return;
    }
    const pairs = [];
    for (let i = 0; i < columns.length - 1; i += 1)
      for (const s of columns[i].items)
        for (const t of columns[i + 1].items) pairs.push([s.id, t.id]);

    let added = 0;
    setEdges((eds) => {
      const next = pairs.reduce(
        (acc, [source, target]) => join(acc, { source, target }),
        eds
      );
      added = next.length - eds.length;
      return next;
    });
    setConnectHint(
      added
        ? `Connected ${added} link${added === 1 ? "" : "s"}.`
        : "Those blocks are already connected."
    );
  }, [nodes, join, setEdges, setConnectHint]);

  // C connects the selection. Ignored while typing, while a menu or modal is
  // open, and whenever a modifier is down so Cmd/Ctrl+C still copies.
  useEffect(() => {
    if (tab !== "builder" || modal || menu) return undefined;
    const onKey = (e) => {
      if (e.key !== "c" && e.key !== "C") return;
      if (e.metaKey || e.ctrlKey || e.altKey || !ownsKey(e)) return;
      const el = e.target;
      if (el?.isContentEditable || ["INPUT", "TEXTAREA", "SELECT"].includes(el?.tagName) || el?.closest?.(".sel-trigger, .sel-menu")) return;
      e.preventDefault();
      connectSelected();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [tab, modal, menu, connectSelected, ownsKey]);

  return { onConnect, connectTo, clickOrder, onSelectionChange, connectSelected };
}
