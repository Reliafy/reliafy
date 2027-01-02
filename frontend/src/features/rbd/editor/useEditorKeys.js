// The RBD builder's keys: F2 renames the selected block, Ctrl/⌘-Z and Ctrl/⌘-Shift-Z undo and
// redo, Ctrl/⌘-A selects every block, F toggles full screen, and (in the Explorer's pane) Delete removes the selection.
// C, which connects the selection, is useConnectBlocks'.
import { useEffect } from "react";
import { hasOpenLayer, isFullScreenKey, isTyping } from "../../../fullScreen.js";
import { historyKey } from "../../../rbdHistory.js";

export default function useEditorKeys({
  embedded, network, tab, modal, menu, renaming, rename, ownsKey, liveRef, clickOrder, shellRef, stepHistory, toggleFull,
  getNodes, getEdges, setNodes, deleteElements,
}) {
  useEffect(() => {
    if (tab !== "builder" || modal || renaming) return undefined;
    const onKey = (e) => {
      if (e.key !== "F2" || !ownsKey(e)) return;
      const el = e.target;
      if (el?.isContentEditable || ["INPUT", "TEXTAREA", "SELECT"].includes(el?.tagName) || el?.closest?.(".sel-trigger, .sel-menu")) return;
      const chosen = liveRef.current.nodes.filter((n) => n.selected && (network || (n.type !== "input" && n.type !== "output")));
      // One block selected, or of several the one clicked last.
      const last = clickOrder.current.ids[clickOrder.current.ids.length - 1];
      const target = chosen.length === 1 ? chosen[0].id : chosen.some((n) => n.id === last) ? last : null;
      if (!target) return;
      e.preventDefault();
      rename.start(target);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [network, tab, modal, renaming, rename, ownsKey, liveRef, clickOrder]);

  // Ctrl/⌘-Z undoes, Ctrl/⌘-Shift-Z (or Ctrl-Y) redoes. In a text box the box's own undo
  // works instead; with a dialog or menu open, nothing.
  useEffect(() => {
    if (tab !== "builder" || modal || renaming) return undefined;
    const onKey = (e) => {
      const which = historyKey(e);
      if (!which || isTyping(e) || !ownsKey(e) || hasOpenLayer(document)) return;
      e.preventDefault();
      stepHistory(which);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [tab, modal, renaming, ownsKey, stepHistory]);

  // Ctrl/⌘-A selects every block (the page's own would select its text), to edit, move or delete them together.
  useEffect(() => {
    if (tab !== "builder" || modal || menu || renaming) return undefined;
    const onKey = (e) => {
      if (!(e.metaKey || e.ctrlKey) || e.altKey || e.shiftKey || e.key.toLowerCase() !== "a") return;
      if (isTyping(e) || !ownsKey(e) || hasOpenLayer(document)) return;
      const ends = (n) => n.type === "input" || n.type === "output";
      if (getNodes().every(ends)) return;
      e.preventDefault();
      setNodes((nds) => nds.map((n) => (!!n.selected === !ends(n) ? n : { ...n, selected: !ends(n) })));
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [tab, modal, menu, renaming, ownsKey, getNodes, setNodes]);

  // F toggles full screen, on the same terms as C (not while typing, nor with
  // a menu or dialog open, nor with a modifier down: Cmd/Ctrl+F still finds).
  useEffect(() => {
    if (tab !== "builder" || modal || menu || renaming) return undefined;
    const onKey = (e) => {
      if (!isFullScreenKey(e) || hasOpenLayer(document) || e.target?.closest?.(".rbd-phases-pane")) return;
      // In the Explorer, F from outside the builder is the Explorer's own full screen.
      if (embedded && !shellRef.current?.contains(e.target)) return;
      e.preventDefault();
      toggleFull();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [tab, modal, menu, renaming, toggleFull, embedded, shellRef]);

  // Delete and Backspace remove what's selected. React Flow listens on the whole document; in the
  // Explorer that would take a block off the diagram for a key pressed in the tree, so there the
  // builder listens itself, on the same terms as C.
  useEffect(() => {
    if (!embedded || tab !== "builder" || modal || menu || renaming) return undefined;
    const onKey = (e) => {
      if (e.key !== "Delete" && e.key !== "Backspace") return;
      if (e.metaKey || e.ctrlKey || e.altKey || isTyping(e) || !ownsKey(e) || hasOpenLayer(document)) return;
      const chosenNodes = getNodes().filter((n) => n.selected);
      const chosenEdges = getEdges().filter((x) => x.selected);
      if (!chosenNodes.length && !chosenEdges.length) return;
      e.preventDefault();
      deleteElements({ nodes: chosenNodes, edges: chosenEdges });
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [embedded, tab, modal, menu, renaming, ownsKey, getNodes, getEdges, deleteElements]);
}
