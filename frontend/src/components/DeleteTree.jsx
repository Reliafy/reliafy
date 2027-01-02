import { useCallback, useEffect, useRef, useState } from "react";
import { deleteRcm, deleteRcmPreview, deleteTree, deleteTreePreview, restoreTree } from "../api.js";
import { DELETE_NOTE, deleteButton, deleteLines, deleteTitle, deletedText, isUndoKey, rbdsNote, undoneText } from "../treeDelete.js";
import {
  RCM_DELETE_NOTE, rcmDeleteButton, rcmDeleteCounts, rcmDeleteLines, rcmDeleteTitle, rcmDeletedText,
} from "../rcmDelete.js";
import { useConfirm } from "./ConfirmProvider.jsx";
import { hasOpenLayer } from "../fullScreen.js";
import Toast from "./ui/Toast.jsx";

// Delete… on a position or location (the Explorer's row menu, the Assets and
// Products lists, the position and location pages; never an item): the app's
// confirm (useConfirm). It opens at once and asks the server what would go (a
// dry run), said in plain words; one click deletes it all (treeDelete.js has
// the words). `const del = useDeleteTree();` then
// `const done = await del({ kind, id, name })`: null when cancelled, else
// {answer, toast}: the server's answer, and the toast to show ({text, kind, id, name}).
export function useDeleteTree() {
  const confirm = useConfirm();
  return useCallback(async ({ kind, id, name }) => {
    let counts = null;
    const out = await confirm({
      title: `Delete “${name || "it"}”?`,
      confirmLabel: "Delete",
      pendingLabel: "Deleting…",
      failedWhat: "delete it",
      loadingLabel: "Counting what's inside it…",
      load: async () => {
        const c = await deleteTreePreview(kind, id);
        counts = { ...c, kind, name: c.name || name };
        const lines = deleteLines(counts);
        return {
          title: deleteTitle(counts),
          body: lines.length ? "Everything inside it goes too:" : "Nothing else is inside it.",
          lines,
          warning: rbdsNote(counts.rbds),
          note: DELETE_NOTE,
          confirmLabel: deleteButton(counts),
        };
      },
      run: async () => {
        const answer = await deleteTree(kind, id);
        const done = { ...answer, kind, name: answer.name || counts?.name || name };
        return { answer: done, toast: { text: deletedText(done), kind, id, name: done.name } };
      },
    });
    return out && typeof out === "object" ? out : null;
  }, [confirm]);
}

// Delete… on a row of a position's RCM (the RCM and FME(C)A tabs): a
// function, performance standard, functional failure or failure mode with
// everything under it. The same confirm as a position's: the server's dry-run
// counts in plain words ("2 functional failures, 5 failure modes, 3 tasks."),
// one click deletes it all (rcmDelete.js has the words). Resolves to null when
// cancelled, else {answer, toast} ({text, id, name}).
export function useDeleteRcm() {
  const confirm = useConfirm();
  return useCallback(async ({ kind, id, name }) => {
    let counts = null;
    const out = await confirm({
      title: `Delete “${name || "it"}”?`,
      confirmLabel: "Delete",
      pendingLabel: "Deleting…",
      failedWhat: "delete it",
      loadingLabel: "Counting what's under it…",
      load: async () => {
        const c = await deleteRcmPreview(kind, id);
        counts = { ...c, kind, name: c.name || name };
        const summary = rcmDeleteCounts(counts);
        return {
          title: rcmDeleteTitle(counts),
          body: summary ? `Everything under it goes too: ${summary}` : "Nothing else is under it.",
          lines: rcmDeleteLines(counts),
          note: RCM_DELETE_NOTE,
          confirmLabel: rcmDeleteButton(counts),
        };
      },
      run: async () => {
        const answer = await deleteRcm(kind, id);
        const done = { ...counts, ...answer, kind, name: answer.name || counts?.name || name };
        return { answer: done, toast: { text: rcmDeletedText(done), id, name: done.name } };
      },
    });
    return out && typeof out === "object" ? out : null;
  }, [confirm]);
}

// The toast after a delete, with Undo (also Ctrl+Z / Cmd+Z while it shows).
// For pages without a toast of their own (the Explorer has one). `deleted`:
// {text, kind, id, name}; `onRestored(answer)` after an undo, to read the
// list again.
export function DeletedToast({ deleted, onClose, onRestored }) {
  const [state, setState] = useState({ busy: false, text: null, tone: null });
  const busy = useRef(false);
  const undo = async () => {
    if (busy.current || state.text) return;
    busy.current = true;
    setState({ busy: true, text: null });
    try {
      const answer = await restoreTree(deleted.kind, deleted.id);
      setState({ busy: false, text: undoneText({ ...answer, name: deleted.name }) });
      onRestored?.(answer);
    } catch (e) {
      setState({ busy: false, text: `Couldn't undo it: ${e.message}`, tone: "error" });
    }
    busy.current = false;
  };
  useEffect(() => {
    if (state.text) return undefined;
    const onKey = (e) => {
      if (!isUndoKey(e) || hasOpenLayer(document)) return;
      e.preventDefault();
      undo();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }); // eslint-disable-line react-hooks/exhaustive-deps
  return (
    <Toast message={state.text || deleted.text} onClose={onClose}
           duration={state.busy ? null : state.text ? 5000 : 12000}
           tone={state.tone === "error" ? "danger" : null}
           action={state.text ? null : { label: "Undo", busyLabel: "Undoing…", busy: state.busy, onSelect: undo, title: "Undo (Ctrl+Z or Cmd+Z)" }} />
  );
}
