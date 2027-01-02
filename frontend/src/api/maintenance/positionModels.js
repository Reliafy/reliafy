import { positionsQuery, postJson, request } from "../core.js";

// Life models on positions (the Explorer's Modelling tab): every model attached to a
// position in the tree, described (kind, headline numbers, quality, what uses it).
// ?position_ids= (only these) and ?within= (one asset's positions only), as given.

// Where the saved models sit on positions, seen from one: {top: {id, name}, uses: [{model_type,
// model_id, position_id, position_name, top_id, top_name, here}]} (the Assign list's groups).
export function getPositionModelUses(positionId) {
  return request(`/api/maintenance/positions/${encodeURIComponent(positionId)}/model-uses`);
}

// ``modelId``: only the links to that saved model (a model's own page asks whether positions use it).
export function listPositionModels(positionIds, { within = null, modelId = null } = {}) {
  const q = positionsQuery(positionIds, within);
  const m = modelId ? `model_id=${encodeURIComponent(modelId)}` : "";
  return request(`/api/maintenance/position-models${m ? (q ? `${q}&${m}` : `?${m}`) : q}`);
}
// One attached model in full (the panel): parameters, plot lines, data, what uses it.
export function getPositionModel(linkId, { age } = {}) {
  return request(`/api/maintenance/position-models/${linkId}${age ? `?age=${encodeURIComponent(age)}` : ""}`);
}
// Attach a model: {model_id, model_type} (a saved one), {from_class: true} or {fit: true,
// distribution, scope}; failure_mode_ids, note and replace_link_id with any of them.
export function linkPositionModel(positionId, body) {
  return request(`/api/maintenance/positions/${positionId}/models`, {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body),
  });
}
// A saved RBD's maintenance plan as its position's tasks give it (rbd_tree_plan.py): each block
// standing for a position, the tasks there and the one modelled. graph: the diagram as it stands.
export function getRbdTreePlan(rbdId, graph) {
  return postJson("/api/maintenance/rbd-tree-plan", { rbd_id: rbdId, ...(graph ? { graph } : {}) });
}
// Each block's age now from the item fitted at the position it stands for (the Calculator's "As of
// now"): {position, unit, blocks: {id: {age, basis, note, item} | {reason}}, unlinked}.
export function getRbdAgesNow(rbdId, graph) {
  return postJson("/api/maintenance/rbd-ages-now", { rbd_id: rbdId, ...(graph ? { graph } : {}) });
}
// The repairable RBDs whose plans read these tasks: {uses: [{rbd, block, task, used, last, outdated}]}.
export function getRbdPlanUses(taskIds) {
  return request(`/api/maintenance/rbd-plan-uses?task_ids=${encodeURIComponent((taskIds || []).join(","))}`);
}
export function unlinkPositionModel(linkId) {
  return request(`/api/maintenance/position-models/${linkId}`, { method: "DELETE" });
}
// A Bayesian update of a baseline with a position's history: previewed (nothing saved),
// or saved to Models and attached. body: {baseline, trust, exclude, age} (+ name, note,
// replace_link_id to save).
export function previewPositionBayes(positionId, body) {
  return request(`/api/maintenance/positions/${positionId}/bayes`, {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body),
  });
}
export function savePositionBayes(positionId, body) {
  return request(`/api/maintenance/positions/${positionId}/bayes/save`, {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body),
  });
}
// A parts-count prediction of a position from its parts list, previewed: body {environment?,
// mission_time?, assign?}. Save with linkPositionModel(id, {prediction: body}).
export function previewPositionPrediction(positionId, body) {
  return request(`/api/maintenance/positions/${positionId}/prediction`, {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body),
  });
}
// "Fit a life model…" previewed: body {data, method, prior?, distribution, trust?, failure_mode_ids,
// exclude, age?}. Save with linkPositionModel(id, {fit: true, ...body}).
export function previewPositionFit(positionId, body) {
  return request(`/api/maintenance/positions/${positionId}/fit-preview`, {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body),
  });
}
