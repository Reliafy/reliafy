import { altFields } from "../altGuess.js";
import { request, withEvent } from "./core.js";

// ---- Accelerated Life Testing (ALT) ----------------------------------------
export function getAltOptions() {
  return request("/api/alt/options");
}

function altForm(file, { datasetId, mapping, stress, distribution, lifeModel, unit, name, useStress } = {}) {
  const form = new FormData();
  if (name) form.append("name", name);
  if (datasetId) form.append("dataset_id", datasetId);
  else if (file) form.append("file", file);
  // The value x and/or its range xl / xr (#237), c, n, tl, tr; the stresses
  // s1 (required) and s2, with optional labels and units (#265): altGuess.js.
  for (const [k, v] of altFields(mapping, stress)) form.append(k, v);
  if (distribution) form.append("distribution", distribution);
  if (lifeModel) form.append("life_model", lifeModel);
  if (unit) form.append("unit", unit);
  // The use stress typed on the Model step (the user's units): the saved model opens at it.
  if (Array.isArray(useStress) && useStress.length) form.append("use_stress", JSON.stringify(useStress.map(Number)));
  return form;
}

export function fitAlt(file, opts) {
  return request("/api/alt/fit", { method: "POST", body: altForm(file, opts) });
}

export function saveAltModel(name, file, opts) {
  return withEvent(
    request("/api/alt/models", { method: "POST", body: altForm(file, { ...opts, name }) }),
    "alt_save"
  );
}

export function listAltModels() {
  return request("/api/alt/models");
}

export function getAltModel(id) {
  return request(`/api/alt/models/${id}`);
}

export function renameAltModel(id, name) {
  return request(`/api/alt/models/${id}`, {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ name }),
  });
}

// Keep the use stress entered on a saved model's page (the user's units; null forgets it).
export function saveAltUseStress(id, useStress) {
  return request(`/api/alt/models/${id}`, {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ use_stress: useStress }),
  });
}

export function deleteAltModel(id) {
  return request(`/api/alt/models/${id}`, { method: "DELETE" });
}

// Use-level reliability with its Wald confidence bounds (#231). ``opts``:
// { missionTime, confidence }.
export function evaluateAlt(id, useStress, refStress, opts = {}) {
  return request(`/api/alt/models/${id}/evaluate`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      use_stress: useStress,
      ...(refStress ? { ref_stress: refStress } : {}),
      ...(opts.missionTime != null ? { mission_time: opts.missionTime } : {}),
      ...(opts.confidence != null ? { confidence: opts.confidence } : {}),
    }),
  });
}

// The Diagnostics checks of a saved ALT model (SurPyval's diagnose()): the
// common shape, the life model's fit, the other life models and, with a use
// stress, how far it lies from the tested stresses.
export function diagnoseAlt(id, useStress = null) {
  return request(`/api/alt/models/${id}/diagnostics`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(useStress ? { use_stress: useStress } : {}),
  });
}

// Confidence bounds at a use stress by method (wald | lr | bootstrap, #231):
// the bounds, or (bootstrap with the compute queue) ``{ job }`` to poll at
// getRbdJob. A 402 (code pro_required) means bootstrap needs Pro.
export function altBounds(id, { useStress, method, confidence, missionTime, tMax }) {
  return request(`/api/alt/models/${id}/bounds`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      use_stress: useStress,
      method,
      ...(confidence != null ? { confidence } : {}),
      ...(missionTime != null ? { mission_time: missionTime } : {}),
      ...(tMax != null ? { t_max: tMax } : {}),
    }),
  });
}
