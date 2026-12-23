import { authedFetch, downloadFile, jsonBody, postJson, readJson, request, withEvent } from "./core.js";

// ---- Condition and life (joint models of readings and failures) ------------
// Saved models of kind "joint": fitted to a lifetimes dataset (one row per
// unit) and a readings dataset (one row per reading). The fit is Pro and runs
// as a job when the calculation service is on (202 {job}: poll getRbdJob).

export function getJointOptions() {
  return request("/api/joint/options");
}

export function checkJointData(body) {
  return request("/api/joint/check", jsonBody("POST", body));
}

// 200 {model_id, model} (fitted here) or 202 {job} (queued): both resolve.
export async function fitJointModel(body) {
  const res = await authedFetch("/api/joint/models", jsonBody("POST", body));
  const data = await readJson(res);
  return { ...data, status: res.status };
}

export function listJointModels() {
  return request("/api/joint/models");
}

export function getJointModel(id) {
  return request(`/api/joint/models/${encodeURIComponent(id)}`);
}

export function updateJointModel(id, patch) {
  return request(`/api/joint/models/${encodeURIComponent(id)}`, jsonBody("PATCH", patch));
}

export function deleteJointModel(id) {
  return request(`/api/joint/models/${encodeURIComponent(id)}`, { method: "DELETE" });
}

export function getJointUnit(id, unitId, within = null) {
  return request(`/api/joint/models/${encodeURIComponent(id)}/units/${encodeURIComponent(unitId)}${within ? `?within=${within}` : ""}`);
}

// The running units' risk over a stretch of your own: { horizons, risk }.
export function getJointRisk(id, within) {
  return request(`/api/joint/models/${encodeURIComponent(id)}/risk?within=${within}`);
}

// A unit given by its values: {age, markers: [[age, value], ...], covariates}.
export function predictJointUnit(id, body) {
  return request(`/api/joint/models/${encodeURIComponent(id)}/predict`, jsonBody("POST", body));
}

// Download as Python: a script that refits the model with SurPyval's
// fit_from_df from the data it was fitted to. Free for every viewer.
export function downloadJointPython(id) {
  return downloadFile(`/api/joint/models/${encodeURIComponent(id)}/export.py`, "condition-based-risk.py");
}

// Download as Python for the other model kinds: a script that refits the model
// with SurPyval from its data (embedded) and prints the page's numbers. Free for
// every viewer. kind: "life" (non-repairable, regression and time-varying
// covariate models), "recurrent", "alt" or "degradation".
const PYTHON_EXPORT_PATHS = {
  life: (id) => `/api/models/${id}/export.py`,
  recurrent: (id) => `/api/recurrent/models/${id}/export.py`,
  alt: (id) => `/api/alt/models/${id}/export.py`,
  degradation: (id) => `/api/degradation/models/${id}/export.py`,
};

// ``asked`` ({at, age}, calcMemory.js askedTimes): what a life model's Calculator is asking, answered in the script.
export function downloadModelPython(kind, id, asked = {}) {
  const path = PYTHON_EXPORT_PATHS[kind];
  if (!path) return Promise.reject(new Error(`No Python download for ${kind} models.`));
  const query = new URLSearchParams(asked).toString();
  return withEvent(downloadFile(path(encodeURIComponent(id)) + (query ? `?${query}` : ""), "model.py"), "model_export_python");
}

// An optimal replacement or failure-finding answer as Python (kind: "optimal-replacement" or
// "failure-finding"): the calculator's inputs, as a SurPyval and RePyability script that works it out
// and prints the page's numbers. Free, like the calculators.
export function downloadStrategyPython(kind, body) {
  return withEvent(downloadFile(`/api/strategy/${encodeURIComponent(kind)}/export.py`, `${kind}.py`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  }), "strategy_export_python");
}

// One unit and its next planned replacement: as planned, now, deferred or skipped (exact, free).
export function replacementOptions(body) {
  return postJson("/api/strategy/replacement-options", body);
}

// A test plan as Python: the same inputs the calculator was given, as a
// SurPyval script that works the plan out and prints it.
export function downloadTestPlanPython(kind, body) {
  return withEvent(downloadFile(`/api/test-planning/${encodeURIComponent(kind)}/export.py`, "test_plan.py", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  }), "test_plan_export_python");
}
