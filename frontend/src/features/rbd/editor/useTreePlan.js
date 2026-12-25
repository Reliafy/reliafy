// The planned work a linked RBD's blocks take from their positions' tasks (rbdTreePlan.js).
import { useEffect, useMemo, useState } from "react";
import { getRbdTreePlan } from "../../../api.js";
import { useRoles } from "../../../RolesProvider.jsx";
import { applyTreePlan, treeGraph, treeKey } from "../../../rbdTreePlan.js";

// ``liveRef``: the canvas as it is now (useDiagramState).
export default function useTreePlan({ savedRbdId, nodes, rbdUnit, repairable, liveRef }) {
  // A diagram linked to a position (built from it, or a New blank RBD there): each block standing
  // for a position takes its planned work from that position's tasks (rbdTreePlan.js), read now
  // and again when the blocks change or the window comes back into view. Nothing is copied into
  // the diagram: calculations use calcNodes, saving uses nodes.
  const maintenanceOn = !!useRoles()?.has?.maintenance;
  const [treePlan, setTreePlan] = useState(null);
  const [treeTick, setTreeTick] = useState(0);
  const blocksKey = useMemo(() => treeKey(nodes, rbdUnit), [nodes, rbdUnit]);
  useEffect(() => {
    if (!maintenanceOn || !savedRbdId) {
      setTreePlan(null);
      return undefined;
    }
    let live = true;
    const t = setTimeout(() => {
      getRbdTreePlan(savedRbdId, treeGraph(liveRef.current.nodes, liveRef.current.unit))
        .then((d) => live && setTreePlan(d?.position ? d : null))
        .catch(() => live && setTreePlan(null));
    }, 300);
    return () => { live = false; clearTimeout(t); };
  }, [maintenanceOn, savedRbdId, blocksKey, treeTick, liveRef]);
  useEffect(() => {
    if (!maintenanceOn || !savedRbdId) return undefined;
    const again = () => { if (document.visibilityState !== "hidden") setTreeTick((n) => n + 1); };
    window.addEventListener("focus", again);
    document.addEventListener("visibilitychange", again);
    return () => { window.removeEventListener("focus", again); document.removeEventListener("visibilitychange", again); };
  }, [maintenanceOn, savedRbdId]);
  const calcNodes = useMemo(() => (repairable ? applyTreePlan(nodes, treePlan) : nodes), [nodes, treePlan, repairable]);

  return { treePlan, calcNodes };
}
