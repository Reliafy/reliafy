// Opening a diagram in the RBD editor: the saved one the route names, an imported one, or a new
// one with a model's block; expanding its sub-systems; and the canvas offered to the assistant.
import { useCallback, useEffect } from "react";
import { expandRbdSubsystems, getRbd } from "../../../api.js";
import { graphWithModel, plainName } from "../../../modelNext.js";
import { registerRbdCanvas } from "../../../rbdBridge.js";
import { editedOf } from "../../../rbdSaveState.js";

// ``loadedRef``: the diagram the route last loaded; ``lastCalcRef``: the Calculator's last
// calculation (both useSaving's).
export default function useOpenDiagram({
  rbdId, imported, addModel, onModelAdded, onLoadError, loadGraph, applyGraph, saveGraph, liveRef, changedOnOpenRef,
  loadedRef, lastCalcRef, setModal,
}) {
  // ``model`` (a model's "Add to an RBD", #294): opened with its block added.
  const openRbd = useCallback(
    async (id, model = null) => {
      const full = await getRbd(id);
      const added = model ? graphWithModel(full.graph, model) : null;
      // The block just added is a change to the saved diagram: autosave keeps it.
      if (added) changedOnOpenRef.current = true;
      loadGraph(added ? added.graph : full.graph, full.id, full.name, full.updated_at || null, !!full.read_only,
        editedOf(full), full.model_names || null, full.calc_time || null);
      setModal(null);
      if (added) onModelAdded?.(plainName(model.name), added.wired);
    },
    [loadGraph, onModelAdded, changedOnOpenRef, setModal]
  );

  // Expand the sub-system blocks into their own blocks, wired as inside them (the server reads each
  // sub-system's RBD): what a repairable diagram and its Maintenance plan need. Unsaved until Save.
  const expandSubsystems = useCallback(async () => {
    const got = await expandRbdSubsystems(saveGraph);
    if (got.expanded?.length) applyGraph(got.graph);
    return got.notes || [];
  }, [saveGraph, applyGraph]);

  // Expose the live canvas to the AI assistant while the builder is mounted.
  useEffect(() => {
    return registerRbdCanvas({
      getGraph: () => ({ ...liveRef.current }),
      applyGraph,
    });
  }, [applyGraph, liveRef]);


  // Load the saved RBD named in the route (once per id); a route with no id is
  // a fresh diagram — or one just imported from another tool's file, which
  // opens unsaved (Save keeps it, under the usual plan limits).
  useEffect(() => {
    if (rbdId && loadedRef.current !== rbdId) {
      loadedRef.current = rbdId;
      lastCalcRef.current = null; // another diagram: the last calculation was on the one before
      // A diagram that isn't there (a mistyped or old link) must not look
      // like an empty, lost diagram: the page says so instead.
      openRbd(rbdId, addModel).catch((err) => onLoadError?.(err));
    } else if (!rbdId && imported?.graph && loadedRef.current !== imported) {
      loadedRef.current = imported;
      lastCalcRef.current = null;
      loadGraph(imported.graph, null, imported.name || "");
    } else if (!rbdId && addModel && loadedRef.current !== addModel) {
      loadedRef.current = addModel;
      lastCalcRef.current = null;
      loadGraph(graphWithModel(null, addModel).graph, null, "");
      onModelAdded?.(plainName(addModel.name), true);
    }
  }, [rbdId, imported, openRbd, loadGraph, addModel, onModelAdded, onLoadError, loadedRef, lastCalcRef]);

  return { expandSubsystems };
}
