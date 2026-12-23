import { recurrentFields } from "../recurrentMapping.js";
import { postJson, request } from "./core.js";

// ---- Recurrent-event (repairable-system) models ----------------------------
export function getRecurrentOptions() {
  return request("/api/recurrent/options");
}

function recurrentForm(file, { datasetId, mapping, model, unit, name, options, windows, recordEnd, systems } = {}) {
  const form = new FormData();
  if (name) form.append("name", name);
  if (datasetId) form.append("dataset_id", datasetId);
  else if (file) form.append("file", file);
  // i, x and the optional modifiers (``mode``: each failure's mode or cause,
  // #232 / #65; ``ws``/``we``: observation windows), then the covariates (#65):
  // recurrentMapping.js. Then a model's options and windows entered by hand.
  for (const [k, v] of recurrentFields(mapping)) form.append(k, v);
  if (options?.baseline) form.append("baseline", options.baseline);
  if (options?.m != null && options.m !== "") form.append("m", String(options.m));
  if (options?.dist) form.append("dist", options.dist);
  if (windows && String(windows).trim()) form.append("windows", windows);
  // One end of test for every system with no end of record of its own.
  if (recordEnd && typeof recordEnd === "object") form.append("record_end", JSON.stringify(recordEnd)); // each system's own
  else if (recordEnd != null && String(recordEnd).trim()) form.append("record_end", String(recordEnd).trim());
  // Only these systems, fitted by themselves (none: every system).
  (systems || []).forEach((sid) => form.append("systems", sid));
  if (model) form.append("model", model);
  if (unit) form.append("unit", unit);
  return form;
}

export function fitRecurrent(file, opts) {
  return request("/api/recurrent/fit", { method: "POST", body: recurrentForm(file, opts) });
}

export function saveRecurrentModel(name, file, opts) {
  return request("/api/recurrent/models", { method: "POST", body: recurrentForm(file, { ...opts, name }) });
}

// Build a recurrent model from known parameters (no dataset) — a "simple model"
// for repairable-system decisions (e.g. optimal repairs before replacement).
export function createRecurrentFromParams(name, model, { alpha, beta, horizon, unit } = {}) {
  const form = new FormData();
  form.append("name", name);
  form.append("model", model);
  form.append("alpha", alpha);
  form.append("beta", beta);
  form.append("horizon", horizon);
  if (unit) form.append("unit", unit);
  return request("/api/recurrent/from-params", { method: "POST", body: form });
}

export function listRecurrentModels() {
  return request("/api/recurrent/models");
}

export function getRecurrentModel(id) {
  return request(`/api/recurrent/models/${id}`);
}

export function deleteRecurrentModel(id) {
  return request(`/api/recurrent/models/${id}`, { method: "DELETE" });
}

export function predictRecurrent(id, horizon) {
  return request(`/api/recurrent/models/${id}/predict`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ horizon }),
  });
}

// The Calculator's values with their 90% bounds at t (and over [start, t]);
// ``profile`` the covariate values of a covariate model. Read-only.
export function calculateRecurrent(id, { t, start = null, profile = null, serviceLevel = null } = {}) {
  return request(`/api/recurrent/models/${id}/calculate`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ t, start, profile, service_level: serviceLevel }),
  });
}

// The fleet's failures over the next ``horizon`` from where each of the
// model's systems is now, with a 90% range. Read-only.
export function recurrentFromNow(id, horizon, serviceLevel = null) {
  return request(`/api/recurrent/models/${id}/from-now`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ horizon, service_level: serviceLevel }),
  });
}

// A system's next failure at its age (the analyse next_failure tool's
// numbers): the chance of a failure within ``within`` with its 90% one-sided
// upper bound, and the time to it. Read-only.
export function recurrentNextFailure(id, { age, within = null, quantiles = null } = {}) {
  return request(`/api/recurrent/models/${id}/next-failure`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ age, within, quantiles }),
  });
}

// The MTBF against time with its 90% range, and when it gets to ``target``. ``until``: how far the curve goes;
// ``at``: a time to give the MTBF at too. Read-only.
export function recurrentMtbfTarget(id, { target = null, until = null, at = null } = {}) {
  return postJson(`/api/recurrent/models/${id}/mtbf-target`, { target, until, at });
}

// Optimal overhaul interval (minimal repair between overhauls) — read-only.
// Overhaul every X, replace after N overhauls (Strategy › Overhaul and replace): `recurrent_model_id`
// (a saved repairable model) or `form` + `params`, the costs, overhaul_restores (%), optional
// downtimes (hours) with downtime_cost, max_overhauls. Exact, free; nothing is saved.
export function overhaulReplace(body) {
  return postJson("/api/strategy/overhaul-replace", body);
}

// Repair again or replace, for a fleet, from a joint frailty model typed as parameters (gap 4.6).
export function repairOrReplace(body) {
  return postJson("/api/strategy/repair-or-replace", body);
}

export function recurrentOverhaul(id, costRepair, costOverhaul) {
  return request(`/api/recurrent/models/${id}/overhaul`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ cost_repair: costRepair, cost_overhaul: costOverhaul }),
  });
}

// The best release time (Okumoto-Goel) of a saved software growth model:
// { test_cost, fix_cost, field_cost, life?, reliability?, mission? }.
export function recurrentReleaseTime(id, body) {
  return request(`/api/recurrent/models/${id}/release-time`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
}

// The prediction check of a saved repairable model (one stream of failures),
// kept with the model: { result }.
export function recurrentPredictionCheck(id) {
  return request(`/api/recurrent/models/${id}/prediction-check`, { method: "POST" });
}

// Reliability growth projection (AMSAA-Crow, #232): the panel's inputs (the
// dataset's columns and the failure modes in the chosen column, plus the saved
// settings and result), and a run — saved with the model when you can edit it.
export function getRecurrentProjection(id, modeColumn) {
  const q = modeColumn ? `?mode_column=${encodeURIComponent(modeColumn)}` : "";
  return request(`/api/recurrent/models/${id}/projection${q}`);
}

export function runRecurrentProjection(id, { fef, bc, testEnd, modeColumn, save = true } = {}) {
  return request(`/api/recurrent/models/${id}/projection`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ fef, bc, test_end: testEnd ?? null, mode_column: modeColumn || null, save }),
  });
}
