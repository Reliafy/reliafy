// Saving the RBD: Save and Save as new, Rename, autosave (rbdAutosave.js), the save status, and
// what happens to unsaved changes when the tab closes or a link is followed.
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useNavigate } from "react-router-dom";
import { renameRbd, saveRbd } from "../../../api.js";
import { copyAsked } from "../../../calcMemory.js";
import { useConfirm } from "../../../components/ConfirmProvider.jsx";
import { saveEditorPrefs, useEditorPrefs } from "../../../editorPrefs.js";
import { createAutosaver, leaveLosesChanges, savePending, unloadAction } from "../../../rbdAutosave.js";
import { RBD_CALCULATED_EVENT } from "../../../rbdBuilderOps.js";
import { autosaveActive, editedOf, rbdSaveSnapshot, rbdSaveStatus } from "../../../rbdSaveState.js";
import { leaveConfirm } from "../../../confirm.js";
import { askOnce, opensBeside, useBackGuard } from "../../../useLeaveGuard.js";
import { useUnsavedSignal } from "../../../useUnsavedSignal.js";
import { viewOnlyReason } from "../../../treeRowMenu.js";
import { isBlank } from "../../../oneShot.js";
import { hasOwnUnits } from "../../../standbyWords.js";
import { useWorkspace } from "../../../WorkspaceProvider.jsx";

const NO_OP = () => {};

