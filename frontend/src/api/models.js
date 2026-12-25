import {
  appendCovariateUnits, appendFitOptions, appendMapping, downloadFile, request, withEvent,
} from "./core.js";

// ---- Saved models ----------------------------------------------------------

// Best fit's ranking of every distribution on a saved model's data (#293).
export function compareModel(id) {
  return request(`/api/models/${id}/compare`, { method: "POST" });
}

// The Anderson-Darling test of a saved model with its bootstrap p-value (on asking: never inside a fit).
export function gofTestModel(id) {
  return request(`/api/models/${id}/gof-test`, { method: "POST" });
}

// The Diagnostics tab's likelihood contour of a saved two-parameter model (worked out on asking), or of an
// unsaved fit at its ``functions.contour_path``.
export function likelihoodContour(id, path = null) {
  return request(path || `/api/models/${encodeURIComponent(id)}/likelihood-contour`, { method: "POST" });
}

// The same for an unsaved fit, at its ``functions.gof_test_path``.
export function gofTestLive(path) {
  return request(path, { method: "POST" });
}

// Stress-strength on a saved model's Calculator: the chance its strength beats a stress (or, with role
// "stress", a strength beats it). body: {role, other_model_id | other: {distribution_id, params}, n_loads}.
export function stressStrength(id, body) {
  return request(`/api/models/${encodeURIComponent(id)}/stress-strength`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
}

// Its Download as Python: a RePyability script that rebuilds both models and prints the same numbers.
export function downloadStressStrengthPython(id, body) {
  return withEvent(downloadFile(`/api/models/${encodeURIComponent(id)}/stress-strength/export.py`, "stress_strength.py", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  }), "stress_strength_export_python");
}

// ``withCorrelated``: correlated-lives models too (the Models page lists them; no picker of one life does).
export function listModels({ withCorrelated = false } = {}) {
  return request(withCorrelated ? "/api/models?with_correlated=true" : "/api/models");
}

export function getModel(id) {
  return request(`/api/models/${id}`);
}

// A regression model's "how good is this model?" scores (#176). Stored at fit
// time; for a model saved before that, computed (and cached) on request.
export function getModelValidation(id) {
  return request(`/api/models/${id}/validation`);
}

// A regression model's checks (#61): the proportional-hazards test, robust
// standard errors, ties and strata. Stored at fit time; for a model saved
// before them, computed (and cached) on request.
export function getModelDiagnostics(id) {
  return request(`/api/models/${id}/diagnostics`);
}

// The residuals behind the proportional-hazards test, for plotting. ``path``
// comes from the result payload (functions.residuals_path).
export function getResiduals(path) {
  return request(path);
}

// A saved regression with one category, over its data: each group's curve and its own estimate.
export function getGroupCurves(id) {
  return request(`/api/models/${encodeURIComponent(id)}/group-curves`);
}

// Persist a fit. Same form fields as fitModel, plus a name.
export function saveModel(
  name,
  distribution,
  file,
  mapping,
  { covariates, covariateUnits, formula, unit, datasetId, fitOptions, itemLives, readingOnce, onePeriod } = {}
) {
  const form = new FormData();
  if (onePeriod) form.append("one_period", onePeriod);
  if (datasetId) form.append("dataset_id", datasetId);
  if (readingOnce) form.append("reading_once", "true");
  else if (file) form.append("file", file);
  if (itemLives) form.append("item_lives", "true");
  form.append("name", name);
  form.append("distribution", distribution);
  appendMapping(form, mapping);
  if (unit) form.append("unit", unit);
  if (formula) {
    form.append("formula", formula);
  } else if (covariates) {
    for (const col of covariates) form.append("z", col);
    appendCovariateUnits(form, covariates, covariateUnits);
  }
  appendFitOptions(form, fitOptions);
  return withEvent(request("/api/models", { method: "POST", body: form }), "model_save");
}

export function deleteModel(id) {
  return request(`/api/models/${id}`, { method: "DELETE" });
}

