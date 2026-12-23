import { request } from "./core.js";

// ---- Strategy / decision support ------------------------------------------

// Fit and rank every parametric distribution against a dataset (with the
// non-parametric empirical estimate). ``mapping`` is { x, c, n, xl, xr, tl, tr }.
export function compareTwoModels(a, b, unit) {
  return request("/api/strategy/compare-two", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ a, b, unit: unit || null }),
  });
}

// Compute the cost-optimal preventive-replacement interval for a distribution.
// ``more``: { use_per_year, units } for the saving a year (optional).
export function optimalReplacement(distributionId, params, plannedCost, unplannedCost, unit, extras, more = {}) {
  return request("/api/strategy/optimal-replacement", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      distribution_id: distributionId,
      params,
      planned_cost: plannedCost,
      unplanned_cost: unplannedCost,
      unit: unit || null,
      extras: extras || null,
      use_per_year: more.use_per_year ?? null,
      units: more.units ?? null,
      current_interval: more.current_interval ?? null,
      // From a position (the Explorer's Strategy pane): running hours on the calendar at its duty.
      ...(more.position_id ? { position_id: more.position_id } : {}),
      // A saved model: its fit's covariance gives the best age a 90% interval (strategy_uncertainty.py).
      ...(more.model_id ? { model_id: more.model_id } : {}),
    }),
  });
}

// Replacement over a shutdown calendar (Strategy › Replacement): the long-run
// best rule, or (method "sampling", Pro, with the compute queue) ``{ job }`` to
// poll at getRbdJob. A 402 (code pro_required) means sampling needs Pro.
export function calendarReplacement(body) {
  return request("/api/strategy/calendar-replacement", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
}

// One unit in service on the calendar: replace it now, at the next shut, or later.
export function calendarNext(body) {
  return request("/api/strategy/calendar-next", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
}

// Re-evaluate a fitted model's functions at covariate values. ``path`` comes
// from the result payload (functions.evaluate_path) and differs for unsaved
// (in-memory) vs saved (re-fit) models.
// Optional { xMin, xMax } recompute the curves over a custom x-axis range.
// ``at``: exact times to evaluate at instead of the grid (the Calculator's answer).
function rangeQuery({ xMin, xMax, at } = {}) {
  const q = [];
  if (xMin != null) q.push(`x_min=${xMin}`);
  if (xMax != null) q.push(`x_max=${xMax}`);
  for (const t of at || []) q.push(`at=${encodeURIComponent(t)}`);
  return q.length ? `?${q.join("&")}` : "";
}

export function evaluateAt(path, values, range) {
  return request(path + rangeQuery(range), {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(values),
  });
}

// Confidence bounds of a fitted model's function. ``path`` comes from the
// result payload (functions.confidence_path); params are { on, alpha_ci, bound }.
export function confidenceAt(path, params, range) {
  return request(path + rangeQuery(range), {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(params),
  });
}

// B-lives and MTTF with one-sided lower bounds (#288). ``path`` comes from the
// result payload (functions.life_path); ``body`` is { confidence } or, for the
// time at a reliability, { reliability: [R], confidence, bound }.
export function lifeAt(path, body) {
  return request(path, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
}

// ---- Strategy: failure finding + saved analyses ------------------------------

// Failure-finding interval for a hidden function (protective device).
// ``more``: { test_duration, test_cost, renewed_at_test } (optional).
export function failureFinding(distributionId, params, targetAvailability, unit, extras, more = {}) {
  return request("/api/strategy/failure-finding", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      distribution_id: distributionId,
      params,
      target_availability: targetAvailability,
      unit: unit || null,
      extras: extras || null,
      test_duration: more.test_duration ?? null,
      test_cost: more.test_cost ?? null,
      renewed_at_test: more.renewed_at_test ?? true,
      ...(more.position_id ? { position_id: more.position_id } : {}),
      ...(more.model_id ? { model_id: more.model_id } : {}),
    }),
  });
}

// Plan a reliability demonstration test (units, test time, allowed failures).
export function demonstrationTest(body) {
  return request("/api/strategy/demonstration-test", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
}

// Test planning (SurPyval's test_planning): kind is "sequential", "life",
// "accelerated" or "comparison"; the body is that calculator's inputs.
export function testPlan(kind, body) {
  return request(`/api/test-planning/${encodeURIComponent(kind)}`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
}

// Check a life ("life") or accelerated ("accelerated") test plan by
// simulation (Pro): the result, or {job} to poll with getRbdJob; 402 with
// code "pro_required" when not entitled.
export function simulateTestPlan(kind, inputs, nSim = null) {
  return request("/api/test-planning/simulate", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ kind, inputs, n_sim: nSim }),
  });
}

// Persist a strategy analysis (results recomputed server-side from inputs).
export function saveStrategyAnalysis(name, kind, inputs) {
  return request("/api/strategy/analyses", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ name, kind, inputs }),
  });
}

export function listStrategyAnalyses() {
  return request("/api/strategy/analyses");
}

export function getStrategyAnalysis(id) {
  return request(`/api/strategy/analyses/${id}`);
}

export function renameStrategyAnalysis(id, name) {
  return request(`/api/strategy/analyses/${id}`, {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ name }),
  });
}

export function deleteStrategyAnalysis(id) {
  return request(`/api/strategy/analyses/${id}`, { method: "DELETE" });
}
