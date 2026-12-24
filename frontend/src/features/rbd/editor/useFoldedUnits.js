// Identical units drawn as one box on the canvas (rbdFold.js), and the choice to see them one by one. The
// diagram's own nodes and edges are never changed by it: this hook gives what to draw, and passes what
// happens to a box on to the blocks it stands for.
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { asDrawn, boxSizes, foldView, foldable, keepShown, lastShown, toBlockChanges, toLineChanges, unitsItems } from "../../../rbdFold.js";

// The same blocks but for where they are, or what's selected: what's alike hasn't changed.
const sameBlocks = (a, b) => a === b || (a.length === b.length
  && a.every((n, i) => n.id === b[i].id && n.type === b[i].type && n.data === b[i].data));

// ``opened`` goes up with each diagram loaded (useDiagramState), so a new id with a new count is another diagram
// and not this one saved.
export default function useFoldedUnits({
  nodes, setNodes, edges, ccfGroups, costsField, savedRbdId, opened, liveRef, fitWhenMeasured,
}) {
  const blocksRef = useRef(nodes);
  if (!sameBlocks(blocksRef.current, nodes)) blocksRef.current = nodes;
  const blocks = blocksRef.current;
  // The blocks drawn as one until now: they stay so when their lines go, but not in another diagram.
  const alreadyRef = useRef(new Set());
  const openedRef = useRef(null); // the one drawn before this render
  const fresh = openedRef.current !== opened;
  useEffect(() => { openedRef.current = opened; }, [opened]);
  const groups = useMemo(() => foldable({ ...costsField, nodes: blocks, edges, ccf_groups: ccfGroups }, fresh ? undefined : alreadyRef.current),
    [costsField, blocks, edges, ccfGroups, fresh]);

  // The blocks shown one by one, for this session, by diagram. A first save, or a copy, keeps the choice.
  const [kept, setKept] = useState({ id: null, ids: [] });
  if (kept.id !== savedRbdId) setKept({ id: savedRbdId, ids: fresh ? lastShown(savedRbdId) : kept.ids });
  useEffect(() => keepShown(kept.id, kept.ids), [kept]);
  const { folded, shown } = useMemo(() => {
    const own = new Set(kept.ids);
    const apart = (g) => g.ids.some((id) => own.has(id));
    return { folded: groups.filter((g) => !apart(g)), shown: groups.filter(apart) };
  }, [groups, kept.ids]);
  alreadyRef.current = new Set(folded.flatMap((g) => g.ids));

  const [sizes, setSizes] = useState({});
  // Where each box is from its first unit: kept through a drag, so passing over another block doesn't move it,
  // and for a box moved by hand until something else moves it (auto-arrange, Undo).
  const heldRef = useRef(new Map());
  const placedRef = useRef(new Map()); // box id -> { from, at: where the hand left its first unit }
  const view = useMemo(() => {
    const at = new Map(nodes.map((n) => [n.id, n.position]));
    const still = folded.filter((g) => {
      const placed = placedRef.current.get(g.id);
      const now = at.get(g.ids[0]);
      return placed && placed.at.x === now.x && placed.at.y === now.y;
    });
    const held = nodes.some((n) => n.dragging) ? heldRef.current : new Map(still.map((g) => [g.id, placedRef.current.get(g.id).from]));
    return foldView({ nodes, edges }, folded, { sizes, held });
  }, [nodes, edges, folded, sizes]);
  heldRef.current = new Map([...view.boxes].map(([id, b]) => [id, b.from]));
  const viewRef = useRef(view);
  viewRef.current = view;

  const blockChanges = useCallback((changes) => {
    const measured = boxSizes(changes, viewRef.current);
    if (Object.keys(measured).length) setSizes((s) => ({ ...s, ...measured }));
    const out = toBlockChanges(changes, viewRef.current, liveRef.current.nodes);
    for (const box of viewRef.current.boxes.values()) {
      const moved = out.find((c) => c.id === box.ids[0] && c.type === "position" && c.position);
      if (moved) placedRef.current.set(box.id, { from: box.from, at: moved.position });
    }
    return out;
  }, [liveRef]);
  const lineChanges = useCallback((changes) => toLineChanges(changes, viewRef.current), []);
  const unitsOf = useCallback((id) => viewRef.current.boxes.get(id)?.ids || [id], []);
  const linesOf = useCallback((id) => viewRef.current.lines.get(id) || [id], []);
  const drawnList = useCallback((list) => asDrawn(list, viewRef.current), []);
  // The blocks ``list`` as they're drawn, for finding a clear spot among them.
  const inView = useCallback((list) => [
    ...list.filter((n) => ![...viewRef.current.boxes.values()].some((b) => b.ids.includes(n.id))),
    ...viewRef.current.nodes.filter((n) => viewRef.current.boxes.has(n.id)),
  ], []);

  const showAll = useCallback((list) => {
    setKept((k) => ({ ...k, ids: [...new Set([...k.ids, ...list.flatMap((g) => g.ids)])] }));
  }, []);
  const showAsOne = useCallback((list) => {
    const back = new Set(list.flatMap((g) => g.ids));
    setKept((k) => ({ ...k, ids: k.ids.filter((id) => !back.has(id)) }));
  }, []);
  // One block has to be seen on its own (a problem or the plan names it): its group is shown one by one.
  const showBlock = useCallback((id) => {
    const box = [...viewRef.current.boxes.values()].find((b) => b.ids.includes(id));
    if (box) showAll([box]);
  }, [showAll]);
  const items = useMemo(() => unitsItems(folded, shown, { showAll, showAsOne }), [folded, shown, showAll, showAsOne]);
  const asOneItem = useCallback((id) => unitsItems([], shown.filter((g) => g.ids.includes(id)), { showAll, showAsOne })[0] || null, [shown, showAll, showAsOne]);

  // Drawn as one, or shown again: fit the diagram it makes. Units that went altogether leave the view alone.
  const wasRef = useRef([]);
  useEffect(() => {
    const was = wasRef.current;
    wasRef.current = folded;
    const added = folded.filter((g) => !was.some((w) => w.id === g.id));
    const back = was.filter((w) => !folded.some((g) => g.id === w.id)
      && w.ids.some((id) => liveRef.current.nodes.some((n) => n.id === id)));
    if (added.length || back.length) fitWhenMeasured(added.length ? added : back.flatMap((g) => liveRef.current.nodes.filter((n) => g.ids.includes(n.id))));
  }, [folded, fitWhenMeasured, liveRef]);
  // Some of a box's units selected and not others (one picked before they were drawn as one): none is, as
  // the box shows.
  useEffect(() => {
    const byId = new Map(nodes.map((n) => [n.id, n]));
    const mixed = new Set(folded.filter((g) => {
      const picked = g.ids.filter((id) => byId.get(id)?.selected).length;
      return picked && picked < g.ids.length;
    }).flatMap((g) => g.ids));
    if (mixed.size) setNodes((nds) => nds.map((n) => (n.selected && mixed.has(n.id) ? { ...n, selected: false } : n)));
  }, [nodes, folded, setNodes]);

  return {
    drawn: view, items, asOneItem, blockChanges, lineChanges, unitsOf, linesOf, drawnList, inView, showAll, showAsOne, showBlock,
  };
}
