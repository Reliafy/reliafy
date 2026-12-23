import { jsonBody, request, withEvent } from "./core.js";


// ---- Degradation & RUL -------------------------------------------------------

export function getDegradationOptions() {
  return request("/api/degradation/options");
}

// A dataset's readings before a fit: { direction: "falls" | "rises" | null, n_readings, n_moving_away,
// moving_away: [{ item, time, value, near_time, near_value }] } for the columns { i, x, y }.
export function getDegradationReadings(datasetId, { i, x, y }, direction = null) {
  const q = new URLSearchParams({ dataset_id: datasetId, i, x, y, ...(direction ? { direction } : {}) });
  return request(`/api/degradation/readings?${q}`);
}

function degradationForm(file, { datasetId, mapping, threshold, path, distribution, populationMethod, unit, measurementUnit, name, y0, leaveOut } = {}) {
  const form = new FormData();
  if (name) form.append("name", name);
  if (datasetId) form.append("dataset_id", datasetId);
  else if (file) form.append("file", file);
  form.append("i", mapping.i);
  form.append("x", mapping.x);
  form.append("y", mapping.y);
  form.append("threshold", threshold);
  if (path) form.append("path", path);
  if (distribution) form.append("distribution", distribution);
  if (populationMethod) form.append("population_method", populationMethod);
  if (unit) form.append("unit", unit);
  if (measurementUnit) form.append("measurement_unit", measurementUnit);
  // A wear process's new part's reading (every item starts there at time 0).
  if (y0 !== undefined && y0 !== null && y0 !== "") form.append("y0", y0);
  // Readings to fit without: [{ item, time, value }].
  if (leaveOut?.length) form.append("leave_out", JSON.stringify(leaveOut));
  return form;
}

// Fit a degradation model for preview (nothing saved; an uploaded CSV is
// stored by the save, so ``dataset_id`` is null for an upload).
export function fitDegradation(file, opts) {
  return request("/api/degradation/fit", { method: "POST", body: degradationForm(file, opts) });
}

// Fit and persist a degradation model.
export function saveDegradationModel(name, file, opts) {
  return withEvent(
    request("/api/degradation/models", {
      method: "POST",
      body: degradationForm(file, { ...opts, name }),
    }),
    "degradation_save"
  );
}

// A wear process typed in from its parameters (no data): { name, process: "gamma" | "wiener",
// params: {alpha, beta} | {mu, sigma}, threshold, y0?, unit?, measurement_unit?, notes? }.
export function createWearProcessFromParams(body) {
  return withEvent(request("/api/degradation/models/from-params", jsonBody("POST", body)), "degradation_save");
}

export function listDegradationModels() {
  return request("/api/degradation/models");
}

export function getDegradationModel(id) {
  return request(`/api/degradation/models/${id}`);
}

// Population reliability curve (sf) with two-stage confidence bounds at a
// chosen confidence level. Refits the live model on demand.
export function degradationReliability(id, confidence) {
  return request(`/api/degradation/models/${id}/reliability?confidence=${confidence}`);
}

// The chance each fitted item has reached the threshold by ``by`` (the model's unit), and that any has.
export function degradationReachedBy(id, by) {
  return request(`/api/degradation/models/${id}/reached?by=${encodeURIComponent(by)}`);
}

// The failure-time distribution the path model induces (Lu-Meeker, #63):
// its curve, mean and median; ``body`` may ask { times: [t] } for the
// reliability at each and { reliability: [R] } for the time each is reached.
export function degradationInducedLife(id, body = {}) {
  return request(`/api/degradation/models/${id}/induced-life`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
}

export function renameDegradationModel(id, name) {
  return request(`/api/degradation/models/${id}`, {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ name }),
  });
}

// The day the model's times count from ("" for none): its times are then dates too.
export function setDegradationTimeZero(id, day) {
  return request(`/api/degradation/models/${id}`, {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ time_zero: day }),
  });
}

export function deleteDegradationModel(id) {
  return request(`/api/degradation/models/${id}`, { method: "DELETE" });
}

// Tracked items: register an asset against a degradation model, append
// measurements over time, and read back its threshold-crossing prediction.
export function createTrackedItem(modelId, { name, measurements, meta, fleetId } = {}) {
  return request(`/api/degradation/models/${modelId}/items`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ fleet_id: fleetId || null, name, measurements, meta: meta || {} }),
  });
}

// Track every item the model was fitted to that the fleet doesn't hold yet, with its readings: { added }.
export function trackFittedItems(modelId, fleetId) {
  return request(`/api/degradation/models/${modelId}/items/from-readings`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ fleet_id: fleetId }),
  });
}

export function listTrackedItems(modelId) {
  return request(`/api/degradation/models/${modelId}/items`);
}

export function addTrackedMeasurement(modelId, itemId, t, y) {
  return request(`/api/degradation/models/${modelId}/items/${itemId}/measurements`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ t, y }),
  });
}

export function deleteTrackedItem(modelId, itemId) {
  return request(`/api/degradation/models/${modelId}/items/${itemId}`, { method: "DELETE" });
}

// Recompute one item's crossing prediction at a chosen confidence (view-only).
export function getItemPrediction(modelId, itemId, confidence) {
  return request(`/api/degradation/models/${modelId}/items/${itemId}/prediction?confidence=${confidence}`);
}

// ---- time to the limit (a watched band's trend, fitted with a degradation process) ----

export function getTimeToLimit(pointId, { process = "wiener", limit, since, confidence } = {}) {
  const q = new URLSearchParams({ process });
  if (limit !== undefined && limit !== null && limit !== "") q.set("limit", String(limit));
  if (since) q.set("since", since);
  if (confidence) q.set("confidence", String(confidence));
  return request(`/api/maintenance/signals/bands/${pointId}/time-to-limit?${q}`);
}
// The band's readings as rows of unit, age_days, value (and the same as CSV): a copy, never a link.
export function getBandDegradationSeries(pointId, { since, unitName } = {}) {
  const q = new URLSearchParams();
  if (since) q.set("since", since);
  if (unitName) q.set("unit_name", unitName);
  return request(`/api/maintenance/signals/bands/${pointId}/degradation-series?${q}`);
}
