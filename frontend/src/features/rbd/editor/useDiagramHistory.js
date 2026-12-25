// Changed or not, and Undo and Redo (rbdHistory.js): the diagram as last opened or saved against
// the canvas now, and every edit on this canvas as a step back.
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { emptyHistory, recordHistory, redoHistory, resetHistory, undoHistory } from "../../../rbdHistory.js";
import { rbdStepSnapshot } from "../../../rbdSaveState.js";

// ``opened`` goes up with each diagram loaded; ``changedOnOpenRef`` is set when it was
// opened with a change already made (both useDiagramState's).
export default function useDiagramHistory({
  nodes, saveGraph, snapNow, saveGraphRef, opened, changedOnOpenRef, restoreGraph, setConnectHint,
}) {
  // Saved or not, for the full-screen status (the page's title is hidden there):
  // the diagram as last opened or saved, against the canvas now.
  const [savedSnap, setSavedSnap] = useState(null);
  // Undo and Redo (rbdHistory.js): every edit on this canvas, for this session. Autosave keeps
  // each change, so this is the way back from one. Started again when a diagram is opened.
  const [history, setHistory] = useState(emptyHistory);
  const historyRef = useRef(history);
  historyRef.current = history;
  const stepNow = useMemo(() => rbdStepSnapshot(saveGraph), [saveGraph]);
  const putHistory = useCallback((h) => { historyRef.current = h; setHistory(h); }, []);
  // The opened diagram the snapshot is of. Compared with the count this render was given, never a
  // flag the load sets: a render's effects can run after the next diagram has loaded (the answer
  // came in just after the canvas measured its blocks), and would take the snapshot of the diagram
  // before, so the new one read "Unsaved changes" with nothing touched.
  const snapOfRef = useRef(null);
  useEffect(() => {
    if (snapOfRef.current === opened) return;
    snapOfRef.current = opened;
    setSavedSnap(changedOnOpenRef.current ? "" : snapNow);
    changedOnOpenRef.current = false;
    putHistory(resetHistory(saveGraph, stepNow));
  }, [opened, saveGraph, snapNow, stepNow, putHistory, changedOnOpenRef]);
  // Not changed while a diagram just loaded waits for its snapshot (the effect above).
  const rebasing = snapOfRef.current !== opened;
  // Changed since it was opened or saved.
  const dirty = !rebasing && savedSnap != null && snapNow !== savedSnap;
  // Each change is a step for Undo; a drag is one step (where it's let go), not one per frame.
  const dragging = nodes.some((n) => n.dragging);
  useEffect(() => {
    if (rebasing || dragging) return;
    putHistory(recordHistory(historyRef.current, saveGraphRef.current, stepNow));
  }, [stepNow, rebasing, dragging, putHistory, saveGraphRef]);
  // An edit made in the moment before it counts as a step can be undone too.
  const dirtySinceStep = !rebasing && history.present != null && stepNow !== history.present.key;
  const stepHistory = useCallback((which) => {
    const now = recordHistory(historyRef.current, saveGraphRef.current, rbdStepSnapshot(saveGraphRef.current));
    const step = which === "undo" ? undoHistory(now) : redoHistory(now);
    if (!step) {
      putHistory(now);
      return;
    }
    putHistory(step.history);
    restoreGraph(step.state);
    setConnectHint(which === "undo" ? "Undone." : "Redone.");
  }, [putHistory, restoreGraph, saveGraphRef, setConnectHint]);
  const undo = useCallback(() => stepHistory("undo"), [stepHistory]);
  const redo = useCallback(() => stepHistory("redo"), [stepHistory]);

  return { history, savedSnap, setSavedSnap, rebasing, dirty, dirtySinceStep, stepHistory, undo, redo };
}
