import { downloadFile, request, withEvent } from "./core.js";

// ---- Fault trees built by hand (System models › Fault trees) ---------------

export function listFaultTrees() {
  return request("/api/fault-trees");
}

export function getFaultTree(id) {
  return request(`/api/fault-trees/${id}`);
}

export function saveFaultTree(name, tree, id, expectedUpdatedAt) {
  return request("/api/fault-trees", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ name, tree, id: id || null, expected_updated_at: expectedUpdatedAt || null }),
  });
}

export function renameFaultTree(id, name) {
  return request(`/api/fault-trees/${id}`, {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ name }),
  });
}

export function deleteFaultTree(id) {
  return request(`/api/fault-trees/${id}`, { method: "DELETE" });
}

// The (unsaved) tree's top event, cut sets and importance, at time t (null: the default).
export function analyseFaultTree(tree, t = null) {
  return request("/api/fault-trees/analyse", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ tree, t: t ?? null }),
  });
}

// Save the tree's RBD as a new diagram, linked to the tree: {rbd_id, name, notes}.
export function faultTreeToRbd(id) {
  return request(`/api/fault-trees/${id}/rbd`, { method: "POST" });
}

export function downloadFaultTreeOpenPsa(name, tree, t = null) {
  return downloadFile("/api/fault-trees/export/openpsa", "fault-tree.xml", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ name, tree, t: t ?? null }),
  });
}

// Parse an Open-PSA or Galileo file into fault trees (nothing saved): {trees: [{name, tree?, notes, error?}]}.
export function importFaultTreeFile(file) {
  const form = new FormData();
  form.append("file", file);
  return request("/api/fault-trees/import", { method: "POST", body: form });
}

// A phased mission (#160): the (unsaved) graph's phases worked out — mission
// reliability, each phase's failure probability, the riskiest phase.
// ``currentState``: the blocks' states now (As of now), so the mission flies from their ages.
export function rbdPhases(graph, currentState = null) {
  return request("/api/rbds/phases", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(currentState ? { graph, current_state: currentState } : { graph }),
  });
}

// Availability with repairs for any diagram (non-repairable included): {graph, rbdId, repairs
// ({block id: mean time to repair}, hours where the clock is a time), period (diagram unit)}.
export function rbdRepairAvailability({ graph, rbdId = null, repairs = null, period = null }) {
  return request("/api/rbds/repair-availability", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ graph, rbd_id: rbdId, repairs: repairs || null, period: period ?? null }),
  });
}

// A network's two-terminal reliability (#160) at ``t`` (null = where it's
// about 90%), with ``tMax`` the curve's end (null = automatic).
export function rbdNetwork(graph, t = null, tMax = null) {
  return request("/api/rbds/network", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ graph, t: t ?? null, t_max: tMax ?? null }),
  });
}

// A network's points and lines placed by what joins what (Auto-arrange): {positions: {id: {x, y}}}.
export function arrangeNetwork(nodes, edges) {
  return request("/api/rbds/network/arrange", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ graph: {
      nodes: nodes.map(({ id, type }) => ({ id, type })), edges: edges.map(({ source, target }) => ({ source, target })),
    } }),
  });
}

// Redundancy design (non-repairable graphs): how many copies of each block.
// ``blocks`` = [{id, cost, weight?, volume?, max_copies, required, strategy,
// switching, name, types: [{name, model, cost, ...}]}]; give ``budget``
// ({cost?, weight?, volume?}) or ``target`` (reliability at ``t``). Returns
// { current, design, front, ... }. Nothing is saved.
export function designRbd({ graph, t, blocks, budget = null, target = null, mixing = true }) {
  return withEvent(
    request("/api/rbds/design", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ graph, t, blocks, budget, target, mixing }),
    }),
    "rbd_design"
  );
}

// The graph with one design (a result's ``design.blocks``) drawn on it, and
// its R(t). The builder puts it on the canvas unsaved.
export function applyRbdDesign({ graph, blocks, design, t }) {
  return request("/api/rbds/design/apply", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ graph, blocks, design, t }),
  });
}

// What each block needs for the system to meet a target (#53): a reliability
// at ``t`` (non-repairable) or a long-run availability (repairable). A 422
// for an unreachable target carries ``err.data.reachable``.
export function allocateRbd({ graph, target, method, t = null, options = {} }) {
  return request("/api/rbds/allocate", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ graph, target, method, t, options }),
  });
}

// The production availability (#122): the capacity distribution and the
// share of the demand delivered — ``{production: null}`` without capacities.
export function rbdProduction(graph, t = null) {
  return request("/api/rbds/production", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ graph, t }),
  });
}