// ``drawn``: the diagram has a block on it, so there's something to save and share.
// ``dirty`` and ``snapNow``: changed since opened or saved, and the diagram now as a string
// (useDiagramHistory, useDiagramState). ``autosaveHeld``: a design was applied and not saved yet.
export default function useSaving({
  embedded, saveGraphRef, snapNow, dirty, savedRbdId, savedRbdName, savedRbdUpdatedAt, savedRbdReadOnly,
  savedRbdEdited = null, setSavedRbdEdited = NO_OP, savedCalcTime = null, saveFromTab = null, repairable = false, drawn = false,
  setSavedRbdId, setSavedRbdName, setSavedRbdUpdatedAt, setSavedRbdReadOnly, setSavedSnap, setModal, setTab,
  setConnectHint, autosaveHeld, setAutosaveHeld, onSaved, onMeta, onDirty,
}) {
  // The diagram the route last loaded (an id, or the imported graph): loaded
  // once each. A save sets it to the saved id, so the route catching up with
  // the save doesn't load the diagram again.
  const loadedRef = useRef(null);
  // Persist the current diagram as a saved RBD (updates the open one if any).
  // ``asNew`` (Save as new) saves a copy under a new id and opens it.
  // ``share``: saved from Share, so the page opens its Share box next.
  // ``auto``: autosave's, which leaves any open dialog alone and isn't a new id for the page.
  // The last saved time is kept in a ref too, so one save straight after another sends the
  // newer one (else the server would call it a conflict).
  const updatedAtRef = useRef(null);
  updatedAtRef.current = savedRbdUpdatedAt;
  // The Calculator's last calculation at a typed time ({ rbdId, evaluate_at, band }): sent with the
  // next save of that diagram (or of the unsaved one it was made on), which keeps it as the time its
  // shared page and report sections read it at.
  const lastCalcRef = useRef(null);
  useEffect(() => {
    const onCalc = (e) => { lastCalcRef.current = e.detail || null; };
    window.addEventListener(RBD_CALCULATED_EVENT, onCalc);
    return () => window.removeEventListener(RBD_CALCULATED_EVENT, onCalc);
  }, []);
  const calcFor = (id) => {
    const c = lastCalcRef.current;
    return c && (c.rbdId == null || c.rbdId === id) ? { evaluate_at: c.evaluate_at, band: c.band ?? null } : null;
  };
  const onSaveRbd = useCallback(
    async (name, asNew = false, { auto = false, share = false } = {}) => {
      const graph = saveGraphRef.current;
      const saved = await saveRbd(name, graph, asNew ? null : savedRbdId, asNew ? null : updatedAtRef.current,
        { auto, calc: calcFor(savedRbdId) || (asNew && savedCalcTime ? { evaluate_at: savedCalcTime } : null) });
      if (asNew && savedRbdId) copyAsked(`rbd:${savedRbdId}`, `rbd:${saved.id}`);
      loadedRef.current = saved.id;
      updatedAtRef.current = saved.updated_at || null;
      setSavedSnap(rbdSaveSnapshot(graph));
      setSavedRbdId(saved.id);
      setSavedRbdName(name);
      setSavedRbdUpdatedAt(saved.updated_at || null);
      setSavedRbdEdited(editedOf(saved));
      setSavedRbdReadOnly(false);
      if (!auto) setModal(null);
      // The first save: where the answer is (Dec 2026).
      if (!auto && !savedRbdId && !embedded && !share) {
        const todo = (graph.nodes || []).filter((n) => isBlank(n) && n.data?.state !== "working" && !hasOwnUnits(n.data)).length;
        setConnectHint(todo ? `Saved. ${todo === 1 ? "One block has" : `${todo} blocks have`} no life yet: double-click to give ${todo === 1 ? "it" : "each"} one, then calculate.`
          : "Saved. Its reliability is on the Calculator tab.");
      }
      if (!auto) setAutosaveHeld(false);
      onSaved?.(saved.id, { auto, share });
    },
    [savedRbdId, savedCalcTime, onSaved, saveGraphRef, setSavedSnap, setSavedRbdId, setSavedRbdName, setSavedRbdUpdatedAt, setSavedRbdEdited, setSavedRbdReadOnly, setModal, setAutosaveHeld, embedded, setConnectHint]
  );

  // Rename… in the page's ⋯ menu (DES-J10): the name alone, as the RBDs list's Rename… does; the
  // new saved time is kept so the next save isn't taken for a conflict.
  const renameSaved = useCallback(async (name) => {
    if (!savedRbdId) return;
    const saved = await renameRbd(savedRbdId, name);
    updatedAtRef.current = saved.updated_at || updatedAtRef.current;
    setSavedRbdUpdatedAt(updatedAtRef.current);
    setSavedRbdEdited(editedOf(saved));
    setSavedRbdName(saved.name || name);
  }, [savedRbdId, setSavedRbdUpdatedAt, setSavedRbdEdited, setSavedRbdName]);
  // The page header shows the diagram's name and holds Rename…, Share and Copy ID.
  useEffect(() => {
    onMeta?.({ id: savedRbdId, name: savedRbdName, readOnly: savedRbdReadOnly, rename: renameSaved,
      saveAsNew: saveFromTab ? () => saveFromTab("saveasnew") : null,
      saveToShare: !savedRbdId && drawn && saveFromTab ? () => saveFromTab("savetoshare") : null, edited: savedRbdEdited, repairable });
  }, [onMeta, savedRbdId, savedRbdName, savedRbdReadOnly, renameSaved, saveFromTab, savedRbdEdited, repairable, drawn]);

  // Save (#303): a diagram the user has named and can write saves straight
  // away; an unsaved one, or a shared sample (saved as a copy), asks for a
  // name. A failed save opens the dialog with the reason.
  const [saveError, setSaveError] = useState(null);
  const quickSave = useCallback(async () => {
    setSaveError(null);
    if (!savedRbdId || savedRbdReadOnly || !savedRbdName.trim()) {
      setTab("builder");
      setModal("saverbd");
      return false;
    }
    try {
      await onSaveRbd(savedRbdName);
      setConnectHint("Saved.");
      return true;
    } catch (e) {
      setSaveError(e);
      setTab("builder");
      setModal("saverbd");
      return false;
    }
  }, [savedRbdId, savedRbdReadOnly, savedRbdName, onSaveRbd, setTab, setModal, setConnectHint]);
  // What the question asked on leaving saves with: true once it's saved.
  const saveNow = useRef(null);
  saveNow.current = { save: quickSave, named: !!savedRbdId && !savedRbdReadOnly && !!savedRbdName.trim() };

  // Autosave (rbdAutosave.js): a diagram the user can write, once it has a name, saves itself a
  // moment after each change, unless they turned autosave off (Settings, or ⋯ here). A sample,
  // a shared diagram or one not saved yet keeps the explicit Save. Invalid half-built diagrams
  // save too: the check says what's wrong, it never stops a save.
  const { autosave: autosavePref } = useEditorPrefs();
  // A design applied from the Design tab holds autosave until the user saves (autosaveActive).
  const autosave = autosaveActive({ pref: autosavePref, savedId: savedRbdId, readOnly: savedRbdReadOnly,
    name: savedRbdName, held: autosaveHeld });
  // Back to the saved diagram (Undo): nothing to hold.
  useEffect(() => { if (!dirty) setAutosaveHeld(false); }, [dirty, setAutosaveHeld]);
  const [saveState, setSaveState] = useState({ state: "idle", error: null });
  const autoSaveRef = useRef(null);
  autoSaveRef.current = () => onSaveRbd(savedRbdName, false, { auto: true });
  const saverRef = useRef(null);
  if (!saverRef.current) {
    saverRef.current = createAutosaver({ save: () => autoSaveRef.current(), onState: setSaveState });
  }
  useEffect(() => {
    const saver = saverRef.current;
    if (!autosave) saver.cancel();
    else if (dirty) saver.schedule();
  }, [autosave, dirty, snapNow]);
  // Closing the builder (the pane, or another page) with a save waiting: save it now.
  useEffect(() => () => {
    const saver = saverRef.current;
    saver.flush();
    saver.dispose();
  }, []);
  // A team's workspace this person can only view: nothing here can be saved, so that's said at once.
  const viewOnly = viewOnlyReason(useWorkspace().activeTeam);
  const saveStatus = useMemo(
    () => rbdSaveStatus({ savedId: savedRbdId, readOnly: savedRbdReadOnly, dirty, autosave, saveState: saveState.state,
      error: saveState.error, held: autosaveHeld, viewOnly }),
    [savedRbdId, savedRbdReadOnly, dirty, autosave, saveState, autosaveHeld, viewOnly]
  );
  // Leaving would lose changes (autosave off, or its save failed): the Explorer's pane asks
  // before closing, and the page asks before a link takes it away.
  const losesChanges = !viewOnly && leaveLosesChanges({ dirty, autosave, saveState: saveState.state });
  useEffect(() => { onDirty?.(losesChanges); }, [onDirty, losesChanges]);
  // Also the update bar's unsaved signal: a new release doesn't reload the tab over changes
  // or a save still going.
  useUnsavedSignal("rbd-editor", losesChanges || savePending({ dirty, autosave, saveState: saveState.state }));
  // Closing or reloading the tab: with autosave on, a waiting save goes out at once (keepalive,
  // so it finishes as the page goes) and nothing is asked. The browser asks only when changes
  // would be lost (autosave off, its save failed, or the diagram is too big to send that way).
  const unloadRef = useRef(null);
  unloadRef.current = () => {
    const state = { dirty, autosave, saveState: saveState.state };
    const graph = saveGraphRef.current;
    const bodyBytes = state.dirty || savePending(state) ? JSON.stringify(graph || {}).length : 0;
    const act = unloadAction({ ...state, bodyBytes });
    if (act === "send") {
      saveRbd(savedRbdName, graph, savedRbdId, updatedAtRef.current,
        { auto: true, keepalive: true, calc: calcFor(savedRbdId) }).catch(() => {});
    }
    return act === "ask";
  };
  const watchUnload = losesChanges || savePending({ dirty, autosave, saveState: saveState.state });
  useEffect(() => {
    if (!watchUnload) return undefined;
    const onUnload = (e) => {
      if (unloadRef.current()) {
        e.preventDefault();
        e.returnValue = "";
      }
    };
    window.addEventListener("beforeunload", onUnload);
    return () => window.removeEventListener("beforeunload", onUnload);
  }, [watchUnload]);
  const confirm = useConfirm();
  const navigate = useNavigate();
  // Whether to leave: yes, or saved first ("save": one with a name saves and goes; one without asks for
  // its name, and stays until it has one).
  const askLeave = () => confirm({
    ...leaveConfirm("diagram"),
    other: { label: saveNow.current.named ? "Save and leave" : "Save…", value: "save" },
  }).then((ok) => (ok === "save" ? saveNow.current.save() : ok));
  const askRef = useRef(null);
  askRef.current = askLeave;
  // The browser's Back too, only when changes would be lost: a save that's waiting goes out as the page goes.
  useBackGuard(() => !embedded && losesChanges, askLeave);
  useEffect(() => {
    // In the Explorer the pane asks itself (onDirty).
    if (embedded || !watchUnload) return undefined;
    const leave = (url) => navigate(url.pathname + url.search + url.hash);
    const onClick = (e) => {
      if (e.defaultPrevented || e.button !== 0 || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return;
      const a = e.target?.closest?.("a[href]");
      if (!a || (a.target && a.target !== "_self") || a.hasAttribute("download")) return;
      if (opensBeside(a, e)) return;
      const url = new URL(a.href, window.location.href);
      if (url.origin !== window.location.origin || url.pathname === window.location.pathname) return;
      e.preventDefault();
      e.stopPropagation();
      const ask = () => askOnce(askRef.current).then((ok) => { if (ok) leave(url); });
      // Autosave on: save what waits first, then go; ask only if that save fails.
      if (losesChanges) { ask(); return; }
      const saver = saverRef.current;
      saver.flush().then(() => (saver.state === "failed" ? ask() : leave(url)));
    };
    document.addEventListener("click", onClick, true);
    return () => document.removeEventListener("click", onClick, true);
  }, [embedded, watchUnload, losesChanges, navigate]);
  const toggleAutosave = useCallback(() => {
    saveEditorPrefs({ autosave: !autosavePref }).catch(() => setConnectHint("Couldn't change autosave. Try again in a moment."));
  }, [autosavePref, setConnectHint]);

  return {
    loadedRef, lastCalcRef, onSaveRbd, saveError, quickSave, autosavePref, autosave, saveStatus, viewOnly, saverRef,
    toggleAutosave, navigate,
  };
}
