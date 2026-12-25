// Common-cause groups on the RBD: the blocks coupled by a shared cause, the selection a new group
// can start from, and the group dialog's answer.
import { useMemo, useState } from "react";
import { ccfOverlap, ccfOverlapNotice, chipValue, groupWith } from "../../../ccfModels.js";
import { useTip } from "../../../components/ui/Tip.jsx";
import { onParallelPaths } from "../../../rbdBuilderOps.js";
import { isRepeat } from "../../../rbdRepeats.js";

export default function useCcfGroups({ nodes, edges, ccfGroups, setCcfGroups, setModal }) {
  const [ccfListOpen, setCcfListOpen] = useState(false);
  const [ccfCtx, setCcfCtx] = useState(null); // { members, beta, groupId? } for the modal
  // Common-cause: id -> beta (for the node badge), and the currently-selected
  // component nodes (the candidates for a new group).
  const ccfMap = useMemo(() => {
    const m = {};
    for (const g of ccfGroups) for (const id of g.members || []) m[id] = chipValue(g);
    return m;
  }, [ccfGroups]);
  const selectedComponentIds = useMemo(
    // A repeated block is its original, not another member.
    () => nodes.filter((n) => n.selected && n.type === "component" && !isRepeat(n)).map((n) => n.id),
    [nodes]
  );
  // The Common-cause group button: only for blocks on parallel paths (redundant ones), never a series pair.
  const ccfOffered = useMemo(
    () => selectedComponentIds.length >= 2 && onParallelPaths(nodes, edges, selectedComponentIds),
    [selectedComponentIds, nodes, edges]
  );
  // What the Common-cause group button is, on press (EDU-J03: it appeared after a split and said nothing).
  const ccfTip = useTip();
  const labelFor = (id) => nodes.find((n) => n.id === id)?.data?.label || id;

  const openCcfForSelection = () => {
    if (selectedComponentIds.length < 2) return;
    // A block can be in only one group: blocks already in one edit that group (joined with
    // the rest of the selection, or with each group they're in), never a second, overlapping one.
    const overlap = ccfOverlap(ccfGroups, selectedComponentIds);
    if (overlap) {
      const [g, ...rest] = overlap.existing;
      setCcfCtx({ members: overlap.members, beta: g.beta, basis: g.basis, mgl: g.mgl, alpha: g.alpha,
                  testing: g.testing, shocks: g.shocks, groupId: g.id, mergeIds: rest.map((x) => x.id),
                  notice: ccfOverlapNotice(overlap, labelFor) });
    } else {
      setCcfCtx({ members: selectedComponentIds, beta: 0.1 });
    }
    setModal("ccf");
  };
  // A group keeps a basis only when it isn't the rate (the default, #210), and
  // only its own model's settings: MGL's letters (#84) or the alpha factors (ccfModels.js).
  const submitCcf = (answer) => {
    setCcfGroups((prev) => {
      if (ccfCtx?.groupId) {
        const merged = new Set(ccfCtx.mergeIds || []);
        return prev
          .filter((g) => !merged.has(g.id))
          .map((g) => (g.id === ccfCtx.groupId ? groupWith({ ...g, members: ccfCtx.members }, answer) : g));
      }
      const id = `ccf-${Date.now().toString(36)}-${Math.round(Math.random() * 1e4)}`;
      return [...prev, groupWith({ id, members: ccfCtx.members }, answer)];
    });
    setModal(null);
    setCcfCtx(null);
  };
  const editCcf = (g) => {
    setCcfCtx({ members: g.members, beta: g.beta, basis: g.basis, mgl: g.mgl, alpha: g.alpha, testing: g.testing, shocks: g.shocks, groupId: g.id });
    setModal("ccf");
  };
  const removeCcf = (gid) => setCcfGroups((prev) => prev.filter((g) => g.id !== gid));

  return {
    ccfListOpen, setCcfListOpen, ccfCtx, setCcfCtx, ccfMap, selectedComponentIds, ccfOffered, ccfTip, labelFor,
    openCcfForSelection, submitCcf, editCcf, removeCcf,
  };
}