// Create a per-demand (Binomial) model. ``source`` is one of
// { batches: [{label, demands, failures}] } (one row = one count) or
// { dataset_id, demands_column, failures_column, batch_column? }; the bounds
// are exact at ``confidence`` (#233).
export function createPerDemandModel(name, source, confidence = 0.9) {
  return withEvent(
    request("/api/models/per-demand", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ name, ...source, confidence: Number(confidence) }),
    }),
    "model_save"
  );
}

// Adjust for conditions (backend/services/model_adjust.py): the model with a known hazard ratio
// (``hazard_ratio``), or with every life ``life_scale`` times as long. ``reason``: where the factor comes
// from, kept on the new model. Without ``save``: B10 and mean life before and after, nothing saved; with it, the new model (its detail).
export function adjustModel(id, { hazardRatio = null, lifeScale = null, name = null, reason = null, save = false } = {}) {
  const req = request(`/api/models/${encodeURIComponent(id)}/adjust`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ hazard_ratio: hazardRatio, life_scale: lifeScale, name: name || null, reason: reason || null, save }),
  });
  return save ? withEvent(req, "model_save") : req;
}

// Create a model from parameters alone (no data): functions & life metrics,
// no probability plot. ``params`` is [{name, value}]; ``extras`` may hold
// gamma/p/f0 for offset/LFP/zero-inflated models.
// evidence: { failures, total_time, terminated: "time" | "failure" }, an exponential's rate as failures in a
// total running time, which gives it exact bounds.
// notes: where the numbers come from ("Supplier's figure: data sheet DS-200"), kept with the model.
export function createModelFromParams(name, distribution, params, { unit, extras, notes, evidence } = {}) {
  return withEvent(
    request("/api/models/from-params", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ name, distribution, params, unit: unit || null, extras: extras || null,
                             ...(notes ? { notes } : {}), ...(evidence ? { evidence } : {}) }),
    }),
    "model_save"
  );
}

// Change a model saved from parameters in place (same id): a typed-in figure put right.
// Rename a saved non-repairable model: { name } (the fit is untouched).
export function renameModel(id, name) {
  return request(`/api/models/${encodeURIComponent(id)}`, {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ name }),
  });
}

// Rename a saved repairable model.
export function renameRecurrentModel(id, name) {
  return request(`/api/recurrent/models/${encodeURIComponent(id)}`, {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ name }),
  });
}

export function updateModelParams(id, { distribution, params, unit } = {}) {
  return request(`/api/models/${encodeURIComponent(id)}/params`, {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ distribution, params, unit: unit || null }),
  });
}

// Refit a saved model in place with an edited spec (same dataset, same id --
// everything referencing the model sees the updated fit).
export function updateModelFit(id, { distribution, mapping, covariates, covariateUnits, formula, unit, fitOptions } = {}) {
  const { c_invert, c_map, u, ...columns } = mapping || {};
  // Covariate units (#265): omitted keeps the model's own.
  const units = covariateUnits === undefined ? undefined : Object.fromEntries(
    (covariates || []).map((c) => [c, String(covariateUnits[c] || "").trim()]).filter(([, u]) => u)
  );
  return request(`/api/models/${id}/fit`, {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      distribution,
      mapping: columns,
      c_invert: !!(columns.c && c_invert),
      c_map: columns.c && c_map && Object.keys(c_map).length ? c_map : null,
      u_col: u || null,
      covariates: covariates || [],
      formula: formula || null,
      unit: unit || null,
      offset: !!fitOptions?.offset,
      mixture: Number(fitOptions?.mixture) > 1 ? Number(fitOptions.mixture) : 0,
      mixture_distribution: fitOptions?.mixture_distribution || null,
      zi: !!fitOptions?.zi,
      lfp: !!fitOptions?.lfp,
      fixed: fitOptions?.fixed && Object.keys(fitOptions.fixed).length ? fitOptions.fixed : null,
      how: fitOptions?.how || null,
      include_mixtures: !!fitOptions?.include_mixtures,
      criterion: fitOptions?.criterion || null,
      frailty_family: fitOptions?.frailty_family || null,
      cox: fitOptions?.cox && Object.values(fitOptions.cox).some(Boolean) ? fitOptions.cox : null,
      ...(units !== undefined ? { covariate_units: units } : {}),
    }),
  });
}
