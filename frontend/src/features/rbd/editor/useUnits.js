// How many identical units a voting node is over, set as one number (rbdUnits.js): copies wired the
// same way go in, or the last ones come out, in one step of Undo.
import { useCallback, useMemo } from "react";
import { formatCount } from "../../../format.js";
import { addUnits, dropUnits, unitNames, unitsInto } from "../../../rbdUnits.js";

export default function useUnits({
  nodes, setNodes, edges, setEdges, ccfGroups, setCcfGroups, costsField, newId, fitWhenMeasured, setConnectHint,
}) {
  const graph = useMemo(() => ({ ...costsField, nodes, edges, ccf_groups: ccfGroups }), [costsField, nodes, edges, ccfGroups]);
  const unitsAt = useCallback((voteId) => unitsInto(graph, voteId), [graph]);
  // ``total`` of the units in ``group`` ({ ids, labels }).
  const setCount = useCallback((group, total) => {
    const more = total - group.ids.length;
    if (!more || total < 1) return;
    const ids = Array.from({ length: Math.max(0, more) }, () => newId("component"));
    // The blocks as they are when each update runs: the dialog's other answers go on them in the same step.
    const change = (g) => (more > 0 ? addUnits(g, group.ids, ids) : dropUnits(g, group.ids, total));
    const out = change(graph);
    setNodes((nds) => change({ ...graph, nodes: nds }).nodes);
    setEdges(out.edges);
    setCcfGroups(out.ccf_groups);
    fitWhenMeasured(out.nodes.filter((n) => ids.includes(n.id)));
    const names = more > 0 ? out.nodes.filter((n) => ids.includes(n.id)).map((n) => n.data.label) : group.labels.slice(more);
    setConnectHint(`${more > 0 ? "Added" : "Took out"} ${unitNames(names)}: ${formatCount(total)} in all.`);
  }, [graph, newId, setNodes, setEdges, setCcfGroups, fitWhenMeasured, setConnectHint]);
  const setUnits = useCallback((voteId, total) => {
    const group = unitsInto(graph, voteId);
    if (group) setCount(group, total);
  }, [graph, setCount]);

  return { unitsAt, setUnits, setCount };
}
