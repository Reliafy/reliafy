import { useCallback } from "react";
import { deleteMaintenanceItem } from "../api.js";
import { ITEM_DELETE_NOTE, itemDeleteButton, itemDeleteLines } from "../itemDelete.js";
import { useConfirm } from "./ConfirmProvider.jsx";

// Delete… on an item's page: the app's confirm (useConfirm). It asks the
// server first (a dry run): what goes with it (a built item's tree, its own
// tasks), or why it can't go yet (fitted elsewhere, open work orders, positions
// inside it in use), in the server's words, with the button greyed. One click
// deletes it; the page then says it's deleted, with Restore.
// `const del = useDeleteItem();` then `const answer = await del(item)`: null
// when cancelled, else the server's answer.
export function useDeleteItem() {
  const confirm = useConfirm();
  return useCallback(async (item) => {
    const out = await confirm({
      title: `Delete “${item.name}”?`,
      confirmLabel: "Delete the item",
      pendingLabel: "Deleting…",
      failedWhat: "delete it",
      loadingLabel: "Checking what goes with it…",
      load: async () => {
        let plan;
        try {
          plan = await deleteMaintenanceItem(item.id);
        } catch (e) {
          // The server's reason it can't go yet, as the dialog's answer.
          if (e?.status && e.status < 500 && e.message) return { title: `“${item.name}” can't be deleted yet`, blocked: e.message };
          throw e;
        }
        const lines = itemDeleteLines(plan);
        return {
          body: lines.length ? "These go with it:" : "Only the item goes.",
          lines,
          note: ITEM_DELETE_NOTE,
          confirmLabel: itemDeleteButton(plan),
        };
      },
      run: async () => ({ answer: await deleteMaintenanceItem(item.id, { dryRun: false }) }),
    });
    return out && typeof out === "object" ? out.answer : null;
  }, [confirm]);
}
