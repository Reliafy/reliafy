import { request } from "./core.js";

// ---- Reliability prediction (a parts count from handbook base rates) ------------

// The handbook's use environments and the page's defaults.
export function getPredictionEnvironments() {
  return request("/api/predictions/environments");
}
// What the field shows: the rate of ``failures`` in ``hours`` of running time, with its exact interval.
export function getFieldRate(failures, hours) {
  return request(`/api/predictions/field-rate?failures=${encodeURIComponent(failures)}&hours=${encodeURIComponent(hours)}`);
}
// The parts count for lines in an environment, saving nothing.
export function computePrediction(lines, environment, missionTime) {
  return request("/api/predictions/compute", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ lines, environment, mission_time: missionTime }),
  });
}
// A product's parts list as prediction lines (Reliafy Maintenance).
export function getPredictionLinesFromProduct(productId) {
  return request(`/api/predictions/from-product/${encodeURIComponent(productId)}`);
}
// Save a prediction: {name, inputs: {lines, environment, mission_time, product?, notes?}}.
// The results are computed on the server.
export function savePrediction(name, inputs) {
  return request("/api/predictions", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ name, inputs }),
  });
}
export function listPredictions() {
  return request("/api/predictions");
}
export function getPrediction(id) {
  return request(`/api/predictions/${encodeURIComponent(id)}`);
}
// {name?, inputs?}: rename, or replace the parts list (results computed again).
export function updatePrediction(id, body) {
  return request(`/api/predictions/${encodeURIComponent(id)}`, {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
}
export function deletePrediction(id) {
  return request(`/api/predictions/${encodeURIComponent(id)}`, { method: "DELETE" });
}
// The reliability data library's search (public): the part-type picker and the record pickers.
// ``use`` ("model" or "prior") keeps only the records usable as that on their own; the result's
// ``left_out`` says how many it hid, by why.
export function searchLibrary({ q, source, equipmentType, failureMode, kind, page, pageSize, use, facets } = {}) {
  const params = new URLSearchParams();
  if (q) params.set("q", q);
  if (source) params.set("source", source);
  if (equipmentType) params.set("equipment_type", equipmentType);
  if (failureMode) params.set("failure_mode", failureMode);
  if (kind) params.set("kind", kind);
  if (use) params.set("use", use);
  if (facets) params.set("facets", "true");
  if (page) params.set("page", String(page));
  if (pageSize) params.set("page_size", String(pageSize));
  const s = params.toString();
  return request(`/api/library/search${s ? `?${s}` : ""}`);
}
