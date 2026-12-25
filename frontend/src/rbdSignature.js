// Signatures of an RBD, to tell when what was checked or calculated is no
// longer the diagram on screen.

// The diagram's own settings that change a repairable diagram's answer: its repair crews and maintenance groups,
// its safety function, and the values its blocks' open covariates take. With one crew set, the answer for a crew at
// every repair stayed on screen as if it were current.
const SETTINGS = ["repair_crews", "maintenance_groups", "safety_function", "target_sil", "conditions"];
const settingsOf = (graph) => Object.fromEntries(SETTINGS.filter((k) => (Array.isArray(graph[k]) ? graph[k].length : graph[k])).map((k) => [k, graph[k]]));

// A structural signature of the diagram (ignoring node positions) so callers
// can tell when it has changed since the last validation or calculation.
export function graphSignature(graph) {
  return JSON.stringify({
    nodes: (graph.nodes || []).map((n) => ({
      id: n.id,
      type: n.type,
      data: n.data,
    })),
    edges: (graph.edges || []).map((e) => ({
      source: e.source,
      target: e.target,
    })),
    unit: graph.unit || "",
    // Diagram-level costs (#99) change a repairable diagram's results.
    ...(graph.costs ? { costs: graph.costs } : {}),
    // A network is checked as one; phases add their own warnings (#160).
    ...(graph.network ? { network: graph.network } : {}),
    ...(graph.phases ? { phases: graph.phases } : {}),
    // Repairable or not, and the common-cause groups, change the check and
    // the answer alike.
    ...(graph.repairable ? { repairable: true } : {}),
    ...(graph.ccf_groups?.length ? { ccf_groups: graph.ccf_groups } : {}),
    ...settingsOf(graph),
  });
}

// The diagram a calculation was for: ``all`` its whole signature, ``answer`` the same without its guaranteed
// availability (costs.contract), which only the count of the simulated periods reads. Setting a target
// leaves the availability on screen as it is.
export function calculatedFor(graph) {
  const { contract, ...costs } = graph.costs || {};
  const all = graphSignature(graph);
  if (!contract) return { all, answer: all };
  return { all, answer: graphSignature({ ...graph, costs: Object.keys(costs).length ? costs : undefined }) };
}

// A result once the target it was simulated for has changed: without its count of the periods, and
// ``contract_due`` for the page to offer the simulation that counts them again.
export const resultForTarget = (result) => ({ ...result, contract: null, contract_due: true });

// Whether a shown result is out of date: the diagram has changed since the
// check (``checkStale``), or since the result was calculated (``resultSig``,
// the diagram's signature then, against ``graphSig``, now). A diagram that
// changed and passed a new check still hasn't been calculated.
export function resultIsStale({ result, resultSig, graphSig, checkStale = false }) {
  if (checkStale) return true;
  return result != null && resultSig != null && resultSig !== graphSig;
}
