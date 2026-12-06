// Thin wrappers around the backend endpoints.
import { LOCAL_AUTH, loadAuth } from "./firebase.js";
import { csrfHeaders } from "./localAuth.js";
import { BUILD_HEADER, noteServerBuild } from "./buildCheck.js";
import { trackEvent } from "./telemetry.js";
import { mappingFields } from "./lifeData.js";
import { altFields } from "./altGuess.js";
import { recurrentFields } from "./recurrentMapping.js";

// SSE streaming (the metered assistant) is served straight from Cloud Run to
// bypass Firebase Hosting's CDN, which buffers Server-Sent Events. Cross-origin
// to the run.app host (allowed via backend CORS). Same-origin everywhere the CDN
// isn't in front: self-host (auth disabled) and local dev (no VITE_STREAM_ORIGIN).
const STREAM_ORIGIN =
  import.meta.env.VITE_AUTH_DISABLED === "true" || String(import.meta.env.VITE_AUTH_MODE || "").toLowerCase() === "local"
    ? ""
    : (import.meta.env.VITE_STREAM_ORIGIN || "").replace(/\/+$/, "");

// Activation milestones: fire a product event when the promise resolves.
// These are the funnel steps between "signed up" and "getting value" —
// visible in the first-party traffic reports so acquisition posts can be judged on
// activation, not just signups.
function withEvent(promise, name) {
  return promise.then((result) => {
    trackEvent(name);
    return result;
  });
}

// The signed-in Firebase user, or null (signed out, or auth disabled for local
// dev). The SDK is loaded on demand; by the time a request runs it's normally
// already in memory (AuthProvider loads it on mount).
async function currentUser() {
  const mod = await loadAuth().catch(() => null);
  return mod?.auth?.currentUser || null;
}

// Attach the current user's Firebase ID token (auto-refreshed by the SDK) to
// every request.
async function authHeaders(forceRefresh = false) {
  // Local accounts: the session cookie goes by itself; changes carry its CSRF token.
  if (LOCAL_AUTH) return csrfHeaders();
  const token = await (await currentUser())?.getIdToken(forceRefresh);
  return token ? { Authorization: `Bearer ${token}` } : {};
}

// Active workspace ("personal" or a team id). Sent on every request so the
// backend scopes reads/writes to the right principal.
const WORKSPACE_KEY = "reliafy.workspace";
// localStorage is absent during SSG prerendering (Node) — default to personal.
const _storage = typeof localStorage === "undefined" ? null : localStorage;
let workspaceId = _storage?.getItem(WORKSPACE_KEY) || "personal";

export function getWorkspace() {
  return workspaceId;
}

export function setWorkspace(id) {
  workspaceId = id || "personal";
  _storage?.setItem(WORKSPACE_KEY, workspaceId);
}

function workspaceHeaders() {
  return workspaceId && workspaceId !== "personal"
    ? { "X-Workspace-Id": workspaceId }
    : {};
}

// Tell the build check which build answered (the server's X-Reliafy-Build header).
function noted(res) {
  try {
    noteServerBuild(res.headers?.get(BUILD_HEADER));
  } catch {
    /* never let the check break a request */
  }
  return res;
}

// fetch() with the auth + workspace headers and the same retry/self-heal as
// every JSON call; resolves to the raw Response (for non-JSON downloads).
async function authedFetch(url, opts = {}) {
  const send = async (forceRefresh) => {
    const headers = {
      ...(opts.headers || {}),
      ...workspaceHeaders(),
      ...(await authHeaders(forceRefresh)),
    };
    return noted(await fetch(url, { ...opts, headers }));
  };
  let res = await send(false);
  // On a 401, the token may have just expired/been revoked — refresh once and
  // retry before giving up.
  if (res.status === 401 && (await currentUser())) {
    res = await send(true);
  }
  // A 403 on the workspace header means the stored team no longer exists (or
  // we were removed). Self-heal: fall back to the personal workspace and
  // retry once instead of stranding every page on an error.
  if (res.status === 403 && workspaceId !== "personal") {
    const probe = await res.clone().json().catch(() => ({}));
    if (String(probe.detail || "").includes("not a member")) {
      setWorkspace("personal");
      res = await send(false);
    }
  }
  return res;
}

async function request(url, opts = {}) {
  return readJson(await authedFetch(url, opts));
}

// Share-link endpoints that need no account: a plain fetch, with no auth
// headers and no refresh-and-retry on a 401 (which there means "password
// needed", and on an unlock would spend a second attempt).
async function publicRequest(url, opts = {}) {
  return readJson(noted(await fetch(url, opts)));
}

async function readJson(res) {
  const data = await res.json().catch(() => ({}));
  if (!res.ok) {
    const err = new Error(
      data.detail || (res.status === 401 ? "Not authenticated" : `Request failed (${res.status})`)
    );
    err.status = res.status;
    if (data.code) err.code = data.code;
    err.data = data;
    throw err;
  }
  return data;
}

// The app frame's settings in one request (GET /api/me/bootstrap: the profile,
// roles, time zone, currency, teams, invites, extension pages and Maintenance
// access), read once a session. `shellRead(part, read)` answers a part from it
// the first time the frame asks, and from the part's own route (`read`) every
// time after (a refresh after a change, a workspace switch) or when the
// bootstrap couldn't give it. resetBootstrap: on sign-in, sign-out or a new user.
let bootstrap = null;
const bootstrapUsed = new Set();
export function resetBootstrap() {
  bootstrap = null;
  bootstrapUsed.clear();
  maintenanceAccess = null;
}
export function shellRead(part, read) {
  if (bootstrapUsed.has(part)) return read();
  bootstrapUsed.add(part);
  if (!bootstrap) bootstrap = request("/api/me/bootstrap").catch(() => null);
  return bootstrap.then((b) => (b?.parts && part in b.parts ? b.parts[part] : read()));
}

// The signed-in user's profile (also upserts it on the backend).
export function getMe() {
  return request("/api/me");
}

// The personal workspace's time zone: { time_zone } (an IANA name, or null: UTC).
export function getMyTimeZone() {
  return request("/api/me/time-zone");
}

export function setMyTimeZone(timeZone) {
  return request("/api/me/time-zone", {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ time_zone: timeZone || null }),
  });
}

// What the user does: { roles: [...], offer }. No roles: everything shown;
// `offer`: ask, once (new users).
export function getMyRoles() {
  return request("/api/me/roles");
}

export function setMyRoles(roles) {
  return request("/api/me/roles", {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ roles }),
  });
}

export function dismissRolesOffer() {
  return request("/api/me/roles/dismiss", { method: "POST" });
}

// The personal workspace's currency symbol: { currency_symbol } ("$" unless set).
export function getMyCurrency() {
  return request("/api/me/currency");
}

export function setMyCurrency(symbol) {
  return request("/api/me/currency", {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ currency_symbol: symbol || null }),
  });
}

// Deployment capabilities (public, no auth): { auth, ai, billing }.
export function getAppConfig() {
  return request("/api/config");
}

// List the distributions the backend can fit.
export function getDistributions() {
  return request("/api/distributions");
}

// Upload a CSV and get back its columns + a preview of the first rows.
// The response's ``header_guess`` is 0 when the first row is all numbers
// (data, not names): the fit wizard adds a header first (#434).
export function getColumns(file) {
  const form = new FormData();
  form.append("file", file);
  return request("/api/columns", { method: "POST", body: form });
}


// How a mapping reads the rows, before a fit: { failed, running, left,
// interval, total, notes }, counted as the fit will count them. For
// inspection data (earliest and latest times), which can't be counted from
// the columns' values alone.
export function getDataReading(file, mapping, datasetId = null) {
  const form = new FormData();
  if (datasetId) form.append("dataset_id", datasetId);
  else if (file) form.append("file", file);
  const { x, c, n, xl, xr, tl, tr, c_invert, c_map } = mapping || {};
  appendMapping(form, { x, c, n, xl, xr, tl, tr, c_invert, c_map });
  return request("/api/data-reading", { method: "POST", body: form });
}

// Advanced fit options shared by fit + save: offset (3-parameter), zero
// inflation, limited failure population, fixed parameter values, and a mixture
// component count (mutually exclusive with the rest — see normalize_options),
// the fit method, Best fit's "consider two-mode mixtures" (#236) and Cox PH's
// tie method, strata and cluster columns (#61).
function appendFitOptions(form, { offset, zi, lfp, fixed, mixture, mixture_distribution, how,
                                  include_mixtures, criterion, frailty_family, cox, heuristic, rr, correlated } = {}) {
  if (offset) form.append("offset", "true");
  if (zi) form.append("zi", "true");
  if (lfp) form.append("lfp", "true");
  if (fixed && Object.keys(fixed).length) form.append("fixed", JSON.stringify(fixed));
  if (Number(mixture) > 1) form.append("mixture", String(Number(mixture)));
  if (mixture_distribution) form.append("mixture_distribution", mixture_distribution);
  if (how) form.append("how", how);
  // A probability-plot fit's plotting position and regression direction (only with how = MPP).
  if (how === "MPP" && heuristic) form.append("heuristic", heuristic);
  if (how === "MPP" && rr) form.append("rr", rr);
  if (include_mixtures) form.append("include_mixtures", "true");
  if (criterion) form.append("criterion", criterion);
  if (frailty_family) form.append("frailty_family", frailty_family);
  // Correlated lives: the other lives' columns, each life's distribution and the copula.
  if (correlated) form.append("correlated", JSON.stringify(correlated));
  const coxSet = cox && Object.fromEntries(Object.entries(cox).filter(([, v]) => v));
  if (coxSet && Object.keys(coxSet).length) form.append("cox", JSON.stringify(coxSet));
}

// Column mapping -> form fields. ``mapping`` is { x, c, n, xl, xr, tl, tr }
// -> column name or "", plus the boolean ``c_invert`` (the c column uses
// 1 = failed and must be flipped), sent as "1"/"0" whenever c is mapped, and
// ``c_map`` ({"Failed": 0, "Running": 1}: a status column of words), sent as
// JSON when it has entries (#291).
function appendMapping(form, mapping) {
  for (const [field, value] of mappingFields(mapping)) form.append(field, value);
}

// Fit a model: distribution id, a data source (an uploaded `file` or a saved
// `datasetId`), a column mapping (see appendMapping), and optional covariates
// (array of column names) or a formula string for proportional-hazards models.
// Optional covariate units (#265): {column: unit}, sent as JSON with only the
// ticked covariates that have one.
function appendCovariateUnits(form, covariates, units) {
  const picked = Object.fromEntries(
    (covariates || []).map((c) => [c, String((units || {})[c] || "").trim()]).filter(([, u]) => u)
  );
  if (Object.keys(picked).length) form.append("covariate_units", JSON.stringify(picked));
}

// The zero-failure bound (no unit has failed): lower bounds on life for an assumed Weibull shape.
export function zeroFailureBound(file, mapping, { datasetId, shape = 1, confidence = 0.9, mission = null, unit } = {}) {
  const form = new FormData();
  if (datasetId) form.append("dataset_id", datasetId);
  else if (file) form.append("file", file);
  const { x, c, n, c_invert, c_map } = mapping || {};
  appendMapping(form, { x, c, n, c_invert, c_map });
  form.append("shape", String(shape));
  form.append("confidence", String(confidence));
  if (mission != null) form.append("mission", String(mission));
  if (unit) form.append("unit", unit);
  return request("/api/zero-failure", { method: "POST", body: form });
}

export function fitModel(distribution, file, mapping, { covariates, covariateUnits, formula, unit, datasetId, fitOptions, itemLives } = {}) {
  const form = new FormData();
  if (datasetId) form.append("dataset_id", datasetId);
  else if (file) form.append("file", file);
  appendMapping(form, mapping);
  if (unit) form.append("unit", unit);
  if (formula) {
    form.append("formula", formula);
  } else if (covariates) {
    for (const col of covariates) form.append("z", col);
    appendCovariateUnits(form, covariates, covariateUnits);
  }
  appendFitOptions(form, fitOptions);
  if (itemLives) form.append("item_lives", "true");
  return withEvent(
    request(`/api/fit/${distribution}`, { method: "POST", body: form }),
    "model_fit"
  );
}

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

// Persist a fit. Same form fields as fitModel, plus a name.
export function saveModel(
  name,
  distribution,
  file,
  mapping,
  { covariates, covariateUnits, formula, unit, datasetId, fitOptions, itemLives } = {}
) {
  const form = new FormData();
  if (datasetId) form.append("dataset_id", datasetId);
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
// (``hazard_ratio``), or the ratio that makes it last ``life_scale`` times as long. Without ``save``:
// B10 and mean life before and after, nothing saved; with it, the new model (its detail).
export function adjustModel(id, { hazardRatio = null, lifeScale = null, name = null, save = false } = {}) {
  const req = request(`/api/models/${encodeURIComponent(id)}/adjust`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ hazard_ratio: hazardRatio, life_scale: lifeScale, name: name || null, save }),
  });
  return save ? withEvent(req, "model_save") : req;
}

// Create a model from parameters alone (no data): functions & life metrics,
// no probability plot. ``params`` is [{name, value}]; ``extras`` may hold
// gamma/p/f0 for offset/LFP/zero-inflated models.
// notes: where the numbers come from ("Supplier's figure: data sheet DS-200"), kept with the model.
export function createModelFromParams(name, distribution, params, { unit, extras, notes } = {}) {
  return withEvent(
    request("/api/models/from-params", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ name, distribution, params, unit: unit || null, extras: extras || null,
                             ...(notes ? { notes } : {}) }),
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

// ---- Datasets --------------------------------------------------------------

export function listDatasets() {
  return request("/api/datasets");
}

export function getDataset(id) {
  return request(`/api/datasets/${id}`);
}

// A window of a dataset's rows (the dataset page's "Show all rows"): ``limit``
// rows from ``offset`` (0-based), with the table's columns and row count.
export function getDatasetRows(id, { part = "life", offset = 0, limit = 200 } = {}) {
  const q = new URLSearchParams({ offset: String(offset), limit: String(limit) });
  if (part === "measurements") q.set("part", "measurements");
  return request(`/api/datasets/${encodeURIComponent(id)}/rows?${q}`);
}

// Split a dataset by a column and compare the groups (log-rank, RMST, Gray's).
// ``body`` = { time_column, group_column, censor_column?, count_column?,
// cause_column?, c_invert?, groups?, reference?, tau?, unit? }.
export function compareGroups(datasetId, body) {
  return request(`/api/datasets/${datasetId}/compare-groups`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
}

// Upload a CSV as a standalone dataset. The same rows under the same name and reading come back as
// the saved dataset (``reused``); otherwise a new one is made (``same_rows_as`` names a look-alike).
// An Excel workbook works too: ``excel`` = { sheet, headerRow } picks the
// sheet and header row (headerRow 0 = none), converted to CSV server-side.
// ``noHeader``: true / false says whether the first row is data; null lets
// the server guess (a first row of only numbers is data, #434).
// ``reading``: how its columns are read for modelling (datasetReading.js),
// kept with the dataset.
// ``libraryId``: also add the dataset to that library of yours as a snapshot (all or nothing; the
// answer's ``library`` says what was added).
export function uploadDataset(file, name, noHeader = null, excel = null, reading = null, libraryId = null) {
  const form = new FormData();
  form.append("file", file);
  if (name) form.append("name", name);
  if (reading) form.append("reading", JSON.stringify(reading));
  if (libraryId) form.append("library_id", libraryId);
  if (noHeader != null) form.append("no_header", noHeader ? "true" : "false");
  if (excel?.sheet) form.append("sheet", excel.sheet);
  if (excel && excel.headerRow != null) form.append("header_row", String(excel.headerRow));
  return withEvent(request("/api/datasets", { method: "POST", body: form }), "dataset_upload");
}

// One sheet saved as several datasets, split by ``datasetCol`` (one per
// value, named by it; "<value> – <source>" when the name is taken): the Data
// section's upload. ``noHeader`` as for uploadDataset; an Excel sheet comes
// already converted to CSV. Answers { datasets: [{ id, name, n_rows, reused? }],
// left_out }.
export function uploadSplitDatasets(file, source, datasetCol, noHeader = false, reading = null, libraryId = null) {
  const form = new FormData();
  form.append("file", file);
  if (reading) form.append("reading", JSON.stringify(reading));
  if (libraryId) form.append("library_id", libraryId);
  if (source) form.append("name", source);
  form.append("no_header", noHeader ? "true" : "false");
  form.append("dataset_col", datasetCol);
  return withEvent(request("/api/datasets", { method: "POST", body: form }), "dataset_upload");
}

// ---- Excel workbooks (.xlsx) -------------------------------------------------
// Parsed server-side; the frontend picks a sheet + header row, then either
// maps columns (RCM, RBD) or converts the sheet to CSV (life data).

export const SPREADSHEET_ACCEPT = ".xlsx,.xlsm,application/vnd.openxmlformats-officedocument.spreadsheetml.sheet";
// Also catches formats the server refuses with a "save it as .xlsx" message.
export const isSpreadsheetFile = (file) => /\.(xlsx|xlsm|xltx|xltm|xls|xlsb|ods)$/i.test(file?.name || "");

function excelForm(file, sheet, headerRow, extra = {}) {
  const form = new FormData();
  form.append("file", file);
  if (sheet) form.append("sheet", sheet);
  if (headerRow != null && headerRow !== "") form.append("header_row", String(headerRow));
  for (const [k, v] of Object.entries(extra)) {
    if (v != null && v !== "") form.append(k, typeof v === "string" ? v : JSON.stringify(v));
  }
  return form;
}

// Sheets, a preview of each, and the guessed header row.
export function inspectExcel(file) {
  return request("/api/excel/inspect", { method: "POST", body: excelForm(file) });
}

// One sheet's columns + first rows; with ``target`` ("rcm", "rbd_blocks",
// "rbd_connections") also that importer's fields and a guessed mapping.
export function excelTable(file, sheet, headerRow, target) {
  return request("/api/excel/table", {
    method: "POST",
    body: excelForm(file, sheet, headerRow, { target }),
  });
}

// One sheet as a CSV File, ready for any CSV upload path.
export async function excelToCsvFile(file, sheet, headerRow) {
  const res = await authedFetch("/api/excel/csv", {
    method: "POST",
    body: excelForm(file, sheet, headerRow),
  });
  if (!res.ok) {
    const data = await res.json().catch(() => ({}));
    throw new Error(data.detail || `Couldn't read the workbook (${res.status})`);
  }
  const text = await res.text();
  const stem = (file.name || "workbook").replace(/\.[^.]+$/, "");
  return new File([text], `${stem}${sheet ? ` - ${sheet}` : ""}.csv`, { type: "text/csv" });
}

// Create a dataset from pasted tabular text (CSV or TSV; delimiter sniffed
// server-side). Used by the paste-data form and the assistant. ``noHeader``
// as for uploadDataset (null: guessed).
export function pasteDataset(name, content, noHeader = null, reading = null, libraryId = null) {
  return withEvent(
    request("/api/datasets/paste", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        name: name || "", content: content || "",
        ...(noHeader != null ? { no_header: !!noHeader } : {}),
        ...(reading ? { reading } : {}),
        ...(libraryId ? { library_id: libraryId } : {}),
      }),
    }),
    "dataset_upload"
  );
}

// New dataset's "Type it in": what typed text (SurPyval's notation, "120, 310,
// [400, 450], 1000+") says and the columns it would be saved with. Saves
// nothing; a 422's err.data.where says where the reading stopped.
// ``lifetimes``: also the Lifetimes view's payload for the unsaved data.
export function readNotation(text, unit = null, { signal, lifetimes = false } = {}) {
  return request("/api/datasets/notation/read", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ text: text || "", ...(unit ? { unit } : {}), ...(lifetimes ? { lifetimes: true } : {}) }),
    signal,
  });
}

// Save typed text as a dataset: the CSV the same data would be, with its reading.
export function createNotationDataset(name, text, unit, libraryId = null) {
  return withEvent(
    request("/api/datasets/notation", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ name: name || "", text: text || "", unit: unit || "",
                             ...(libraryId ? { library_id: libraryId } : {}) }),
    }),
    "dataset_upload"
  );
}

// New dataset's "Warranty table": what a pasted shipment-by-return-period table (a Nevada chart) reads as,
// and the life data it would be saved as. Saves nothing; a table that can't be read answers { error }.
// ``layout``: "warranty" (the columns calendar periods, the staircase) or "warranty_age" (periods in service).
export function readWarrantyTable(text, unit = null, layout = "warranty", { signal } = {}) {
  return request("/api/datasets/warranty/read", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ text: text || "", layout, ...(unit ? { unit } : {}) }),
    signal,
  });
}

// Save a warranty table as a Non-repairable dataset (its life data, with its reading).
export function createWarrantyDataset(name, text, unit, layout = "warranty", libraryId = null) {
  return withEvent(
    request("/api/datasets/warranty", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ name: name || "", text: text || "", unit: unit || "", layout,
                             ...(libraryId ? { library_id: libraryId } : {}) }),
    }),
    "dataset_upload"
  );
}

// The dataset page's "Show as text": { text, kind, n_rows, unit } (up to 200 rows).
export function getDatasetNotation(id) {
  return request(`/api/datasets/${id}/notation`);
}

// The columns a new dataset would have (exactly as uploadDataset /
// pasteDataset with the same fields would store them), their facts and the
// server's guessed reading: New dataset's reading screen. Saves nothing.
export function previewDataset(file, noHeader = null, excel = null) {
  const form = new FormData();
  form.append("file", file);
  if (noHeader != null) form.append("no_header", noHeader ? "true" : "false");
  if (excel?.sheet) form.append("sheet", excel.sheet);
  if (excel && excel.headerRow != null) form.append("header_row", String(excel.headerRow));
  return request("/api/datasets/preview", { method: "POST", body: form });
}

export function previewPastedDataset(content, noHeader = null) {
  return request("/api/datasets/preview-paste", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ content: content || "", ...(noHeader != null ? { no_header: !!noHeader } : {}) }),
  });
}

// Keep a new reading for a dataset (Change on a fit, or confirming a guessed
// one): later fits use it; models already made keep their own. Answers the
// dataset's detail.
// Only the reading of a dataset's measurements part ({ i, x, m, unit, m_unit }).
export function setDatasetMeasurementsReading(id, measurements) {
  return request(`/api/datasets/${id}/reading`, {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ measurements }),
  });
}

export function setDatasetReading(id, reading) {
  return request(`/api/datasets/${id}/reading`, {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ reading }),
  });
}

// A dataset's lifetimes (the dataset page's Lifetimes view): one line per
// unit, read with its saved reading, or with ``reading`` (a draft being
// changed; nothing is kept).
export function getDatasetLifetimes(id, reading = null) {
  if (!reading) return request(`/api/datasets/${id}/lifetimes`);
  return request(`/api/datasets/${id}/lifetimes`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ reading }),
  });
}

export function deleteDataset(id) {
  return request(`/api/datasets/${id}`, { method: "DELETE" });
}

// ---- A dataset's parts: its measurements (readings on its units at ages),
// or life data for a dataset of readings alone. ``part`` is "measurements"
// or "life". Files and pastes take the same options as a new dataset. The
// answer is the dataset's detail (with ``measurements``).
export function uploadDatasetPart(id, part, file, noHeader = null, excel = null) {
  const form = new FormData();
  form.append("file", file);
  if (noHeader != null) form.append("no_header", noHeader ? "true" : "false");
  if (excel?.sheet) form.append("sheet", excel.sheet);
  if (excel && excel.headerRow != null) form.append("header_row", String(excel.headerRow));
  return withEvent(request(`/api/datasets/${id}/${part}`, { method: "PUT", body: form }), "dataset_upload");
}

export function pasteDatasetPart(id, part, content, noHeader = null) {
  return withEvent(
    request(`/api/datasets/${id}/${part}/paste`, {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ content: content || "", ...(noHeader != null ? { no_header: !!noHeader } : {}) }),
    }),
    "dataset_upload"
  );
}

export function removeMeasurements(id) {
  return request(`/api/datasets/${id}/measurements`, { method: "DELETE" });
}

// Split one table of life data and readings into the dataset's two parts
// (the server's plan, ``profile.split``, with any overrides in ``plan``).
export function splitDataset(id, plan = {}) {
  return request(`/api/datasets/${id}/split`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(plan || {}),
  });
}

export function renameDataset(id, name) {
  return request(`/api/datasets/${id}`, {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ name }),
  });
}

// ---- Saved RBDs ------------------------------------------------------------

export function listRbds() {
  return request("/api/rbds");
}

export function getRbd(id) {
  return request(`/api/rbds/${id}`);
}

// ``auto``: the builder's autosave, which saves after each change: not counted as a save event.
// ``keepalive``: the save goes on after the page is gone (leaving with a save waiting).
// ``calc`` ({ evaluate_at, band }): the builder's last calculation at a typed time, kept with the
// diagram as the time its shared page and report sections read it at.
export function saveRbd(name, graph, id, expectedUpdatedAt, { auto = false, keepalive = false, calc = null } = {}) {
  const saving = request("/api/rbds", {
    method: "POST",
    ...(keepalive ? { keepalive: true } : {}),
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      name, graph, id: id || null, expected_updated_at: expectedUpdatedAt || null, ...(calc ? { calc } : {}),
    }),
  });
  return auto ? saving : withEvent(saving, "rbd_save");
}

// Parse another tool's diagram file (BlockSim, Open-PSA, Galileo, RePyability JSON, Excel) into
// builder graphs. Nothing is saved: the builder opens the chosen one unsaved.
// ``mapping`` (Excel only) names the sheets/columns when the workbook doesn't
// follow the template — the server answers code "excel_mapping" when needed.
export function importRbdFile(file, mapping) {
  const form = new FormData();
  form.append("file", file);
  if (mapping) form.append("mapping", JSON.stringify(mapping));
  return withEvent(request("/api/rbds/import", { method: "POST", body: form }), "rbd_import");
}

// The Excel template for RBD import (README + Blocks + Connections example).
export function downloadRbdTemplate() {
  return downloadFile("/api/rbds/import/template.xlsx", "reliafy-rbd-template.xlsx");
}

export function renameRbd(id, name) {
  return request(`/api/rbds/${id}`, {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ name }),
  });
}

export function deleteRbd(id) {
  return request(`/api/rbds/${id}`, { method: "DELETE" });
}

// A copy of a saved diagram (#290), saved under ``name``: the list row's
// Duplicate. Plan limits apply as for any save.
export async function duplicateRbd(id, name) {
  const full = await getRbd(id);
  return saveRbd(name, full.graph, null, null);
}

// A block's model from its mean (#299): ``{distribution_id, mean, given}``
// (given: the shape or spread, by SurPyval name) or ``{distribution_id,
// params}``; returns {params, mean, median} — SurPyval's.
export function rbdBlockModel(body) {
  return request("/api/rbd-blocks/model", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
}

// Which distributions take a mean, and what else each needs (cached).
let meanForms = null;
export function rbdMeanForms() {
  if (!meanForms) {
    meanForms = request("/api/rbd-blocks/mean-forms").then((d) => d.forms).catch((e) => {
      meanForms = null;
      throw e;
    });
  }
  return meanForms;
}

// ---- Billing & AI credits --------------------------------------------------

// Plan/credit status + caps/usage + available packs.
export function getBilling() {
  return request("/api/billing");
}

// Start a Stripe Checkout for a one-time credit pack; returns { url }.
export function buyCredits(packId) {
  return request("/api/billing/checkout", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ pack_id: packId }),
  });
}

// Start a Stripe Checkout for the Pro subscription; returns { url }.
export function subscribePro() {
  return subscribe("pro");
}

// A grandfathered subscriber to the retired Agent plan moving to Pro is
// switched on their existing subscription server-side; { url } is then just
// the billing page.
function subscribe(plan) {
  return request("/api/billing/subscribe", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ plan }),
  });
}

// Open the Stripe billing portal; returns { url }.
export function billingPortal() {
  return request("/api/billing/portal", { method: "POST" });
}

// ---- Assistant (server-side, metered) --------------------------------------

// Whether the AI is configured, which provider, and the current credit balance.
export function getAssistantInfo() {
  return request("/api/assistant/info");
}

// Advance the assistant one provider round-trip. Only the message history is
// sent — the server owns the system prompt and the tool definitions. Returns
// the native assistant message, token usage, the metered cost, and the new
// credit balance.
export function assistantStep(messages) {
  return request("/api/assistant/step", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ messages }),
  });
}

// Streaming variant of assistantStep. `onDelta(text)` fires for each chunk of
// assistant text as it's written; resolves to the final payload
// ({ message, stop_reason, usage, credit_cents, ... }) — identical to what
// assistantStep returns — so the caller can continue the tool loop. Throws on a
// non-2xx response (credit/availability errors) or a mid-stream provider error.
export async function assistantStepStream(messages, { onDelta, signal } = {}) {
  const headers = {
    "Content-Type": "application/json",
    ...workspaceHeaders(),
    ...(await authHeaders()),
  };
  const res = await fetch(STREAM_ORIGIN + "/api/assistant/stream", {
    method: "POST",
    headers,
    body: JSON.stringify({ messages }),
    signal,
  });
  if (!res.ok) {
    let detail = `Request failed (${res.status})`;
    let code;
    try { const j = await res.json(); detail = j.detail || detail; code = j.code; } catch { /* non-JSON */ }
    const err = new Error(detail); err.status = res.status; err.code = code;
    throw err;
  }
  const reader = res.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  let final = null;
  for (;;) {
    const { value, done } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });
    let sep;
    while ((sep = buffer.indexOf("\n\n")) !== -1) {
      const frame = buffer.slice(0, sep);
      buffer = buffer.slice(sep + 2);
      const line = frame.split("\n").find((l) => l.startsWith("data:"));
      if (!line) continue;
      let ev;
      try { ev = JSON.parse(line.slice(5).trim()); } catch { continue; }
      if (ev.type === "delta") onDelta?.(ev.text);
      else if (ev.type === "final") final = ev;
      else if (ev.type === "error") { const e = new Error(ev.detail || "Assistant error"); e.code = ev.code; throw e; }
    }
  }
  if (!final) throw new Error("The assistant stream ended without a result.");
  return final;
}

// ---- Reliability Agent (Anthropic Managed Agents) --------------------------
// Separate from the assistant above, with its own metering; runs Python (with
// surpyval) in Anthropic's managed sandbox and streams its work back.
export function listAgentSessions() {
  return request("/api/reliability-agent/sessions");
}

export function getAgentSession(id) {
  return request(`/api/reliability-agent/sessions/${id}`);
}

export function reliabilityAgentInfo() {
  return request("/api/reliability-agent/info");
}

// Upload a CSV into the agent's sandbox; returns { file_id, filename }.
export function reliabilityAgentUpload(file) {
  const form = new FormData();
  form.append("file", file);
  return request("/api/reliability-agent/upload", { method: "POST", body: form });
}

// Run one agent turn, streaming Server-Sent Events. `onEvent(ev)` is called for
// each parsed event (text / tool_use / tool_result / image / status / error /
// done). Pass `sessionId` to continue an existing conversation (the `done`
// event carries the session_id to reuse). Resolves when the stream ends.
export async function reliabilityAgentStream(message, { fileId, sessionId, approved, onEvent, signal } = {}) {
  const headers = {
    "Content-Type": "application/json",
    ...workspaceHeaders(),
    ...(await authHeaders()),
  };
  const res = await fetch("/api/reliability-agent/run", {
    method: "POST",
    headers,
    body: JSON.stringify({ message, file_id: fileId || null, session_id: sessionId || null, approved: !!approved }),
    signal,
  });
  if (!res.ok) {
    let detail = `Request failed (${res.status})`;
    try { detail = (await res.json()).detail || detail; } catch { /* non-JSON */ }
    throw new Error(detail);
  }
  const reader = res.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  for (;;) {
    const { value, done } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });
    // SSE frames are separated by a blank line.
    let sep;
    while ((sep = buffer.indexOf("\n\n")) !== -1) {
      const frame = buffer.slice(0, sep);
      buffer = buffer.slice(sep + 2);
      const line = frame.split("\n").find((l) => l.startsWith("data:"));
      if (!line) continue;
      try { onEvent?.(JSON.parse(line.slice(5).trim())); } catch { /* skip */ }
    }
  }
}

// Analyse an (unsaved) RBD graph with RePyability: returns the system
// reliability over time, per-node reliability, MTTF, importances, and the
// minimal path/cut sets. ``tMax`` sets the upper limit of the time axis;
// ``covariates`` maps node id -> covariate values for proportional-hazards
// nodes; ``conditionalAge`` conditions the curves on having survived to that
// age (conditional survival).
//
// Repairable graphs run the availability simulation, a paid feature: pass
// ``rbdId`` (the saved diagram being edited) so a saved result can be served
// and stored, and ``force`` to re-run even when one matches. A user without
// the entitlement gets a 402 with ``code: "pro_required"`` unless a saved
// result matches; results carry ``cached`` and ``computed_at``.
// `band` ({ level }) adds a confidence band from the fitted blocks' uncertainty.
// Repairable diagrams (#154/#155): ``simulate`` false gets the exact figures
// (free) without running the paid simulation, true asks for it;
// ``currentState`` ({nodeId: {down: true, since} | {age}}) starts the figures
// from now; ``exact`` computes the figures over time of a large diagram;
// ``quick`` asks for a free, time-capped simulation (users without Pro, #147).
// With the compute queue (#146) the simulation may come back as a job: a 202
// with the exact figures and ``job: {job_id, status, queue_position}`` to poll
// with getRbdJob, whose ``result`` (when done) is the whole payload.
// Non-repairable (#173): ``currentState`` ({nodeId: {failed: true} | {age}})
// analyses the diagram as of now; ``targetReliability`` (e.g. 0.9) adds the
// design life, the time the system reliability falls to it. ``firstFailure`` (repairable): the
// reliability instead, the time to the first system failure, in the non-repairable result's shape.
export function analyzeRbd(
  graph, tMax, covariates, conditionalAge,
  { rbdId = null, force = false, band = null, simulate = null, currentState = null, exact = false,
    targetReliability = null, quick = false, runToken = null, evaluateAt = null, times = null, firstFailure = false } = {}
) {
  return request("/api/rbds/analyze", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      graph,
      t_max: tMax ?? null,
      covariates: covariates || {},
      conditional_age: conditionalAge ?? null,
      rbd_id: rbdId || null,
      force: !!force,
      ...(band ? { band } : {}),
      ...(simulate != null ? { simulate } : {}),
      ...(currentState ? { current_state: currentState } : {}),
      ...(exact ? { exact: true } : {}),
      ...(targetReliability != null ? { target_reliability: targetReliability } : {}),
      ...(evaluateAt != null ? { evaluate_at: evaluateAt } : {}),
      ...(times?.length ? { times } : {}),
      ...(quick ? { quick: true } : {}),
      ...(runToken ? { run_token: runToken } : {}),
      ...(firstFailure ? { first_failure: true } : {}),
    }),
  });
}

// The node covariate modal's live preview (#52): each covariate's stair-step
// path and the block's R(t) along it, for a saved regression model.
// ``schedules`` {name: {expression} | {table, period?}}, ``constants`` the
// other covariates' values, ``tMax`` the window (null: the model's own).
export function previewRbdSchedule({ modelId, schedules, constants, tMax = null }) {
  return request("/api/rbds/tvc-preview", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ model_id: modelId, schedules: schedules || {}, constants: constants || {}, t_max: tMax }),
  });
}

// An analysis job: {job_id, status: queued|running|done|failed,
// queue_position, result (done), error (failed)}.
export function getRbdJob(jobId) {
  return request(`/api/rbd-jobs/${encodeURIComponent(jobId)}`);
}

// Cancel a job (its id), or a run computing in the request (the run token
// sent with it): the server marks it cancelled and discards its result.
// Only the user who started it can cancel it.
export function cancelRbdJob(id) {
  return request(`/api/rbd-jobs/${encodeURIComponent(id)}/cancel`, { method: "POST" });
}

// The newest in-flight job for a diagram ({job: null} when none), so a
// reloaded page picks up a simulation still queued or running.
export function getActiveRbdJob(rbdId, kind = null) {
  const k = kind ? `&kind=${encodeURIComponent(kind)}` : "";
  return request(`/api/rbd-jobs?rbd_id=${encodeURIComponent(rbdId)}${k}`);
}

// How long a repairable diagram's simulation should take (#286), before it
// runs: {available, median_s, p90_s, text: "about 15 s, up to 40 s"} or
// {available: false, reason}. Nothing is run.
export function quoteRbdSimulation({ graph, tMax = null, quick = false, currentState = null }) {
  return request("/api/rbds/quote", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ graph, t_max: tMax ?? null, quick: !!quick, current_state: currentState || null }),
  });
}

// Simulation run history (#112): the caller's runs, newest first (a diagram's
// with ``rbdId``), {runs, more, kept_days}; one run in full; several finished
// runs side by side; the same inputs again ({run_id, status}); a download.
export function listRbdRuns({ rbdId = null, limit = null } = {}) {
  const q = new URLSearchParams();
  if (rbdId) q.set("rbd_id", rbdId);
  if (limit) q.set("limit", String(limit));
  const qs = q.toString();
  return request(`/api/rbd-runs${qs ? `?${qs}` : ""}`);
}

export function listRbdRunDiagrams() {
  return request("/api/rbd-runs/diagrams");
}

export function getRbdRun(runId) {
  return request(`/api/rbd-runs/${encodeURIComponent(runId)}`);
}

export function compareRbdRuns(runIds) {
  return request(`/api/rbd-runs/compare?ids=${runIds.map(encodeURIComponent).join(",")}`);
}

export function rerunRbdRun(runId) {
  return request(`/api/rbd-runs/${encodeURIComponent(runId)}/rerun`, { method: "POST" });
}

export function downloadRbdRun(runId, format = "csv") {
  return downloadFile(`/api/rbd-runs/${encodeURIComponent(runId)}/export?format=${format}`, `run.${format}`);
}

// What to improve (#225): a repairable diagram's levers ranked by what a step
// of each gains. ``costs`` maps lever ids to the cost of making that change;
// ``order`` "benefit" ranks by gain alone, "benefit_per_cost" puts the costed
// levers first by gain per unit spent; ``window`` ranks by the mean over
// [0, window) instead of the long run; ``simulate`` runs the simulated route
// where the diagram needs it (Pro). 200 with the ranked levers (or a
// ``status`` saying why not yet), or 202 with ``job`` to poll at getRbdJob.
export function rbdSensitivity({ graph, rbdId = null, window = null, step = null, rankBy = null, costs = null,
                                 order = null, simulate = false, limits = null }) {
  return request("/api/rbds/sensitivity", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      graph,
      rbd_id: rbdId,
      window,
      step,
      rank_by: rankBy,
      costs,
      order,
      simulate,
      // {lever id: {min, max}} in the values shown (#324).
      ...(limits ? { limits } : {}),
    }),
  });
}

// What to improve's other measures (#225, #325): ``measure`` "over_time",
// "shares" (``groupBy`` "block" | "kind"), "joint", "rate" or "uncertainty"
// (``method`` "delta" | "sobol", ``times`` for the availability at several
// times). 200 with the figures, or 202 with ``job`` to poll at getRbdJob
// (Sobol and times: Pro).
export function rbdMeasures({ graph, rbdId = null, measure, window = null, groupBy = null, method = null,
                              times = null, level = null }) {
  return request("/api/rbds/measures", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      graph,
      rbd_id: rbdId,
      measure,
      window,
      group_by: groupBy,
      method,
      times,
      level,
    }),
  });
}

// Maintenance and proof-test intervals chosen together (#172, #228):
// ``schedule`` "replacement" (age-replacement intervals) or "proof_test";
// one target at most — ``minAvailability``, ``maxPfd``, ``targetSil`` or
// ``maxCostRate`` (none: the lowest cost); ``allowed`` the proof-test
// intervals to choose from (null: a monthly-to-four-yearly calendar);
// ``stagger`` chooses the first tests' times too; ``assumeUnlimitedCrews``
// chooses as if no repair waits for a crew (needed with limited crews).
// Free (exact). 200 with the plan, or 202 with ``job`` to poll at getRbdJob.
export function optimiseIntervals({ graph, rbdId = null, schedule = null, blocks = null, minAvailability = null,
                                    maxPfd = null, targetSil = null, maxCostRate = null, allowed = null,
                                    stagger = false, assumeUnlimitedCrews = false }) {
  return request("/api/rbds/intervals", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      graph,
      rbd_id: rbdId,
      schedule,
      blocks,
      min_availability: minAvailability,
      max_pfd: maxPfd,
      target_sil: targetSil,
      max_cost_rate: maxCostRate,
      allowed,
      stagger,
      assume_unlimited_crews: assumeUnlimitedCrews,
    }),
  });
}

// Compare two repairable designs (#104): ``graph`` (A, the diagram in the
// builder) against the saved diagram ``otherId`` (B). Returns the simulated
// difference in the window's mean availability (B − A) with its interval, from
// common random numbers, plus both exact long-run availabilities. Paid like
// the availability simulation (402 ``pro_required``).
export function compareRbds(graph, otherId, { name = null, otherName = null, tMax = null } = {}) {
  return request("/api/rbds/compare", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      graph,
      other_id: otherId,
      name,
      other_name: otherName,
      t_max: tMax ?? null,
    }),
  });
}

// Check by simulation (#326): a standby or load-sharing block's exact mean
// life beside its simulated mean and 90% interval. ``node`` is the block as
// the builder stores it ({type, data}). Quick and free.
export function checkBlockMean(node, unit = "") {
  return request("/api/rbds/check-block-mean", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ node, unit }),
  });
}

// A standby block's arrangement in words and how it's worked out (#363): ``route`` "exact" or
// "numerical" (free), or "simulated" with RePyability's plain ``reason`` (Pro, when the block is
// set to be simulated). ``node`` is the block as the builder stores it. Quick and free.
export function standbyRoute(node) {
  return request("/api/rbds/standby-route", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ node }),
  });
}

// A block on a fitted repairable model (#367): the model in words, whether it can wear out (and so
// needs a replacement rule), the suggested rule and how its long-run availability is worked out
// (exact/simulated, Free/Pro). ``node`` is the block as the builder stores it. Quick and free.
export function rbdRepairableBlock(node, unit = "", repairable = true) {
  return request("/api/rbds/repairable-block", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ node, unit, repairable }),
  });
}

// The cheapest design of a repairable diagram (#99): how many copies of each
// priced block own it for ``horizon`` at the lowest total cost, optionally at
// least ``minAvailability`` available. Returns { current, design, graph, ... };
// ``graph`` has the copies drawn on it (nothing is saved). Paid (402).
// trains: [{name, blocks: [ids]}] copied whole (#227); blocks: [] with them
// copies the trains alone.
export function cheapestRbdDesign({ graph, horizon = null, minAvailability = null, discountRate = null, trains = null, blocks = null }) {
  return withEvent(
    request("/api/rbds/design/cheapest", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ graph, horizon, min_availability: minAvailability, discount_rate: discountRate, trains, blocks }),
    }),
    "rbd_design_cheapest"
  );
}

// Analyse a saved RBD by id (sub-systems are resolved server-side).
export function analyzeSavedRbd(id, tMax) {
  const q = tMax != null ? `?t_max=${encodeURIComponent(tMax)}` : "";
  return request(`/api/rbds/${id}/analyze${q}`);
}

// Check whether an (unsaved) graph is a valid, analytically solvable RBD.
// Returns { valid, analytic, can_calculate, errors, warnings,
// non_analytic_nodes }.
// A graph with its sub-system blocks expanded into their own blocks, wired as inside them (what a
// repairable diagram needs). Nothing is saved: {graph, expanded, notes}.
export function expandRbdSubsystems(graph) {
  return request("/api/rbds/expand-subsystems", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ graph }),
  });
}

export function validateRbd(graph) {
  return request("/api/rbds/validate", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ graph }),
  });
}

// The fault tree of an (unsaved) graph (#101): gates over basic events, the
// top event probability at ``t`` and ranked cut sets. ``t`` null = the
// calculator's importance time; repairable graphs are at steady state.
export function rbdFaultTree(graph, t = null, tMax = null) {
  return request("/api/rbds/fault-tree", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ graph, t: t ?? null, t_max: tMax ?? null }),
  });
}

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


// ---- Degradation & RUL -------------------------------------------------------

export function getDegradationOptions() {
  return request("/api/degradation/options");
}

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
  if (recordEnd != null && String(recordEnd).trim()) form.append("record_end", String(recordEnd).trim());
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

function degradationForm(file, { datasetId, mapping, threshold, path, distribution, populationMethod, unit, measurementUnit, name, y0 } = {}) {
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

// ---- Reliability prediction (a parts count from handbook base rates) ------------

// The handbook's use environments and the page's defaults.
export function getPredictionEnvironments() {
  return request("/api/predictions/environments");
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

// ---- RCM ---------------------------------------------------------------------

// The RCM decision vocabulary (consequences, outcomes, run-to-failure bases)
// the decision dialog offers, with the evidence each outcome expects.
export function getRcmOptions() {
  return request("/api/maintenance/rcm/options");
}
// What a decision on a position (for a failure mode) could link as its evidence, best first
// (backend/maintenance/rcm_evidence.py): {position, mode, class, kinds, candidates, total}.
export function listEvidenceCandidates(positionId, modeId = null, { q = "", kind = "" } = {}) {
  const p = new URLSearchParams({ position_id: positionId });
  if (modeId) p.set("mode_id", modeId);
  if (q) p.set("q", q);
  if (kind) p.set("kind", kind);
  return request(`/api/maintenance/rcm/evidence-candidates?${p.toString()}`);
}

// ---- RCM studies: stand-alone worksheets (/maintenance/rcm). They share no
// data with the RCM on the asset tree, and keep their own decision options.
export function getRcmStudyOptions() {
  return request("/api/rcm/options");
}

export function listRcmStudies() {
  return request("/api/rcm/studies");
}

export function createRcmStudy(name, system, description) {
  return withEvent(
    request("/api/rcm/studies", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ name, system: system || "", description: description || "" }),
    }),
    "rcm_create"
  );
}

export function getRcmStudy(id) {
  return request(`/api/rcm/studies/${id}`);
}

export function renameRcmStudy(id, name) {
  return request(`/api/rcm/studies/${id}`, {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ name }),
  });
}

export function deleteRcmStudy(id) {
  return request(`/api/rcm/studies/${id}`, { method: "DELETE" });
}

// Replace a study's whole worksheet; returns the study with its evidence
// statuses freshly checked.
export function putRcmTree(id, functions, expectedUpdatedAt) {
  return request(`/api/rcm/studies/${id}/tree`, {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ functions, expected_updated_at: expectedUpdatedAt || null }),
  });
}

// ---- Teams -------------------------------------------------------------------

export function listTeams() {
  return request("/api/teams");
}

export function createTeam(name) {
  return request("/api/teams", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ name }),
  });
}

export function getTeam(id) {
  return request(`/api/teams/${id}`);
}

export function renameTeam(id, name) {
  return request(`/api/teams/${id}`, {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ name }),
  });
}

// A team workspace's time zone (owner only): an IANA name, or null for UTC.
export function setTeamTimeZone(id, timeZone) {
  return request(`/api/teams/${id}/time-zone`, {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ time_zone: timeZone || null }),
  });
}

// A team workspace's currency symbol (owner only); null or "" is "$".
export function setTeamCurrency(id, symbol) {
  return request(`/api/teams/${id}/currency`, {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ currency_symbol: symbol || null }),
  });
}

export function deleteTeam(id) {
  return request(`/api/teams/${id}`, { method: "DELETE" });
}

export function inviteTeamMember(id, email) {
  return request(`/api/teams/${id}/members`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ email }),
  });
}

export function removeTeamMember(id, uid) {
  return request(`/api/teams/${id}/members/${uid}`, { method: "DELETE" });
}

export function removeTeamInvite(id, email) {
  return request(`/api/teams/${id}/invites/${encodeURIComponent(email)}`, { method: "DELETE" });
}

export function leaveTeam(id) {
  return request(`/api/teams/${id}/leave`, { method: "POST" });
}

// Team invitations to the signed-in user's (verified) address: membership
// starts only when the invitee accepts.
export function listTeamInvites() {
  return request("/api/teams/invites");
}

export function acceptTeamInvite(teamId) {
  return request(`/api/teams/invites/${encodeURIComponent(teamId)}/accept`, { method: "POST" });
}

export function declineTeamInvite(teamId) {
  return request(`/api/teams/invites/${encodeURIComponent(teamId)}/decline`, { method: "POST" });
}

// ---- Direct sharing ------------------------------------------------------------

export function createShare(collection, artifactId, email) {
  return request("/api/shares", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ collection, artifact_id: artifactId, email }),
  });
}

export function listShares(collection, artifactId) {
  return request(`/api/shares?collection=${collection}&artifact_id=${artifactId}`);
}

export function revokeShare(shareId) {
  return request(`/api/shares/${shareId}`, { method: "DELETE" });
}

// ---- Public share links -----------------------------------------------------

// A new link (an artifact can have several). ``options``: { label,
// expires_in_days, password, generate_password }. A generated passphrase
// comes back once, as ``passphrase``.
export function createPublicLink(collection, artifactId, options = {}) {
  return request("/api/public-links", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ collection, artifact_id: artifactId, ...options }),
  });
}

// Every live link to an artifact, newest first: { links: [...] }.
export function listPublicLinks(collection, artifactId) {
  const q = new URLSearchParams({ collection, artifact_id: artifactId });
  return request(`/api/public-links?${q}`);
}

// Every live link the user has made, newest first: { links: [...] } (Reports).
export function listAllPublicLinks() {
  return request("/api/public-links");
}

// Relabel, or set / rotate / remove the password: { label } |
// { password } | { generate_password: true } | { remove_password: true }.
export function updatePublicLink(token, changes) {
  return request(`/api/public-links/${encodeURIComponent(token)}`, {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(changes),
  });
}

export function revokePublicLink(token) {
  return request(`/api/public-links/${encodeURIComponent(token)}`, { method: "DELETE" });
}

// ---- Reports (#30): several items on one share page ---------------------------
// A report is published with a public link (collection "reports").
const jsonBody = (method, body) => ({
  method, headers: { "Content-Type": "application/json" }, body: JSON.stringify(body),
});
export const listReports = () => request("/api/reports");
export const listReportItems = () => request("/api/reports/items");
export const createReport = (report) => request("/api/reports", jsonBody("POST", report));
export const updateReport = (id, report) =>
  request(`/api/reports/${encodeURIComponent(id)}`, jsonBody("PUT", report));
export const deleteReport = (id) => request(`/api/reports/${encodeURIComponent(id)}`, { method: "DELETE" });
// The report as readers see it (each section as its share page shows it), for Reports' View.
export const viewReport = (id) => request(`/api/reports/${encodeURIComponent(id)}/view`);
// The assistant words the items' stored figures; nothing is saved (#41).
export const draftReportNotes = (title, sections) =>
  request("/api/reports/draft", jsonBody("POST", { title, sections }));

// The header that carries a password-protected link's unlock token.
const UNLOCK_HEADER = "X-Share-Unlock";
const unlockHeaders = (unlock) => (unlock ? { [UNLOCK_HEADER]: unlock } : {});

// Unauthenticated: resolve a public link to its artifact payload. A
// protected link without a valid unlock token rejects with status 401 and
// ``passwordRequired`` set.
export async function getPublicArtifact(token, unlock) {
  try {
    return await publicRequest(`/api/public/${encodeURIComponent(token)}`, { headers: unlockHeaders(unlock) });
  } catch (err) {
    if (err.status === 401) err.passwordRequired = true;
    throw err;
  }
}

// Trade a protected link's password for an unlock token:
// { unlock_token, expires_at }.
export function unlockPublicLink(token, password) {
  return publicRequest(`/api/public/${encodeURIComponent(token)}/unlock`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ password }),
  });
}

// ---- File downloads -----------------------------------------------------------

// The file name from a Content-Disposition header (plain or RFC 5987 form).
function dispositionFilename(header, fallback) {
  if (!header) return fallback;
  const star = /filename\*\s*=\s*(?:UTF-8'')?([^;]+)/i.exec(header);
  if (star) {
    try {
      return decodeURIComponent(star[1].trim().replace(/^"|"$/g, ""));
    } catch {
      /* fall through to the plain form */
    }
  }
  const plain = /filename\s*=\s*"?([^";]+)"?/i.exec(header);
  return plain ? plain[1].trim() : fallback;
}

// Fetch a file with the auth header and hand it to the browser as a download.
async function downloadFile(url, fallbackName, opts = {}, fetcher = authedFetch) {
  const res = await fetcher(url, opts);
  if (!res.ok) {
    const data = await res.json().catch(() => ({}));
    const err = new Error(data.detail || `Download failed (${res.status})`);
    err.status = res.status;
    throw err;
  }
  const blob = await res.blob();
  const name = dispositionFilename(res.headers.get("Content-Disposition"), fallbackName);
  const href = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = href;
  a.download = name;
  document.body.appendChild(a);
  a.click();
  a.remove();
  // Give the browser a moment to start the download before revoking.
  setTimeout(() => URL.revokeObjectURL(href), 1000);
  return name;
}

// "Download CSV" on the dataset page: the rows as saved (every row, not the
// preview). ``part`` "measurements" gives the readings part when there is one.
export function downloadDatasetCsv(id, part = "life", name = "dataset") {
  const q = part === "measurements" ? "?part=measurements" : "";
  return downloadFile(`/api/datasets/${encodeURIComponent(id)}/csv${q}`, `${name || "dataset"}.csv`);
}

export const PYTHON_EXPORT_TIP =
  "A standalone script that rebuilds this diagram with SurPyval + RePyability and runs it locally.";

// "Download as Python": a standalone SurPyval + RePyability script that
// rebuilds a saved RBD and runs the same calculation locally. Free for every
// viewer of the diagram.
// ``t``: the Calculator's "Evaluate at t", for the script to rank importance at.
export function downloadRbdPython(id, t = null) {
  const at = t != null && Number(t) > 0 ? `?t=${encodeURIComponent(Number(t))}` : "";
  return withEvent(
    downloadFile(`/api/rbds/${encodeURIComponent(id)}/export.py${at}`, "rbd.py"),
    "rbd_export_python"
  );
}

export const JSON_EXPORT_TIP =
  "The diagram in RePyability's JSON format: load it in Python with rbd_from_json, or import it back into Reliafy.";

// "Download as RePyability JSON" (#174): the saved diagram as RePyability's
// to_json document (plus Reliafy's labels and layout, which RePyability
// ignores). Free for every viewer, like the Python download.
export function downloadRbdJson(id) {
  return withEvent(
    downloadFile(`/api/rbds/${encodeURIComponent(id)}/export.json`, "rbd.json"),
    "rbd_export_json"
  );
}

// The same download for a publicly linked RBD (no sign-in needed; a
// protected link sends its unlock token).
export function downloadPublicRbdPython(token, unlock) {
  return downloadFile(`/api/public/${encodeURIComponent(token)}/export.py`, "rbd.py", {
    headers: unlockHeaders(unlock),
  }, (u, o) => fetch(u, o));
}

// The same download for a publicly linked model (life, repairable, degradation).
export function downloadPublicModelPython(token, unlock) {
  return downloadFile(`/api/public/${encodeURIComponent(token)}/export.py`, "model.py", {
    headers: unlockHeaders(unlock),
  }, (u, o) => fetch(u, o));
}

// ---- Personal API tokens ------------------------------------------------------

export function listApiTokens() {
  return request("/api/tokens");
}

// ``scopes``: any of "ingest", "read", "write".
export function createApiToken(name, scopes) {
  return request("/api/tokens", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ name, scopes }),
  });
}

export function revokeApiToken(id) {
  return request(`/api/tokens/${id}`, { method: "DELETE" });
}

// ---- OAuth: connecting Claude (and other MCP clients) --------------------------

// The pending authorization request behind /oauth/consent?request=<handle>:
// client name, where the browser will be sent back to, loopback or not.
export function getOAuthRequest(handle) {
  return request(`/oauth/authorize/request?request=${encodeURIComponent(handle)}`);
}

// Approve or deny it as the signed-in user; resolves to { redirect_to }. The
// handle goes in the query as well as the body: the MCP switch reads it there
// to let the Reliafy app's own sign-in through while connectors are off.
export function decideOAuthRequest(handle, approve) {
  return request(`/oauth/authorize/decision?request=${encodeURIComponent(handle)}`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ request: handle, approve }),
  });
}

// Settings > Connected apps.
export function listOAuthGrants() {
  return request("/api/me/oauth-grants");
}

export function revokeOAuthGrant(id) {
  return request(`/api/me/oauth-grants/${encodeURIComponent(id)}`, { method: "DELETE" });
}

// Pages added by optional extensions that this user may see:
// { mounts: [{ extension, id, label, title, path, section, bundle }] }.
export function getExtensionMounts() {
  return request("/api/extensions");
}

// For extension pages (extensions.js): the same authenticated fetch and JSON
// request every call here uses (auth and workspace headers, token refresh).
export { authedFetch, request as apiRequest };

// Un-hide all dismissed sample artifacts.
export function restoreSamples() {
  return request("/api/samples/restore", { method: "POST" });
}

// Hide every shared sample for this user (inverse of restoreSamples).
export function removeSamples() {
  return request("/api/samples/remove", { method: "POST" });
}

// ---- Fleet failure forecasting ---------------------------------------------------

export function listFleets() {
  return request("/api/fleet/fleets");
}

// ``modelKind``: what ``modelId`` is — "life" (a saved non-repairable model; the server
// stores "regression" when it's a regression model, #234), "alt" (an ALT
// model, #234) or "recurrent" (a recurrent-event model — repairable items,
// every failure counted; #235).
export function createFleet(name, modelId, modelKind = "life") {
  return request("/api/fleet/fleets", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ name, model_id: modelId, model_kind: modelKind }),
  });
}

// A quick spares forecast, not saved (Decisions › Forecasts › Spares forecast): the saved-fleet
// engine on {distribution_id, params, extras?, unit?, name?, units?, ages, rate, periods,
// period_label, strategy, replace_at?, failure_cost?, planned_cost?, spares?}.
export function sparesScratchForecast(body) {
  return postJson("/api/fleet/scratch-forecast", body);
}
// The quick forecast as a sentence (Decisions › Forecasts): {units, running, months, start?, work?,
// part?, spares?}: lines by owner, totals with 90% two-sided ranges, rows by period. Nothing is saved.
export function quickForecast(body) {
  return postJson("/api/fleet/quick-forecast", body);
}
// The forecast by owner for an Explorer node (Open in › in the quick forecast tool): `kind`
// position (and everything below it), task or package; `root` the asset opened; months 12–60.
export function getForecastLines({ kind, id, root = null, months = 12, window = null, windowUnit = null, whatif = null, start = null, planWhatif = null }) {
  const base = { position: "positions", task: "tasks", package: "packages" }[kind];
  // The window: 12, 24, 36 or 60 months, or so many days, weeks, months or (operating) hours.
  const q = new URLSearchParams(window != null ? { window: String(window), window_unit: windowUnit || "days" } : { months: String(months) });
  if (root) q.set("root", root);
  // A window that starts later (an ISO day): each item aged to it by its plan, working then.
  if (start) q.set("start", start);
  // An unsaved what-if operating plan, {plan, from?, position_id?}: its forecast beside (nothing saved).
  if (planWhatif) q.set("plan_whatif", JSON.stringify(planWhatif));
  // A what-if on supporting tasks: {task_id: {drop: true} | {interval: N}} (nothing is written).
  if (whatif && Object.keys(whatif).length) q.set("whatif", JSON.stringify(whatif));
  return request(`/api/maintenance/${base}/${encodeURIComponent(id)}/forecast-lines?${q}`);
}
// What the quick forecast tool and Optimal replacement take from an Explorer node (Open in ›):
// `kind` position (and everything below it), task or package; `root` the asset opened.
export function getForecastStart({ kind, id, root = null }) {
  const base = { position: "positions", task: "tasks", package: "packages" }[kind];
  const tail = root ? `?root=${encodeURIComponent(root)}` : "";
  return request(`/api/maintenance/${base}/${encodeURIComponent(id)}/forecast-start${tail}`);
}
export function getFleet(id) {
  return request(`/api/fleet/fleets/${id}`);
}

export function renameFleet(id, name) {
  return request(`/api/fleet/fleets/${id}`, {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ name }),
  });
}

export function deleteFleet(id) {
  return request(`/api/fleet/fleets/${id}`, { method: "DELETE" });
}

export function putFleetItems(id, settings, items, expectedUpdatedAt) {
  return request(`/api/fleet/fleets/${id}/items`, {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ settings, items, expected_updated_at: expectedUpdatedAt || null }),
  });
}

// The units still running in the fleet's model's data (a repairable model's
// systems), as items to add; nothing is saved.
export function getFleetRunningUnits(id) {
  return request(`/api/fleet/fleets/${id}/running-units`);
}

// A copy of a forecast (items and settings) for another scenario.
export function duplicateFleet(id, name) {
  return request(`/api/fleet/fleets/${id}/duplicate`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ name: name || null }),
  });
}

// Alerts on a fleet's expected failures (evaluated when usage arrives via the API).
export function listFleetAlerts(id) {
  return request(`/api/fleet/fleets/${id}/alerts`);
}

export function createFleetAlert(id, rule) {
  return request(`/api/fleet/fleets/${id}/alerts`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(rule),
  });
}

export function updateFleetAlert(id, alertId, changes) {
  return request(`/api/fleet/fleets/${id}/alerts/${alertId}`, {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(changes),
  });
}

export function deleteFleetAlert(id, alertId) {
  return request(`/api/fleet/fleets/${id}/alerts/${alertId}`, { method: "DELETE" });
}

// ---- Tracked fleets (degradation tracking groups) --------------------------------

export function listTrackedFleets() {
  return request("/api/fleet/tracked");
}

export function createTrackedFleet(name, modelId) {
  return request("/api/fleet/tracked", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ name, model_id: modelId }),
  });
}

export function getTrackedFleet(id) {
  return request(`/api/fleet/tracked/${id}`);
}

export function renameTrackedFleet(id, name) {
  return request(`/api/fleet/tracked/${id}`, {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ name }),
  });
}

export function deleteTrackedFleet(id) {
  return request(`/api/fleet/tracked/${id}`, { method: "DELETE" });
}

// ---- Product-update emails ------------------------------------------------------

// Unsubscribe links carry a signed token (?t=) and work signed-out, so these
// need no user — request() simply sends no Authorization header then.
// Each returns { email (masked), subscribed }; an unknown token is a 404.
function emailTokenUrl(path, token) {
  return `/api/email/${path}?t=${encodeURIComponent(token)}`;
}

export function unsubscribeEmail(token) {
  return request(emailTokenUrl("unsubscribe", token), { method: "POST" });
}

export function resubscribeEmail(token) {
  return request(emailTokenUrl("resubscribe", token), { method: "POST" });
}

// How the editors behave for the signed-in user: { autosave: bool } (the RBD builder saves
// after each change unless it's false).
export function getEditorPreferences() {
  return request("/api/me/editor-preferences");
}

export function setEditorPreferences(prefs) {
  return request("/api/me/editor-preferences", {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(prefs),
  });
}

// The signed-in user's email preferences: { updates: bool }.
export function getEmailPreferences() {
  return request("/api/me/email-preferences");
}

export function setEmailPreferences(prefs) {
  return request("/api/me/email-preferences", {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(prefs),
  });
}

// ---- Outage logs: an RBD's observed history (issue #159) -------------------

function outageJson(method, url, body) {
  return request(url, {
    method,
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body || {}),
  });
}

export function listOutageLogs(rbdId) {
  return request(`/api/rbds/${rbdId}/outage-logs`);
}

// Check a log before saving: headers, detected mapping, parsed outages or
// every error (ok: false). Body: { csv, mapping?, unit?, window_start?,
// window_end?, date_order?, asset_map? }.
export function previewOutageLog(rbdId, body) {
  return outageJson("POST", `/api/rbds/${rbdId}/outage-logs/preview`, body);
}

export function saveOutageLog(rbdId, body) {
  return outageJson("POST", `/api/rbds/${rbdId}/outage-logs`, body);
}

export function updateOutageLog(rbdId, logId, body) {
  return outageJson("PATCH", `/api/rbds/${rbdId}/outage-logs/${logId}`, body);
}

export function deleteOutageLog(rbdId, logId) {
  return request(`/api/rbds/${rbdId}/outage-logs/${logId}`, { method: "DELETE" });
}

export function getOutageHistory(rbdId, logId) {
  return request(`/api/rbds/${rbdId}/outage-logs/${logId}/history`);
}

export function fitOutageModels(rbdId, logId, body) {
  return outageJson("POST", `/api/rbds/${rbdId}/outage-logs/${logId}/fit`, body);
}

// ---- Guided walkthroughs (#32) ----------------------------------------------

// Claim a walkthrough's one automatic start for this user: { start: bool },
// true only the first time (frontend/src/components/Walkthrough.jsx).
export function claimWalkthroughAutoStart(id) {
  return request("/api/me/walkthroughs/auto", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ id }),
  });
}

// What changed in the active workspace over a period (#41): ``days`` (default
// 30) or ``since`` ("last_visit" or a date). Computed by the server.
// Everything Home shows, in one request: { maintenance, sections, errors }. Each
// section is what its own list endpoint answers; `errors` names the parts that
// failed (homeSummary.js turns it into Home's pieces).
// horizonDays: how far ahead the maintenance overview's "due" looks (the viewer's Horizon choice).
export function getHomeSummary(horizonDays = 30) {
  return request(horizonDays === 30 ? "/api/home/summary" : `/api/home/summary?horizon_days=${encodeURIComponent(horizonDays)}`);
}

export function getWorkspaceChanges({ days = null, since = null } = {}) {
  const q = new URLSearchParams();
  if (since) q.set("since", since);
  else if (days) q.set("days", String(days));
  const qs = q.toString();
  return request(`/api/changes${qs ? `?${qs}` : ""}`);
}

// ---- Reliafy Maintenance (local only for now) --------------------------------------

function postJson(url, body) {
  return request(url, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body || {}),
  });
}

// withTree: false leaves the asset tree out (Home reads none of it; on a large
// workspace it is most of the answer).
export function getMaintenanceOverview({ withTree = true } = {}) {
  return request(`/api/maintenance/overview${withTree ? "" : "?tree=false"}`);
}

// The asset trees for the tree pane: every position once, flat, with its status,
// plus the locations, the spares placed at them and the items with no home.
// within: one asset (a position, or a place): that asset alone, nothing of another one.
export function getMaintenanceTree({ within = null } = {}) {
  return request(`/api/maintenance/tree${within ? `?within=${encodeURIComponent(within)}` : ""}`);
}

// Work orders, newest first: status "open" for every one not yet done (most overdue
// first), "done" for the closed and cancelled ones; locationId for those on positions
// at that location or a location inside it; query to search them; limit for the first
// so many ({work_orders, total}).
export function listMaintenanceWorkOrders({ status, locationId, query, limit } = {}) {
  const q = new URLSearchParams();
  if (status) q.set("status", status);
  if (locationId) q.set("location_id", locationId);
  if (query && query.trim()) q.set("q", query.trim());
  if (limit) q.set("limit", String(limit));
  const qs = q.toString();
  return request(`/api/maintenance/work-orders${qs ? `?${qs}` : ""}`);
}

export function createMaintenancePosition(body) {
  return postJson("/api/maintenance/positions", body);
}

export function getMaintenancePosition(id) {
  return request(`/api/maintenance/positions/${id}`);
}

export function updateMaintenancePosition(id, body) {
  return request(`/api/maintenance/positions/${id}`, {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
}

export function fitMaintenanceItem(positionId, body) {
  return postJson(`/api/maintenance/positions/${positionId}/fit`, body);
}

// Many parts at once (#1007). Add several: positions inside parentId from a name pattern ("Motor {n}")
// and a count; dry_run (the default) lists the names. Its answer's position_ids take it back.
export function addSeveralPositions(body) {
  return postJson("/api/maintenance/setup/add-several", body);
}
export function undoAddSeveral(positionIds) {
  return postJson("/api/maintenance/setup/add-several/undo", { position_ids: positionIds });
}
// Add a backup… (Dec 2026): copies of a position beside it, `total` in all (the original included),
// and the redundancy set they make with it (mode "active": any 1 running; "standby": duty and cold
// standby), or one more member of the set it's in. dryRun (the default) only lists the names.
export function addBackup(positionId, { total = 2, mode = "active", dryRun = true } = {}) {
  return postJson(`/api/maintenance/positions/${encodeURIComponent(positionId)}/backup`, { total, mode, dry_run: dryRun });
}
// Take back an Add a backup: its answer's `undo` ({position_ids, group_id, created}).
export function undoAddBackup(undo) {
  return postJson("/api/maintenance/setup/backup/undo", undo);
}
// Fit every empty position new: a new item on one date in every empty position inside root_id;
// dry_run (the default) lists them. Its answer's fitments take it back.
export function fitEveryEmpty(body) {
  return postJson("/api/maintenance/setup/fit-every-empty", body);
}
export function undoFitEveryEmpty(fitments) {
  return postJson("/api/maintenance/setup/fit-every-empty/undo", { fitments });
}

// A position that never fails (a frame: it always works), or (false) one that can fail again.
export function setNeverFails(positionId, neverFails = true) {
  return postJson(`/api/maintenance/positions/${positionId}/never-fails`, { never_fails: neverFails });
}

export function removeMaintenanceItem(positionId, body) {
  return postJson(`/api/maintenance/positions/${positionId}/remove`, body);
}

// Replace the fitted item, a renewal (the Explorer's Replace…): {on, reason, failure_mode_id |
// failure_mode_text, item_id | new_item}. With work management on it's a work order closed at once.
export function replaceMaintenanceItem(positionId, body) {
  return postJson(`/api/maintenance/positions/${positionId}/replace`, body);
}

// ---- products (designs) and the items built from them --------------------------

export function listProducts() {
  return request("/api/maintenance/products");
}
export function getProduct(id) {
  return request(`/api/maintenance/products/${encodeURIComponent(id)}`);
}
// {name, part_number?, rev?, description?}: the design's top position and its part, together.
export function createProduct(body) {
  return postJson("/api/maintenance/products", body);
}
export function listProductItems(id) {
  return request(`/api/maintenance/products/${encodeURIComponent(id)}/items`);
}
// Build an item from a product: {serial, rev?, dry_run} (dry_run true only says what it would make).
export function buildProductItem(id, body) {
  return postJson(`/api/maintenance/products/${encodeURIComponent(id)}/build`, body);
}
// A design position (or the product itself) across every item built from it.
export function getDesignRollup(positionId) {
  return request(`/api/maintenance/positions/${encodeURIComponent(positionId)}/design-rollup`);
}
// Every item with its product, type, position path, status and open reports.
export function listItemsOverview({ productId, itemClassId, q, limit = 500, offset = 0 } = {}) {
  const p = new URLSearchParams({ limit: String(limit), offset: String(offset) });
  if (productId) p.set("product_id", productId);
  if (itemClassId) p.set("item_class_id", itemClassId);
  if (q) p.set("q", q);
  return request(`/api/maintenance/items/overview?${p}`);
}

// Items, optionally only an item class's (with the classes inside it) or a
// manufacturer's ("none": those with none).
export function listMaintenanceItems({ itemClassId, manufacturerId } = {}) {
  const q = new URLSearchParams();
  if (itemClassId) q.set("item_class_id", itemClassId);
  if (manufacturerId) q.set("manufacturer_id", manufacturerId);
  const qs = q.toString();
  return request(`/api/maintenance/items${qs ? `?${qs}` : ""}`);
}

// A new item ({name, serial}): not fitted; place it, or fit it, after.
export function createMaintenanceItem(body) {
  return postJson("/api/maintenance/items", body);
}

// of: a product's id (its design locations) or a built item's top position
// (the locations it carries) instead of the places you look after.
export function listMaintenanceLocations(of = null) {
  return request(`/api/maintenance/locations${of ? `?of=${encodeURIComponent(of)}` : ""}`);
}

// What's inside the assets, for the Assets list's search: positions by name or tag,
// items by name, serial or part number, each with the asset it's at (site).
export function searchAssets(q, { signal } = {}) {
  return request(`/api/maintenance/search?q=${encodeURIComponent(q)}`, signal ? { signal } : undefined);
}

// The one search for everything (the header's search, ⌘K): each kind's best matches the viewer
// can open in the active workspace, grouped by kind ({q, groups: [{kind, label, total, results}]}).
export function searchEverything(q, { kinds = null, limit = 5, signal } = {}) {
  const query = new URLSearchParams({ q, limit: String(limit) });
  if (kinds) query.set("kinds", kinds.join(","));
  return request(`/api/search?${query}`, signal ? { signal } : undefined);
}

// Every item of a product (built from one, or of a product's part), with where it is.
export function listItemsOfProducts() {
  return request("/api/maintenance/items/of-products");
}

// Delete an item: dryRun (the default) says what would go, or why it can't. The item is
// retired, its history kept; a built item at the top of its tree takes the tree too.
export function deleteMaintenanceItem(id, { dryRun = true } = {}) {
  return postJson(`/api/maintenance/items/${encodeURIComponent(id)}/delete`, { dry_run: dryRun });
}

// Undo an item's delete (with the tree that went with it).
export function undeleteMaintenanceItem(id) {
  return postJson(`/api/maintenance/items/${encodeURIComponent(id)}/undelete`, {});
}

// The assets: the top-level places with what each holds, and the positions at none.
// horizonDays: how far ahead the Due column looks (the viewer's Horizon choice; 30 by default).
export function listMaintenancePlaces(horizonDays = 30) {
  return request(horizonDays === 30 ? "/api/maintenance/places" : `/api/maintenance/places?horizon_days=${encodeURIComponent(horizonDays)}`);
}

export function createMaintenanceLocation(body) {
  return postJson("/api/maintenance/locations", body);
}

export function placeMaintenanceItem(itemId, locationId) {
  return postJson(`/api/maintenance/items/${itemId}/place`, { location_id: locationId });
}

export function openWorkOrder(body) {
  return postJson("/api/maintenance/work-orders", body);
}

// The tasks falling due within the window (overdue ones too), soonest first.
export function listDueTasks(horizonDays = 30) {
  return request(`/api/maintenance/due?horizon_days=${encodeURIComponent(horizonDays)}`);
}

export function generateWorkOrders(horizonDays = 30, locationId = null) {
  return postJson("/api/maintenance/work-orders/generate", {
    horizon_days: horizonDays, ...(locationId ? { location_id: locationId } : {}),
  });
}

export function getWorkOrder(id) {
  return request(`/api/maintenance/work-orders/${id}`);
}

export function closeWorkOrder(id, body) {
  return postJson(`/api/maintenance/work-orders/${id}/close`, body);
}
// Readings and settings taken at a work order, recorded now ([{point_id, value, task_id?}]): returns the work order.
export function recordWorkOrderReadings(id, readings) {
  return postJson(`/api/maintenance/work-orders/${id}/readings`, { readings });
}

export function setTaskLastDone(taskId, lastDone) {
  return request(`/api/maintenance/tasks/${taskId}`, {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ last_done: lastDone }),
  });
}

// Failure reports (the Explorer's Failure reports tab): a report of a failure
// at a position, its investigation, corrective actions, verification and
// closure. The list takes a scope (position_id with below=1|0, location_id or
// item_id; none for the whole workspace), status ("open", one status, "all"),
// consequence, failure_mode_id, since/until (occurred_on), q, sort, limit and
// offset; it answers {reports, total, counts, scope}.
function jsonMethod(method, url, body) {
  return request(url, { method, headers: { "Content-Type": "application/json" }, body: JSON.stringify(body || {}) });
}

// The failures below a position ranked (FRACAS): backend/maintenance/failure_ranking.py.
export function getFailureRanking(params = {}) {
  const q = new URLSearchParams();
  for (const [k, v] of Object.entries(params)) if (v !== undefined && v !== null && v !== "") q.set(k, String(v));
  return request(`/api/maintenance/failure-ranking?${q}`);
}

export function listFailureReports(params = {}) {
  const q = new URLSearchParams();
  for (const [k, v] of Object.entries(params)) if (v !== undefined && v !== null && v !== "") q.set(k, String(v));
  const qs = q.toString();
  return request(`/api/maintenance/failure-reports${qs ? `?${qs}` : ""}`);
}

export function getFailureReport(id) {
  return request(`/api/maintenance/failure-reports/${id}`);
}

export function createFailureReport(body) {
  return postJson("/api/maintenance/failure-reports", body);
}

export function updateFailureReport(id, body) {
  return jsonMethod("PATCH", `/api/maintenance/failure-reports/${id}`, body);
}

export function setFailureReportStatus(id, body) {
  return postJson(`/api/maintenance/failure-reports/${id}/status`, body);
}

export function saveFailureReportInvestigation(id, body) {
  return jsonMethod("PUT", `/api/maintenance/failure-reports/${id}/investigation`, body);
}

export function addCorrectiveAction(id, body) {
  return postJson(`/api/maintenance/failure-reports/${id}/actions`, body);
}

// A corrective work order for one corrective action, on the report's position, linked to it.
export function raiseActionWorkOrder(id, aid) {
  return postJson(`/api/maintenance/failure-reports/${id}/actions/${aid}/work-order`, {});
}

export function updateCorrectiveAction(id, aid, body) {
  return jsonMethod("PATCH", `/api/maintenance/failure-reports/${id}/actions/${aid}`, body);
}

export function verifyFailureReport(id, body) {
  return jsonMethod("PUT", `/api/maintenance/failure-reports/${id}/verification`, body);
}

// Whether the signed-in user may use Reliafy Maintenance (in development):
// asked once per page load.
let maintenanceAccess = null;
export function getMaintenanceAccess() {
  if (!maintenanceAccess) {
    maintenanceAccess = shellRead("maintenance_access", () => request("/api/maintenance/access"))
      .catch(() => ({ allowed: false }));
  }
  return maintenanceAccess;
}

// The Data model page (graph access only): the live graph's labels and
// relationships, and the stored design ({available: false, reason} without one).
export function getGraphSchema() {
  return request("/api/maintenance/graph/schema");
}

export function getGraphDesign() {
  return request("/api/maintenance/graph/design");
}

// Photos (Reliafy Maintenance). The image endpoints need auth, so <img> tags
// get object URLs from these blobs rather than a plain src.
export async function getMaintenancePhotoBlob(photoId, size = "thumb") {
  const res = await authedFetch(`/api/maintenance/photos/${photoId}?size=${size}`);
  if (!res.ok) throw new Error(`Photo failed to load (${res.status})`);
  return res.blob();
}

export function uploadMaintenancePhoto(targetId, file, caption = "") {
  const q = new URLSearchParams({ target_id: targetId, caption });
  return request(`/api/maintenance/photos?${q}`, {
    method: "POST",
    headers: { "Content-Type": file.type || "application/octet-stream" },
    body: file,
  });
}

export function removeMaintenancePhoto(photoId) {
  return request(`/api/maintenance/photos/${photoId}`, { method: "DELETE" });
}

// Where a photo shows: link it to one more position, location, item or work
// order; unlink it from one (never its last); or move it (off fromId, or off
// everywhere else). Each returns the photo with `on`, every place it shows.
export function linkMaintenancePhoto(photoId, targetId) {
  return postJson(`/api/maintenance/photos/${photoId}/link`, { target_id: targetId });
}

export function unlinkMaintenancePhoto(photoId, targetId) {
  return postJson(`/api/maintenance/photos/${photoId}/unlink`, { target_id: targetId });
}

export function moveMaintenancePhoto(photoId, targetId, fromId = null) {
  return postJson(`/api/maintenance/photos/${photoId}/move`, { target_id: targetId, from_id: fromId });
}

export function setMaintenanceCoordinates(nodeId, lat, lon, source = "manual") {
  return postJson("/api/maintenance/coordinates", { node_id: nodeId, lat, lon, source });
}

export function createMaintenancePhotoLink(targetId) {
  return postJson("/api/maintenance/photo-links", { target_id: targetId });
}

function patchJson(url, body) {
  return request(url, {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body || {}),
  });
}

export function getMaintenanceItem(id) {
  return request(`/api/maintenance/items/${id}`);
}
export function updateMaintenanceItem(id, body) {
  return patchJson(`/api/maintenance/items/${id}`, body);
}
export function moveMaintenanceItem(id, positionId, on) {
  return postJson(`/api/maintenance/items/${id}/move`, { position_id: positionId, on });
}
export function voidMaintenanceFitment(id, reason) {
  return postJson(`/api/maintenance/fitments/${id}/void`, { reason });
}
export function correctMaintenanceFitment(id, body) {
  return patchJson(`/api/maintenance/fitments/${id}`, body);
}
export function updateWorkOrder(id, body) {
  return patchJson(`/api/maintenance/work-orders/${id}`, body);
}
export function cancelWorkOrder(id, reason) {
  return postJson(`/api/maintenance/work-orders/${id}/cancel`, { reason });
}
export function updateMaintenanceTask(id, body) {
  return patchJson(`/api/maintenance/tasks/${id}`, body);
}
// The same task (by name) on identical positions, with their intervals ({task, twins}).
export function getTaskTwins(id) {
  return request(`/api/maintenance/tasks/${encodeURIComponent(id)}/twins`);
}
// The condition points a task's trigger can watch ({points: [{id, name, unit,
// alarm_above, alarm_below, on: {id, name}}]}), nearest first.
export function getTaskTriggerPoints(id) {
  return request(`/api/maintenance/tasks/${encodeURIComponent(id)}/trigger-points`);
}
// Something that happened at a position ({event_type, note, when}): the tasks
// there, or inside it, triggered by that event raise their work orders.
// Returns {event, work_orders_raised: [{id, number, title, task}]}.
export function logPositionEvent(positionId, body) {
  return postJson(`/api/maintenance/positions/${encodeURIComponent(positionId)}/events`, body);
}
// What a task by use counts and what it could count instead ({measurement,
// choices, last_done_reading, ...}); positionId: at a position it would move to.
export function getTaskMeasurement(id, positionId = null) {
  return request(`/api/maintenance/tasks/${id}/measurement${positionId ? `?position_id=${encodeURIComponent(positionId)}` : ""}`);
}
export function createMaintenanceTask(positionId, body) {
  return postJson(`/api/maintenance/positions/${positionId}/tasks`, body);
}
// A task on a subject: { kind: "position" | "item" | "location", id }.
export function createSubjectTask(subject, body) {
  return postJson(`/api/maintenance/${subject.kind}s/${subject.id}/tasks`, body);
}
export function addFailureMode(positionId, body) {
  return postJson(`/api/maintenance/positions/${positionId}/failure-modes`, body);
}
export function updateFailureMode(id, body) {
  return patchJson(`/api/maintenance/failure-modes/${id}`, body);
}
// What one failure of the mode costs: its own figures, its class's and those in force (failure_costs.py).
export function getFailureModeCosts(id) {
  return request(`/api/maintenance/failure-modes/${id}/costs`);
}
// A failure mode's response (responses.py): kind "failure" (if it fails anyway, its corrective response) or
// "found" (if an inspection finds it, its follow-on): {name?, labour?, cost?, spares?}.
export function setModeResponse(id, kind, body) {
  return putJson(`/api/maintenance/failure-modes/${id}/response/${kind}`, body);
}
export function clearModeResponse(id, kind) {
  return request(`/api/maintenance/failure-modes/${id}/response/${kind}`, { method: "DELETE" });
}
export function mergeFailureMode(id, intoId) {
  return postJson(`/api/maintenance/failure-modes/${id}/merge`, { into_id: intoId });
}

// Every position's RCM (those with any), for the Explorer's RCM tab.
// rollupOnly: the whole rollup alone ({rollup}), the same counts without every worksheet.
export function getWorkspaceRcm({ within = null, rollupOnly = false } = {}) {
  const q = new URLSearchParams();
  if (within) q.set("within", within);
  if (rollupOnly) q.set("rollup_only", "true");
  const qs = q.toString();
  return request(`/api/maintenance/rcm${qs ? `?${qs}` : ""}`);
}

// An FMEA / RCM worksheet (Excel or CSV) added to a position's RCM. The
// preview writes nothing: what it would add (counts, a short tree), what's on
// the position already, rows skipped, errors and warnings, and the
// consequence / decision values found. The import only adds. ``options`` =
// { mapping, consequence_map, outcome_map, extra_columns }.
export function previewPositionRcmImport(positionId, file, sheet, headerRow, options) {
  return request(`/api/maintenance/positions/${positionId}/rcm/import/preview`, {
    method: "POST",
    body: excelForm(file, sheet, headerRow, { options }),
  });
}
export function importPositionRcm(positionId, file, sheet, headerRow, options) {
  return withEvent(
    request(`/api/maintenance/positions/${positionId}/rcm/import`, {
      method: "POST",
      body: excelForm(file, sheet, headerRow, { options }),
    }),
    "rcm_import"
  );
}

// A position's RCM (scope "below": it and everything inside it; "this": it alone).
export function getPositionRcm(positionId, scope = "below") {
  return request(`/api/maintenance/positions/${positionId}/rcm?scope=${encodeURIComponent(scope)}`);
}
const sendJson = (method) => (url, body) => request(url, {
  method, headers: { "Content-Type": "application/json" }, body: body === undefined ? undefined : JSON.stringify(body),
});
export function addPositionFunction(positionId, body) {
  return postJson(`/api/maintenance/positions/${positionId}/functions`, body);
}
// One function in full: its working (Markdown) and the PDFs attached to it.
export function getPositionFunction(id) {
  return request(`/api/maintenance/functions/${id}`);
}
export function updatePositionFunction(id, body) {
  return sendJson("PATCH")(`/api/maintenance/functions/${id}`, body);
}
export function removePositionFunction(id) {
  return sendJson("DELETE")(`/api/maintenance/functions/${id}`);
}
export function addFunctionalFailure(functionId, body) {
  return postJson(`/api/maintenance/functions/${functionId}/failures`, body);
}
export function updateFunctionalFailure(id, body) {
  return sendJson("PATCH")(`/api/maintenance/functional-failures/${id}`, body);
}
export function removeFunctionalFailure(id) {
  return sendJson("DELETE")(`/api/maintenance/functional-failures/${id}`);
}
// A functional failure results from `causeId`, a functional failure on a position
// inside its own (the same link from either end); unlinking is the reverse.
export function linkFunctionalFailureCause(id, causeId) {
  return postJson(`/api/maintenance/functional-failures/${id}/causes`, { cause_id: causeId });
}
export function unlinkFunctionalFailureCause(id, causeId) {
  return sendJson("DELETE")(`/api/maintenance/functional-failures/${id}/causes/${causeId}`);
}
// The RCM tab's drag and drop: one batch of arranging operations
// ([{do, args}]), checked on a copy of the workspace first and all or
// nothing. dryRun only checks. A refusal throws (status 422) with the
// answer in err.data ({detail, failed}); a move that needs to know what its
// tasks by use count there throws 409 with err.data.needs_choice ({op_index,
// position, tasks}): send the batch again with that operation's measurement.
// The answer's undo puts it back.
export function applyRcm(operations, { dryRun = false } = {}) {
  return postJson("/api/maintenance/rcm/apply", { operations, ...(dryRun ? { dry_run: true } : {}) });
}
// Under a functional failure, or (functionId, no functional failure) directly
// under a function with no functional failure yet; neither: under none.
export function assignFailureMode(id, functionalFailureId, functionId = null) {
  return postJson(`/api/maintenance/failure-modes/${id}/assign`,
    functionalFailureId ? { functional_failure_id: functionalFailureId } : { functional_failure_id: null, ...(functionId ? { function_id: functionId } : {}) });
}
// A position's FME(C)A worksheet as an Excel file (it and everything inside
// it). The route is the server's to offer: `hasFmeaExcel` says whether it
// does (asked once per session, with the one position's small sheet: a HEAD
// would answer 405, which the browser logs as an error; a 404 hides the button).
export const fmeaExcelUrl = (positionId) => `/api/maintenance/positions/${positionId}/fmea.xlsx`;
let fmeaExcel = null;
export async function hasFmeaExcel(positionId) {
  if (fmeaExcel != null) return fmeaExcel;
  try {
    const res = await authedFetch(`${fmeaExcelUrl(positionId)}?scope=this`);
    fmeaExcel = res.status !== 404;
    // Read the answer through, so the request ends (a body left unread stays open).
    await res.arrayBuffer().catch(() => {});
  } catch {
    fmeaExcel = false;
  }
  return fmeaExcel;
}
export async function getFmeaExcelBlob(positionId) {
  const res = await authedFetch(fmeaExcelUrl(positionId));
  if (!res.ok) throw new Error(res.status === 404 ? "Excel export isn't available on this server." : `The export failed (${res.status}). Try again.`);
  return res.blob();
}
// {hidden?, consequence?, decision?}: a key left out is left as it is; decision null clears it.
export function decideFailureMode(id, body) {
  return sendJson("PUT")(`/api/maintenance/failure-modes/${id}/decision`, body);
}
export function retireFailureMode(id) {
  return sendJson("DELETE")(`/api/maintenance/failure-modes/${id}`);
}
// A function's performance standards, as a list: one added ({text, parameter?,
// comparator?, value?, unit?, when?, source?}), one changed, one removed, the
// order set, and the old single text split (a proposal with no body or
// dry_run true; written from {standards: [{text, when?, source?}], dry_run: false}).
export function addFunctionStandard(functionId, body) {
  return postJson(`/api/maintenance/functions/${functionId}/standards`, body);
}
export function updateFunctionStandard(id, body) {
  return sendJson("PATCH")(`/api/maintenance/standards/${id}`, body);
}
export function removeFunctionStandard(id) {
  return sendJson("DELETE")(`/api/maintenance/standards/${id}`);
}
export function reorderFunctionStandards(functionId, standardIds) {
  return sendJson("PUT")(`/api/maintenance/functions/${functionId}/standards/order`, { standard_ids: standardIds });
}
export function splitFunctionStandard(functionId, body = {}) {
  return postJson(`/api/maintenance/functions/${functionId}/standards/split`, body);
}
// A failure mode's tasks (its decision's own first) and the tasks on its
// position, or above it, that could serve it too.
// How often to do a task: the interval calculators on an RCM task card (exact, free).
export function rcmOnConditionInterval(body) {
  return postJson("/api/maintenance/rcm/interval/on-condition", body);
}
export function rcmFailureFindingInterval(body) {
  return postJson("/api/maintenance/rcm/interval/failure-finding", body);
}
// What those calculators start from for a failure mode (its evidence, its position's failures).
// With taskId, task_cost too: what that task costs each time (typed, or from its LSA).
export function getFailureModeIntervalInputs(id, taskId = null) {
  return request(`/api/maintenance/failure-modes/${id}/interval-inputs${taskId ? `?task_id=${encodeURIComponent(taskId)}` : ""}`);
}
// Optimise… on a task (backend/maintenance/task_optimise.py): how often to do it, for each failure
// mode it prevents, from that mode's life model. body: failure_mode_id, model_type + model_id, the
// costs, pf_interval (+ pf_unit, act_time), target_unavailability. Reads only.
// A supporting task's impact fitted from its history (support_fit.py): k with its 90% two-sided range, or
// why it can't be estimated; `use` is what to save as its support. Reads only.
export function getSupportFit(taskId) {
  return request(`/api/maintenance/tasks/${encodeURIComponent(taskId)}/support-fit`);
}
export function optimiseTask(taskId, body = {}) {
  return postJson(`/api/maintenance/tasks/${encodeURIComponent(taskId)}/optimise`, body);
}
// What the task is worth against not doing it, over months from today (task_value.py; reads only).
export function taskValue(taskId, body = {}) {
  return postJson(`/api/maintenance/tasks/${encodeURIComponent(taskId)}/value`, body);
}
// A package's layered visits: a task every visit, one every k-th; the pattern now and the best (reads only).
export function packageLayered(packageId, { light = null, deep = null } = {}) {
  const q = new URLSearchParams();
  if (light) q.set("light_task_id", light);
  if (deep) q.set("deep_task_id", deep);
  const tail = q.toString() ? `?${q}` : "";
  return request(`/api/maintenance/packages/${encodeURIComponent(packageId)}/layered${tail}`);
}
// Its "Use every N": the task's interval, the analysis saved as the mode's evidence, a line in its notes.
export function useTaskOptimise(taskId, body = {}) {
  return postJson(`/api/maintenance/tasks/${encodeURIComponent(taskId)}/optimise/use`, body);
}
// The next dates a "how often" gives, worked out on the server by RePyability (nothing saved): body
// {rule, start?, after?, also?, count?, position_id?} (howOften.js previewFor builds it).
export function scheduleDates(body) {
  return postJson("/api/maintenance/schedule/dates", body);
}
// What a task's interval rests on ({rests_on: [{mode, model, analysis, use, moved}]}).
export function getTaskIntervalBasis(taskId) {
  return request(`/api/maintenance/tasks/${encodeURIComponent(taskId)}/interval-basis`);
}
// The tasks whose interval Optimise rests on each model ({tasks: {model id: [...]}}).
export function getModelTasks(ids) {
  return request(`/api/maintenance/model-tasks?model_ids=${encodeURIComponent(ids.join(","))}`);
}
// The workspace's hourly rates by trade ({rates: [{trade, rate, tasks}]}): they price each task's labour.
export function listTradeRates() {
  return request("/api/maintenance/trade-rates");
}
export function setTradeRate(trade, rate) {
  return sendJson("PUT")("/api/maintenance/trade-rates", { trade, rate });
}
export function getFailureModeTasks(id) {
  return request(`/api/maintenance/failure-modes/${id}/tasks`);
}
// Another task for the failure mode: {name, interval, unit, outcome?, instructions?}.
export function addFailureModeTask(id, body) {
  return postJson(`/api/maintenance/failure-modes/${id}/tasks`, body);
}
// The task also prevents that failure mode (its other links stay); and the reverse.
export function linkTaskFailureMode(taskId, modeId) {
  return postJson(`/api/maintenance/tasks/${taskId}/failure-modes/${modeId}`);
}
export function unlinkTaskFailureMode(taskId, modeId) {
  return sendJson("DELETE")(`/api/maintenance/tasks/${taskId}/failure-modes/${modeId}`);
}
export function addPastFitment(positionId, body) {
  return postJson(`/api/maintenance/positions/${positionId}/past-fitments`, body);
}
export function retireMaintenanceTask(id, reason) {
  return postJson(`/api/maintenance/tasks/${id}/retire`, { reason });
}
export function retireMaintenancePosition(id, reason) {
  return postJson(`/api/maintenance/positions/${id}/retire`, { reason });
}
// Delete… in a tree: a position, location or item with everything below it
// (retire with cascade: never refused, its history kept). The preview counts
// what would go and writes nothing; restoreTree undoes the latest delete.
const TREE_PATHS = { position: "positions", location: "locations", item: "items" };
export function deleteTreePreview(kind, id) {
  return postJson(`/api/maintenance/${TREE_PATHS[kind]}/${id}/retire`, { cascade: true, dry_run: true });
}
export function deleteTree(kind, id, reason = "") {
  return postJson(`/api/maintenance/${TREE_PATHS[kind]}/${id}/retire`, { cascade: true, reason });
}
export function restoreTree(kind, id) {
  return postJson(`/api/maintenance/${TREE_PATHS[kind]}/${id}/restore`, { cascade: true });
}
// A row of a position's RCM (a function, performance standard, functional
// failure or failure mode) deleted with everything under it: deleteRcmPreview
// counts what would go and writes nothing; restoreRcm undoes the latest delete.
const RCM_PATHS = { function: "functions", standard: "standards", functional_failure: "functional-failures", failure_mode: "failure-modes" };
export function deleteRcmPreview(kind, id) {
  return sendJson("DELETE")(`/api/maintenance/${RCM_PATHS[kind]}/${id}?cascade=true&dry_run=true`);
}
export function deleteRcm(kind, id) {
  return sendJson("DELETE")(`/api/maintenance/${RCM_PATHS[kind]}/${id}?cascade=true`);
}
export function restoreRcm(id) {
  return postJson(`/api/maintenance/rcm/${id}/restore`, {});
}
export function getMaintenanceLocation(id) {
  return request(`/api/maintenance/locations/${id}`);
}
export function updateMaintenanceLocation(id, body) {
  return patchJson(`/api/maintenance/locations/${id}`, body);
}
export function getPositionClasses() {
  return request("/api/maintenance/classes");
}
// unit: days (lives on the calendar, the default) or a counter's unit (hours, km) for lives by use.
export function getClassLifeData(positionClass, unit) {
  const q = new URLSearchParams({ position_class: positionClass });
  if (unit && unit !== "days") q.set("unit", unit);
  return request(`/api/maintenance/classes/life-data?${q}`);
}

export function addMaintenanceMeter(positionId, name, unit) {
  return postJson(`/api/maintenance/positions/${positionId}/meters`, { name, unit });
}
export function recordMaintenanceReading(meterId, value, on) {
  return postJson(`/api/maintenance/meters/${meterId}/readings`, { value, on });
}
export function getMaintenanceSettings() {
  return request("/api/maintenance/settings");
}
export function setMaintenanceSettings(body) {
  return patchJson("/api/maintenance/settings", body);
}

// Document links (http(s) only) on an item or position (target_id) or a class (position_class).
export function addMaintenanceDocument(body) {
  return postJson("/api/maintenance/documents", body);
}
export function removeMaintenanceDocument(id) {
  return request(`/api/maintenance/documents/${id}`, { method: "DELETE" });
}

// PDFs kept in the workspace, on the same targets as links: the request body is
// the file. Reading one needs the session, so the viewer shows it from a blob.
export function uploadMaintenanceDocument(target, file, { title = "", kind = "other" } = {}) {
  const q = new URLSearchParams({ ...target, title, kind, filename: file.name || "document.pdf" });
  return request(`/api/maintenance/documents/upload?${q}`, {
    method: "POST",
    headers: { "Content-Type": "application/pdf" },
    body: file,
  });
}
export async function getMaintenanceDocumentBlob(id) {
  const res = await authedFetch(`/api/maintenance/documents/${id}/file`);
  if (!res.ok) {
    throw new Error(res.status === 404 ? "This PDF isn't there any more. Refresh the page."
      : `The PDF didn't load (${res.status}). Try again.`);
  }
  const blob = await res.blob();
  return blob.type === "application/pdf" ? blob : new Blob([blob], { type: "application/pdf" });
}
export function setClassReplacementCost(positionClass, replacementCost) {
  return request("/api/maintenance/classes/replacement-cost", {
    method: "PUT", headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ position_class: positionClass, replacement_cost: replacementCost }),
  });
}

export function getPositionClass(name) {
  return request(`/api/maintenance/classes/one?position_class=${encodeURIComponent(name)}`);
}
export function setClassCosts(body) {
  return request("/api/maintenance/classes/costs", {
    method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body),
  });
}
// unit: days or a counter's unit; left out, a refit keeps the class's unit.
export function fitClassModel(positionClass, distribution = "weibull", unit) {
  return postJson("/api/maintenance/classes/fit", { position_class: positionClass, distribution, ...(unit ? { unit } : {}) });
}
export function decideProposal(id, accept, note = "") {
  return postJson(`/api/maintenance/proposals/${id}/${accept ? "accept" : "reject"}`, { note });
}

export function connectPositions(body) {
  return postJson("/api/maintenance/interfaces", body);
}
export function disconnectPositions(id) {
  return postJson(`/api/maintenance/interfaces/${id}/remove`, {});
}
export function createRedundancyGroup(body) {
  return postJson("/api/maintenance/groups", body);
}
export function setGroupDuty(groupId, positionId) {
  return postJson(`/api/maintenance/groups/${groupId}/duty`, { position_id: positionId });
}
export function retireRedundancyGroup(groupId) {
  return postJson(`/api/maintenance/groups/${groupId}/retire`, {});
}
// Rename a redundancy set, change k, mode or standby, add / remove members, or how a standby one
// takes over ({start_probability, dormancy}: "" clears one).
export function updateRedundancyGroup(groupId, body) {
  return patchJson(`/api/maintenance/groups/${groupId}`, body);
}
// The positions inside one and the redundancy sets among them (the Explorer's Redundancy pane).
export function getRedundancyInside(positionId) {
  return request(`/api/maintenance/positions/${positionId}/redundancy`);
}
export function getPositionImpact(id) {
  return request(`/api/maintenance/positions/${id}/impact`);
}
// body: {check: true} for what to ask first ({ask}); {arrangements} with the answers.
// ``signal``: lets the caller give up (ProductSummary's "Making…" times out).
export function generatePositionRbd(id, body = {}, { signal } = {}) {
  return request(`/api/maintenance/positions/${id}/rbd`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body || {}),
    ...(signal ? { signal } : {}),
  });
}

export function setWorkStatus(id, status, note = "") {
  return postJson(`/api/maintenance/work-orders/${id}/status`, { status, note });
}
export function logLabour(id, body) {
  return postJson(`/api/maintenance/work-orders/${id}/labour`, body);
}
export function addPartUsed(id, body) {
  return postJson(`/api/maintenance/work-orders/${id}/parts`, body);
}
export function addWorkCost(id, body) {
  return postJson(`/api/maintenance/work-orders/${id}/costs`, body);
}
export function checkWorkItem(id, index, done) {
  return postJson(`/api/maintenance/work-orders/${id}/checklist/${index}`, { done });
}
// A work package's work order line answered during the visit, saved at once:
// {state: todo | done | not_done (reason) | problem (finding)}. Returns the work order.
export function markWorkOrderLine(id, taskId, body) {
  return putJson(`/api/maintenance/work-orders/${id}/lines/${encodeURIComponent(taskId)}`, body);
}
export function removeWorkEntry(id) {
  return postJson(`/api/maintenance/work-entries/${id}/remove`, {});
}

export function addConditionPoint(positionId, body) {
  return postJson(`/api/maintenance/positions/${positionId}/condition-points`, body);
}
export function recordCondition(pointId, value, on) {
  return postJson(`/api/maintenance/condition-points/${pointId}/readings`, { value, on });
}

export function listMaintenanceParts({ itemClassId, manufacturerId } = {}) {
  const q = new URLSearchParams();
  if (itemClassId) q.set("item_class_id", itemClassId);
  if (manufacturerId) q.set("manufacturer_id", manufacturerId);
  const qs = q.toString();
  return request(`/api/maintenance/parts${qs ? `?${qs}` : ""}`);
}
export function createMaintenancePart(body) {
  return postJson("/api/maintenance/parts", body);
}
export function adjustMaintenanceStock(partId, body) {
  return postJson(`/api/maintenance/parts/${partId}/stock`, body);
}
export function setMaintenanceReorder(partId, body) {
  return postJson(`/api/maintenance/parts/${partId}/reorder-point`, body);
}
// A position's parts list (its bill of materials), and where the spares fall short.
export function getPositionParts(positionId) {
  return request(`/api/maintenance/positions/${positionId}/parts`);
}
export function addPositionPart(positionId, body) {
  return postJson(`/api/maintenance/positions/${positionId}/parts`, body);
}
export function updatePositionPart(listingId, body) {
  return patchJson(`/api/maintenance/position-parts/${listingId}`, body);
}
export function removePositionPart(listingId) {
  return request(`/api/maintenance/position-parts/${listingId}`, { method: "DELETE" });
}
export function getSparesCover(includeUnlisted = false) {
  return request(`/api/maintenance/spares?include_unlisted=${includeUnlisted ? "true" : "false"}`);
}

// ---- product structure: parts made of parts (#435) ----
export function getMaintenancePart(id) {
  return request(`/api/maintenance/parts/${id}`);
}
export function getPartStructure(id) {
  return request(`/api/maintenance/parts/${id}/structure`);
}
export function getPartWhereUsed(id) {
  return request(`/api/maintenance/parts/${id}/where-used`);
}
// {childId, quantity, ref}; each returns the structure.
export function addPartComponent(partId, { childId, quantity, ref }) {
  return postJson(`/api/maintenance/parts/${partId}/structure`, { child_id: childId, quantity, ref });
}
export function updatePartComponent(partId, childId, body) {
  return patchJson(`/api/maintenance/parts/${partId}/structure/${childId}`, body);
}
export function removePartComponent(partId, childId) {
  return request(`/api/maintenance/parts/${partId}/structure/${childId}`, { method: "DELETE" });
}
export function setPartLevel(partId, level) {
  return putJson(`/api/maintenance/parts/${partId}/level`, { level: level || "" });
}
export function getPartLevels() {
  return request("/api/maintenance/parts/levels");
}
// levels: names, top first; renamed: {old: new}.
export function setPartLevels(levels, renamed = {}) {
  return putJson("/api/maintenance/parts/levels", { levels, renamed });
}
// A dry run unless dryRun is false; levels null: every part becomes a position.
export function positionsFromStructure(partId, { parentId = null, levels = null, dryRun = true } = {}) {
  return postJson(`/api/maintenance/parts/${partId}/structure/positions`,
    { parent_id: parentId, levels, dry_run: dryRun });
}
// A BOM from CSV or Excel (sheet and header row for a workbook); a dry run unless dryRun is false.
// levelsByDepth: an indented BOM's levels name its parts' indenture levels from the workspace's list.
export function importBom(file, { dryRun = true, sheet, headerRow, levelsByDepth = false } = {}) {
  return request("/api/maintenance/parts/import-bom", {
    method: "POST",
    body: excelForm(file, sheet, headerRow, {
      dry_run: dryRun ? "true" : "false", ...(levelsByDepth ? { levels_by_depth: "true" } : {}),
    }),
  });
}

export function importMaintenanceSheet(file, dryRun) {
  const form = new FormData();
  form.append("file", file);
  form.append("dry_run", dryRun ? "true" : "false");
  return request("/api/maintenance/import", { method: "POST", body: form });
}

// The asset tree in a spreadsheet (backend/maintenance/hierarchy.py): the whole tree or one
// branch (positionId) as an Excel workbook or a CSV, and the same file back (a dry run unless
// dryRun is false; with any problem nothing is written).
export function downloadTreeSheet({ positionId = null, format = "xlsx" } = {}) {
  const q = new URLSearchParams({ format });
  if (positionId) q.set("position_id", positionId);
  return downloadFile(`/api/maintenance/hierarchy/export?${q}`, `Asset tree.${format}`);
}

export function importTreeSheet(file, dryRun = true) {
  const form = new FormData();
  form.append("file", file);
  form.append("dry_run", dryRun ? "true" : "false");
  return request("/api/maintenance/hierarchy/import", { method: "POST", body: form });
}

export function getClassEconomics(positionClass, { interval, unit, horizonYears, discountRate } = {}) {
  const q = new URLSearchParams({ position_class: positionClass });
  if (interval) q.set("interval", interval);
  if (unit) q.set("unit", unit);
  if (horizonYears) q.set("horizon_years", horizonYears);
  if (discountRate !== undefined && discountRate !== "") q.set("discount_rate", discountRate);
  return request(`/api/maintenance/classes/economics?${q}`);
}

// The class's failure forecast from the register (#407).
// serviceLevel / leadTimeDays (what-ifs for every spare) and reviewDays set its
// spares' stock levels (#31).
export function getClassForecast(positionClass, { period = "month", periods = 12, serviceLevel, leadTimeDays,
  reviewDays } = {}) {
  const q = new URLSearchParams({ position_class: positionClass, period, periods: String(periods) });
  if (serviceLevel) q.set("service_level", serviceLevel);
  if (leadTimeDays !== undefined && leadTimeDays !== null && leadTimeDays !== "") q.set("lead_time_days", leadTimeDays);
  if (reviewDays) q.set("review_days", reviewDays);
  return request(`/api/maintenance/classes/forecast?${q}`);
}
// Several classes' forecasts in one read: {forecasts: {class: forecast, or {error, detail}}}.
export function getClassForecasts(positionClasses, { period = "month", periods = 12 } = {}) {
  const q = new URLSearchParams({ period, periods: String(periods) });
  for (const c of positionClasses) q.append("position_class", c);
  return request(`/api/maintenance/classes/forecasts?${q}`);
}
// A catalogue part's fields, e.g. its stock-level settings (lead_time_days,
// service_level, repairable, turnaround_days; null clears one).
export function updateMaintenancePart(partId, body) {
  return patchJson(`/api/maintenance/parts/${partId}`, body);
}

export function addMeasurementPoint(positionId, body) {
  return postJson(`/api/maintenance/positions/${positionId}/points`, body);
}
// A counter on a location (an asset such as a generator set): it ages every position there.
export function addLocationMeasurementPoint(locationId, body) {
  return postJson(`/api/maintenance/locations/${encodeURIComponent(locationId)}/points`, body);
}
// A measurement point on an item: it travels with the item.
export function addItemMeasurementPoint(itemId, body) {
  return postJson(`/api/maintenance/items/${itemId}/points`, body);
}
// The measurement points on several positions and items at once (the
// Explorer's Measurements tab: a branch of the tree): {points, more}. Asked in
// batches so a big branch doesn't make one very long address.
export async function listMeasurementPoints({ positionIds = [], itemIds = [], locationIds = [] } = {}) {
  const BATCH = 80;
  const asks = [];
  for (let i = 0; i < Math.max(positionIds.length, itemIds.length, locationIds.length); i += BATCH) {
    const q = new URLSearchParams();
    const ps = positionIds.slice(i, i + BATCH), is = itemIds.slice(i, i + BATCH), ls = locationIds.slice(i, i + BATCH);
    if (ps.length) q.set("position_ids", ps.join(","));
    if (is.length) q.set("item_ids", is.join(","));
    if (ls.length) q.set("location_ids", ls.join(","));
    asks.push(request(`/api/maintenance/points?${q}`));
  }
  const got = await Promise.all(asks);
  return {
    points: got.flatMap((g) => g.points || []), more: got.some((g) => g.more),
    channels: got.flatMap((g) => g.channels || []),
    consumables: got.flatMap((g) => g.consumables || []),
  };
}
// A point's name, alarm limits (null clears one) or feed tag. Returns the point.
export function updateMeasurementPoint(pointId, body) {
  return patchJson(`/api/maintenance/points/${pointId}`, body);
}
// A position's measuring point to another position, with its readings (and any
// open alarm work order). Returns the point, with from_position_id and a note.
export function moveMeasurementPoint(pointId, positionId) {
  return postJson(`/api/maintenance/points/${encodeURIComponent(pointId)}/move`, { position_id: positionId });
}
// ``at`` (optional) is when it was read, e.g. "2026-10-19T10:14" (#264).
// One measurement point (its own page): latest reading, limits, status, rate or
// trend, and its recent readings with the struck-out ones marked.
export function getMeasurementPoint(pointId) {
  return request(`/api/maintenance/points/${encodeURIComponent(pointId)}`);
}
// Stop measuring at a point: it leaves the lists; its readings stay in the history.
export function retireMeasurementPoint(pointId, reason = "") {
  return postJson(`/api/maintenance/points/${encodeURIComponent(pointId)}/retire`, { reason });
}
// A consumable added at a position (salt into the pool): {qty, part_id | name and unit,
// on | at, cost?, note?}. A catalogue part comes out of stock where it's held. Returns
// {use_id, from_location, consumable: the position's row for it}.
export function recordConsumableUse(positionId, body) {
  return postJson(`/api/maintenance/positions/${encodeURIComponent(positionId)}/consumables`, body);
}
export function recordMeasurementReading(pointId, value, on, at) {
  return postJson(`/api/maintenance/points/${pointId}/readings`, at ? { value, at } : { value, on });
}
// Strike out a manual reading, or correct its value and/or date; each with a
// reason. Both return the point, its readings list marking what was changed.
export function voidMeasurementReading(readingId, reason) {
  return postJson(`/api/maintenance/readings/${readingId}/void`, { reason });
}
export function correctMeasurementReading(readingId, { value, on, at, reason }) {
  return postJson(`/api/maintenance/readings/${readingId}/correct`, at ? { value, at, reason } : { value, on, reason });
}

// ---- signal channels (Reliafy Maintenance): vibration and other sensors that send snapshots ----

export function listSignalChannels({ positionId, itemId } = {}) {
  const q = new URLSearchParams();
  if (positionId) q.set("position_id", positionId);
  if (itemId) q.set("item_id", itemId);
  return request(`/api/maintenance/signals/channels?${q}`);
}
export function createSignalChannel(body) {
  return postJson("/api/maintenance/signals/channels", body);
}
export function getSignalChannel(id, snapshots = 500) {
  return request(`/api/maintenance/signals/channels/${id}?snapshots=${snapshots}`);
}
// Several snapshots' spectra for one axis, thinned to `maxPoints` keeping the peaks.
export function getSignalSpectra(channelId, ids, { axis, maxPoints = 700, fMin, fMax } = {}) {
  const q = new URLSearchParams({ ids: ids.join(","), max_points: String(maxPoints) });
  if (axis) q.set("axis", axis);
  if (fMin !== undefined && fMin !== null) q.set("f_min", String(fMin));
  if (fMax !== undefined && fMax !== null) q.set("f_max", String(fMax));
  return request(`/api/maintenance/signals/channels/${channelId}/spectra?${q}`);
}
// What a band would have read at every stored snapshot (nothing is saved).
export function previewSignalBand(channelId, { low, high, axis, unit = "Hz" }) {
  const q = new URLSearchParams({ low: String(low), high: String(high), unit });
  if (axis) q.set("axis", axis);
  return request(`/api/maintenance/signals/channels/${channelId}/band-preview?${q}`);
}
export function addSignalBand(channelId, body) {
  return postJson(`/api/maintenance/signals/channels/${channelId}/bands`, body);
}
export function removeSignalBand(pointId) {
  return postJson(`/api/maintenance/signals/bands/${pointId}/remove`, {});
}
// Change a band: name and limits in place; a new range starts a new version from now.
export function updateSignalBand(pointId, body) {
  return patchJson(`/api/maintenance/signals/bands/${pointId}`, body);
}
// Add one snapshot from the app (a device uses the ingest route).
export function addSignalSnapshot(body) {
  return postJson("/api/maintenance/signals/snapshots", body);
}
export function updateSignalChannel(channelId, body) {
  return patchJson(`/api/maintenance/signals/channels/${channelId}`, body);
}
// What the workspace's snapshots use, and the soft warning level (nothing is deleted).
export function getSignalStorage() {
  return request("/api/maintenance/signals/storage");
}
export function setSignalStorageCap(capMb) {
  return putJson("/api/maintenance/signals/storage-cap", { cap_mb: capMb });
}

// ---- item classes and the manufacturer register (Reliafy Maintenance; optional) ----

function putJson(url, body) {
  return request(url, { method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
}
export function getItemClasses() {
  return request("/api/maintenance/item-classes");
}
export function getItemClass(id) {
  return request(`/api/maintenance/item-classes/${id}`);
}
// An item class's fleet: every position whose fitted item is of the class (or a class inside it),
// each with its risk now from the condition and life model linked to its position. `within` (a
// position id: one asset's tree): only the members inside it, counted by the server.
export function getClassFleet(id, within = null) {
  const q = within ? `?within=${encodeURIComponent(within)}` : "";
  return request(`/api/maintenance/item-classes/${encodeURIComponent(id)}/fleet${q}`);
}
// One position's risk now: its row as a class's fleet gives it, with its curves when it is scored
// (`member`, null with nothing fitted: `why`), and the condition and life model that scores it
// (`model`, null with none linked). Whatever its item's class.
// ``curves`` false: the numbers alone (the Summary's status badge), not the charts' curves.
export function getPositionCondition(id, { curves = true } = {}) {
  return request(`/api/maintenance/positions/${encodeURIComponent(id)}/condition${curves ? "" : "?curves=false"}`);
}
// The Explorer's Condition monitoring tab on a node (a position or a place) with positions below
// it: every one of them with condition monitoring, its risk now and its life left, the node's own
// first, each with where it lives (`subject`). `within`: the asset opened (?root=).
export function getConditionBelow(id, within = null) {
  const q = within ? `?within=${encodeURIComponent(within)}` : "";
  return request(`/api/maintenance/condition-below/${encodeURIComponent(id)}${q}`);
}
// The Explorer's Summary counts on a node: its own (`here`) and below it at any depth (`inside`):
// positions, fitted items, tasks, failure modes, models, failure reports. `within`: as above.
export function getRollup(id, within = null) {
  const q = within ? `?within=${encodeURIComponent(within)}` : "";
  return request(`/api/maintenance/rollup/${encodeURIComponent(id)}${q}`);
}
export function createItemClass(body) {
  return postJson("/api/maintenance/item-classes", body);
}
export function updateItemClass(id, body) {
  return patchJson(`/api/maintenance/item-classes/${id}`, body);
}
export function retireItemClass(id, reason = "") {
  return postJson(`/api/maintenance/item-classes/${id}/retire`, { reason });
}
// An item or part's class (null takes it away).
export function assignItemClass(targetId, itemClassId) {
  return postJson("/api/maintenance/item-classes/assign", { target_id: targetId, item_class_id: itemClassId || null });
}
// A taxonomy as CSV or JSON text; a dry run unless dryRun is false.
export function importItemClasses({ format, text, dryRun = true, source }) {
  return postJson("/api/maintenance/item-classes/import", { format, text, dry_run: dryRun, source });
}
export function loadStarterItemClasses(dryRun = true) {
  return postJson("/api/maintenance/item-classes/starter", { dry_run: dryRun });
}
export function downloadItemClasses(format = "csv") {
  return downloadFile(`/api/maintenance/item-classes/export?format=${format}`, `item-classes.${format}`);
}
export function setItemAttributes(itemId, values) {
  return putJson(`/api/maintenance/items/${itemId}/attributes`, { values });
}
export function setItemPart(itemId, partId) {
  return putJson(`/api/maintenance/items/${itemId}/part`, { part_id: partId || null });
}
export function listManufacturers() {
  return request("/api/maintenance/manufacturers");
}
export function createManufacturer(body) {
  return postJson("/api/maintenance/manufacturers", body);
}
export function updateManufacturer(id, body) {
  return patchJson(`/api/maintenance/manufacturers/${id}`, body);
}
export function mergeManufacturers(id, intoId) {
  return postJson(`/api/maintenance/manufacturers/${id}/merge`, { into_id: intoId });
}
export function matchManufacturer(text) {
  return request(`/api/maintenance/manufacturers/match?text=${encodeURIComponent(text)}`);
}
// An item or part's maker in the register (null unlinks it).
export function linkManufacturer(targetId, manufacturerId) {
  return postJson("/api/maintenance/manufacturers/link", { target_id: targetId, manufacturer_id: manufacturerId || null });
}
export function linkManufacturersByName(dryRun = true) {
  return postJson("/api/maintenance/manufacturers/link-by-name", { dry_run: dryRun });
}

// ---- conditions: what things are exposed to (Reliafy Maintenance; optional) ----

export function getConditions() {
  return request("/api/maintenance/conditions");
}
export function getCondition(id) {
  return request(`/api/maintenance/conditions/${id}`);
}
export function createCondition(body) {
  return postJson("/api/maintenance/conditions", body);
}
export function updateCondition(id, body) {
  return patchJson(`/api/maintenance/conditions/${id}`, body);
}
export function retireCondition(id, reason = "") {
  return postJson(`/api/maintenance/conditions/${id}/retire`, { reason });
}
// A location's, position's, item's or connection's conditions: apply (value, note),
// exclude (note) or remove one; each returns the target's conditions.
export function setTargetCondition(targetId, { conditionId, action = "apply", value, note }) {
  return postJson(`/api/maintenance/conditions/of/${targetId}`, { condition_id: conditionId, action, value, note });
}
// A register as CSV or JSON text; a dry run unless dryRun is false.
export function importConditions({ format, text, dryRun = true, source }) {
  return postJson("/api/maintenance/conditions/import", { format, text, dry_run: dryRun, source });
}
export function downloadConditions(format = "csv") {
  return downloadFile(`/api/maintenance/conditions/export?format=${format}`, `conditions.${format}`);
}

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

export function getJointUnit(id, unitId) {
  return request(`/api/joint/models/${encodeURIComponent(id)}/units/${encodeURIComponent(unitId)}`);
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

export function downloadModelPython(kind, id) {
  const path = PYTHON_EXPORT_PATHS[kind];
  if (!path) return Promise.reject(new Error(`No Python download for ${kind} models.`));
  return withEvent(downloadFile(path(encodeURIComponent(id)), "model.py"), "model_export_python");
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

// ---- Maintainability prediction ------------------------------------------------
// Modelling › Maintainability prediction: the calculator (saves nothing), the
// saved predictions, and a product's parts list as lines to fill in.

const json = (body) => ({ headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });

export function analyseMaintainability(inputs) {
  return request("/api/maintainability/analyse", { method: "POST", ...json(inputs) });
}

export function listMaintainabilityPredictions() {
  return request("/api/maintainability/predictions");
}

export function getMaintainabilityPrediction(id) {
  return request(`/api/maintainability/predictions/${encodeURIComponent(id)}`);
}

export function saveMaintainabilityPrediction(name, inputs) {
  return request("/api/maintainability/predictions", { method: "POST", ...json({ name, inputs }) });
}

export function renameMaintainabilityPrediction(id, name) {
  return request(`/api/maintainability/predictions/${encodeURIComponent(id)}`, { method: "PATCH", ...json({ name }) });
}

export function deleteMaintainabilityPrediction(id) {
  return request(`/api/maintainability/predictions/${encodeURIComponent(id)}`, { method: "DELETE" });
}

// A product's lowest-level parts as lines (Reliafy Maintenance), with the
// failure rates of a saved reliability prediction for it when there is one.
export function getProductMaintainabilityLines(productId) {
  return request(`/api/maintainability/products/${encodeURIComponent(productId)}/lines`);
}

// Work packages (Reliafy Maintenance; the Explorer's LSA tab): tasks done
// together on one visit, one work order per visit. A scope ({position_id} or
// {location_id}) lists those there or inside it, or holding a task there.
const qs = (params = {}) => {
  const q = new URLSearchParams();
  for (const [k, v] of Object.entries(params)) if (v !== undefined && v !== null && v !== "") q.set(k, String(v));
  const s = q.toString();
  return s ? `?${s}` : "";
};
// ---- field reports: notes, photos and sound sent from the field -------------------------
export function listFieldReports(scope = {}) {
  return request(`/api/maintenance/captures${qs(scope)}`);
}
export function getFieldReport(id) {
  return request(`/api/maintenance/captures/${encodeURIComponent(id)}`);
}
// An attachment's bytes (a photo: size "thumb" or "full"), for an object URL.
export async function getFieldReportMediaBlob(id, mediaId, size = "full") {
  const res = await authedFetch(`/api/maintenance/captures/${encodeURIComponent(id)}/media/${encodeURIComponent(mediaId)}?size=${size}`);
  if (!res.ok) throw new Error(`The attachment failed to load (${res.status})`);
  return res.blob();
}
export function setFieldReportStatus(id, status, note = "") {
  return request(`/api/maintenance/captures/${encodeURIComponent(id)}/status`, {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ status, note }),
  });
}
export function keepFieldReport(id, keep) {
  return request(`/api/maintenance/captures/${encodeURIComponent(id)}/keep`, {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ keep }),
  });
}
export function deleteFieldReport(id) {
  return request(`/api/maintenance/captures/${encodeURIComponent(id)}`, { method: "DELETE" });
}

export function listPackages(scope = {}) {
  return request(`/api/maintenance/packages${qs(scope)}`);
}
export function getPackage(id) {
  return request(`/api/maintenance/packages/${encodeURIComponent(id)}`);
}
// Drafts from the tasks in no package (nothing saved); with weekday, the longer
// cadences are layers on the shortest.
export function proposePackages(scope = {}, weekday = null) {
  return request(`/api/maintenance/packages/propose${qs({ ...scope, weekday })}`);
}
// Several at once, all or nothing: [{ref?, ...a create's fields}], a layer's parent_id "@<ref>".
export function createPackages(packages) {
  return postJson("/api/maintenance/packages/batch", { packages });
}
export function createPackage(body) {
  return postJson("/api/maintenance/packages", body);
}
export function addPackageTask(id, body) {
  return postJson(`/api/maintenance/packages/${encodeURIComponent(id)}/tasks`, body);
}
export function removePackageTask(id, taskId) {
  return request(`/api/maintenance/packages/${encodeURIComponent(id)}/tasks/${encodeURIComponent(taskId)}`, { method: "DELETE" });
}
// Change a package: name, timing (timing, every, unit, weekday, nth, day, clear_pattern),
// tolerance (tolerance, tolerance_unit; 0 removes it), trade, notes, or its tasks' visit
// rules (tasks: [{task_id, visit_rule, every_nth?, suppresses}]). Answers the package.
export function updatePackage(id, body) {
  return request(`/api/maintenance/packages/${encodeURIComponent(id)}`, {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body || {}),
  });
}
// change: pause ({reason, until?, full_visit?}), resume, retire ({reason?}) or restore.
// Raise one package's next visit now, on its own: {work_order, raised, lines_added, package}.
export function raisePackageVisit(id) {
  return postJson(`/api/maintenance/packages/${encodeURIComponent(id)}/raise`, {});
}

export function changePackage(id, change, body = {}) {
  return postJson(`/api/maintenance/packages/${encodeURIComponent(id)}/${change}`, body);
}
// Every task on a position or place and below it, one row each (the LSA tab's table).
export function getTaskTable(scope = {}) {
  return request(`/api/maintenance/task-table${qs(scope)}`);
}
// One task's LSA page: the task with its resources (what doing it needs), the
// failure modes it serves, and the points, channels and parts its lines can pick from.
export function getTaskLsa(id) {
  return request(`/api/maintenance/tasks/${encodeURIComponent(id)}/lsa`);
}

// Life models on positions (the Explorer's Modelling tab): every model attached to a
// position in the tree, described (kind, headline numbers, quality, what uses it).
// ?position_ids= (only these) and ?within= (one asset's positions only), as given.
function positionsQuery(positionIds, within) {
  const q = new URLSearchParams();
  if (positionIds?.length) q.set("position_ids", positionIds.join(","));
  if (within) q.set("within", within);
  const text = q.toString();
  return text ? `?${text}` : "";
}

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

// ---- The reliability data library under Models -------------------------------------------
export function getLibrarySources() {
  return request("/api/library/sources");
}
export function getLibraryRecord(recordId) {
  return request(`/api/library/records/${encodeURIComponent(recordId)}`);
}
// A covariate model's inputs (NSWC-11, ALT or PH; the same shape for each): {binding, inputs, open}.
export function getBindingInputs(binding) {
  return request("/api/rbds/binding-inputs", {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ binding }),
  });
}
// A diagram's blocks with covariates left open at their positions: each one's open inputs, the
// value each takes and where it came from, and what's missing.
export function getBoundBlocks(graph) {
  return request("/api/rbds/bound-blocks", {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ graph }),
  });
}
// Every covariate a mission phase of this (unsaved) diagram can set: {rows: [{name, role, unit, kind,
// choices, blocks}], problems}. The same list the Explorer's tree hangs under each phase.
export function getPhaseCovariates(graph) {
  return request("/api/rbds/phases/covariates", {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ graph }),
  });
}
// A record's rate under its covariates (any library record: a pipe's length, the clock, the demands
// a year, a handbook part's environment and quality, an NSWC-11 model's conditions), or a
// component's chance of failing over a period: {ok, result, warnings} or {ok: false, problems, missing}.
export function evaluateLibraryRecord(recordId, covariates) {
  return request(`/api/library/records/${encodeURIComponent(recordId)}/evaluate`, {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ covariates }),
  });
}
// The components of a source (NRC/INL: an equipment type in one pooling group, its failure modes together).
export function getLibraryComponents(source, q) {
  const params = new URLSearchParams();
  if (source) params.set("source", source);
  if (q) params.set("q", q);
  const s = params.toString();
  return request(`/api/library/components${s ? `?${s}` : ""}`);
}
export function getLibraryComponent(componentId) {
  return request(`/api/library/components/${encodeURIComponent(componentId)}`);
}
// A record saved as a model in the user's models (a rate → an exponential, cited), under its
// covariates ({key: value}: a pipe's length, the clock and running hours, the demands a year...).
// ``lengthFt`` is the pipe's length by its old name.
export function createModelFromLibrary(recordId, name, lengthFt = null, covariates = null) {
  return request("/api/models/from-library", {
    method: "POST", headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      record_id: recordId, ...(name ? { name } : {}), ...(lengthFt != null ? { length_ft: lengthFt } : {}),
      ...(covariates && Object.keys(covariates).length ? { covariates } : {}),
    }),
  });
}
// The records behind the user's latest models from the library.
export function getLibraryUsed() {
  return request("/api/library/used");
}
// A saved dataset fitted with a library record as the prior: previewed, or saved with save true.
export function fitDatasetWithPrior(body) {
  return request("/api/models/fit-with-prior", {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body),
  });
}

// A record of one of the user's earlier libraries (backend/library/user.py) taken out of it.
export function removeLibraryRecord(libraryId, recordId) {
  return request(`/api/library/mine/${encodeURIComponent(libraryId)}/records/${encodeURIComponent(recordId)}`,
    { method: "DELETE" });
}

// Missions (rbd_missions.py): named phased missions on an RBD, each phase with its duration, the
// blocks it doesn't need, vote counts and Use / Environment covariate values. A position has the
// missions of the RBDs linked to it (never a parent's).
export function listPositionMissions(positionIds, { within = null } = {}) {
  return request(`/api/maintenance/position-missions${positionsQuery(positionIds, within)}`);
}
const missionPath = (rbdId, missionId = null) =>
  `/api/rbds/${encodeURIComponent(rbdId)}/missions${missionId ? `/${encodeURIComponent(missionId)}` : ""}`;
const asJson = (method, body) => ({ method, headers: { "Content-Type": "application/json" }, body: JSON.stringify(body || {}) });
// One mission in full: its phases, the blocks and vote nodes, every covariate its phases can set.
export function getMission(rbdId, missionId) {
  return request(missionPath(rbdId, missionId));
}
export function createMission(rbdId, { name = null, phases = null } = {}) {
  return request(missionPath(rbdId), asJson("POST", { ...(name ? { name } : {}), ...(phases ? { phases } : {}) }));
}
// A new mission on a position with an RBD of its own, built from what's inside it: {rbd, mission, notes, placeholders}.
// linkId: one of the position's model rows to fly it on (an RBD copied, or its model in use as the one block).
// The Missions tab's form adds: `tree` (built from the positions inside, in series where nothing
// says what's redundant), `setup` ({start, calendar, from}) and `length` ({value, unit}: its first phase).
// `counts` ({Landings: 50}): what that first phase counts besides time.
export function createPositionMission(positionId, { name = null, linkId = null, tree = false, setup = null, length = null, counts = null } = {}) {
  return request(`/api/maintenance/positions/${encodeURIComponent(positionId)}/missions`,
    asJson("POST", { ...(name ? { name } : {}), ...(linkId ? { link_id: linkId } : {}), ...(tree ? { tree: true } : {}),
      ...(setup ? { setup } : {}), ...(length ? { length } : {}), ...(counts && Object.keys(counts).length ? { counts } : {}) }));
}
// The measures besides time (landings, starts) a new mission's phases would count, for the New mission
// form: {measures: [as written]}. linkId / tree as createPositionMission takes them.
export function getMissionMeasures(positionId, { linkId = null, tree = false } = {}) {
  const q = new URLSearchParams({ ...(linkId ? { link_id: linkId } : {}), ...(tree ? { tree: "true" } : {}) }).toString();
  return request(`/api/maintenance/positions/${encodeURIComponent(positionId)}/mission-measures${q ? `?${q}` : ""}`);
}
// A mission built from a position's tree (or its model in use) after a position's model in use changed:
// each such block takes the model in use now, the phases kept. {rbd, mission, refreshed: [{label, was, now}], added}.
export function refreshPositionMission(positionId, rbdId) {
  return request(`/api/maintenance/positions/${encodeURIComponent(positionId)}/missions/${encodeURIComponent(rbdId)}/refresh`,
    { method: "POST" });
}
// A mission's two answers over its whole phased length (the chance of completing it, the failures
// to expect), its calendar, starting state, plan and what it assumed (mission_answers.py).
// `body` (optional): {from: "new" | "today"}, a starting state to work it out from, unsaved.
export function missionAnswers(rbdId, missionId, body = null) {
  return request(`${missionPath(rbdId, missionId)}/answers`, body ? asJson("POST", body) : { method: "POST" });
}
// A product design's mission flown on each item built from it, each from its own ages (#909):
// {design: {chance}, items: [{rbd_id, position_id, top_position_id, serial, name, chance, start, renewed, message}],
// all_together: {chance, note} | null, notes}. Operators only.
export function missionBuiltItems(rbdId, missionId) {
  return request(`${missionPath(rbdId, missionId)}/built`, { method: "POST" });
}
// {name?, phases?, setup?, expected_updated_at?}
export function updateMission(rbdId, missionId, body) {
  return request(missionPath(rbdId, missionId), asJson("PUT", body));
}
export function deleteMission(rbdId, missionId) {
  return request(missionPath(rbdId, missionId), { method: "DELETE" });
}
// The chance of completing it, per phase, and each phase's weakest block; `phases`: unsaved edits.
// `start` (a plain life model's mission): an unsaved starting age, {age}, "now" or "new".
// ``from``: "today" works it out from the blocks' ages now (the starting state shown), as …/answers does.
export function calculateMission(rbdId, missionId, phases = null, { start, from, whatIf } = {}) {
  return request(`${missionPath(rbdId, missionId)}/calculate`,
    asJson("POST", { ...(phases ? { phases } : {}), ...(start !== undefined ? { start } : {}), ...(from ? { from } : {}),
      ...(whatIf ? { what_if: whatIf } : {}) }));
}

// ---- Libraries (backend/routers/libraries.py): the user's own libraries of data and models,
// shared with workspaces or published, beside the built-in handbooks. Reads work signed out
// (public libraries only); writes need sign-in.
const libsPath = (id = null, rest = "") =>
  `/api/libraries${id ? `/${encodeURIComponent(id)}` : ""}${rest}`;
const libEntryPath = (id, entryId, rest = "") => libsPath(id, `/entries/${encodeURIComponent(entryId)}${rest}`);
// {libraries: [card], signed_in, workspace_id, licences: [{id, name}]}
export function listLibraries() {
  return request(libsPath());
}
// {entries: [entry + library], builtin: [card]}; type "data" | "model".
export function listLibraryEntries(type, q = "") {
  const params = new URLSearchParams();
  if (type) params.set("type", type);
  if (q) params.set("q", q);
  const s = params.toString();
  return request(`${libsPath(null, "/entries")}${s ? `?${s}` : ""}`);
}
export function getLibrary(id) {
  return request(libsPath(id));
}
export function getLibraryEntry(id, entryId) {
  return request(libEntryPath(id, entryId));
}
// {name, description?, source?, citation?, notes?}
export function createLibrary(body) {
  return request(libsPath(), asJsonBody("POST", body));
}
export function updateLibrary(id, changes) {
  return request(libsPath(id), asJsonBody("PATCH", changes));
}
// {visibility, workspaces?, licence?, source?, citation?, rights_confirmed?}
export function setLibraryVisibility(id, body) {
  return request(libsPath(id, "/visibility"), asJsonBody("PUT", body));
}
export function deleteLibrary(id) {
  return request(libsPath(id), { method: "DELETE" });
}
// {dataset_id} or {model_id, collection}: a snapshot of it now. -> {entry, library}
export function addLibraryEntry(id, body) {
  return request(libsPath(id, "/entries"), asJsonBody("POST", body));
}
export function removeLibraryEntry(id, entryId) {
  return request(libEntryPath(id, entryId), { method: "DELETE" });
}
export function refreshLibraryEntry(id, entryId) {
  return request(libEntryPath(id, entryId, "/refresh"), asJsonBody("POST", {}));
}
// {name?, with_dataset?} -> {dataset: {id, name, url, reused} | null, model: {id, name, url} | null}
export function copyLibraryEntry(id, entryId, body = {}) {
  return request(libEntryPath(id, entryId, "/use"), asJsonBody("POST", body));
}
function asJsonBody(method, body) {
  return { method, headers: { "Content-Type": "application/json" }, body: JSON.stringify(body || {}) };
}

// How a position runs (its operating plan; operatingPlan.js has the shape). A position's or an
// item's (an item runs as the position it's fitted to); `root`: the asset opened, so a plan
// above it is never used.
export function getOperatingPlan(kind, id, root = null) {
  return request(`/api/maintenance/${kind === "item" ? "items" : "positions"}/${id}/operating-plan${root ? `?root=${encodeURIComponent(root)}` : ""}`);
}
// The Explorer's Operations tab in one read: each position's duty (its own, or the one it takes
// from above it), other use, shutdown and outage windows (own and inherited) and time zone, inside
// `root` (the asset opened).
export function getOperations(root = null) {
  return request(`/api/maintenance/operations${root ? `?root=${encodeURIComponent(root)}` : ""}`);
}
// A planned outage on a position: {start?, until?, reason}. Back in service ends it.
export function takeOutOfService(positionId, body) {
  return postJson(`/api/maintenance/positions/${positionId}/out-of-service`, body);
}
export function backInService(positionId) {
  return postJson(`/api/maintenance/positions/${positionId}/back-in-service`, {});
}
// The forecast for a position and everything inside it (inside `root`, the asset opened): tasks on
// dates, work per period, expected failures and cost with a 90% range, and what each rests on.
export function getPositionForecast(positionId, { root = null, period = "month", periods = 12 } = {}) {
  const q = new URLSearchParams({ period, periods: String(periods) });
  if (root) q.set("root", root);
  return request(`/api/maintenance/positions/${positionId}/forecast?${q}`);
}
// A forecast's details (the Explorer's Forecast rows and Forecast…): `q` {root?, basis? (calendar |
// hours), period?, months?, end?, hours?, every?, reading?, task_id?, package_id?}
// (forecastDetails.js detailsQuery builds it).
export function getForecastDetails(positionId, q = {}) {
  const p = new URLSearchParams(Object.entries(q).filter(([, v]) => v != null && v !== "").map(([k, v]) => [k, String(v)]));
  return request(`/api/maintenance/positions/${encodeURIComponent(positionId)}/forecast/details?${p}`);
}
// {plan, name?, time_zone?, from?, notes?}: how it runs from a date (default today).
export function setOperatingPlan(positionId, body) {
  return putJson(`/api/maintenance/positions/${positionId}/operating-plan`, body);
}
export function endOperatingPlan(positionId, until = null) {
  return postJson(`/api/maintenance/positions/${positionId}/operating-plan/end`, until ? { until } : {});
}

// ---- Two clocks (hours and starts, cycles, landings...) ---------------------
// A life on two clocks at a usage rate (its second clock per unit of the first): a saved model, or a
// fresh fit's at_rate_path. { rate, times?, reliability? } → B-lives with 90% lower
// bounds, the curve with its band, the sentence.
export function modelAtRate(modelId, body) {
  return request(`/api/models/${modelId}/at-rate`, { method: "POST", body: JSON.stringify(body || {}),
    headers: { "Content-Type": "application/json" } });
}

// Correlated lives: the joint reliability at one time per life, from the fit's (or the saved
// model's) ``functions.joint_path``.
export function jointReliability(path, at) {
  return request(path, { method: "POST", body: JSON.stringify({ at }),
    headers: { "Content-Type": "application/json" } });
}

export function fitAtRate(path, body) {
  return request(path, { method: "POST", body: JSON.stringify(body || {}),
    headers: { "Content-Type": "application/json" } });
}

// The Explorer: a row on a life on two clocks given its own usage rate
// (null: back to the position's operating plan's).
export function setPositionModelUsageRate(linkId, usageRate) {
  return request(`/api/maintenance/position-models/${linkId}/usage-rate`, { method: "PUT",
    body: JSON.stringify({ usage_rate: usageRate }), headers: { "Content-Type": "application/json" } });
}

// Spares for the year (Nov 2026): every part a failure or a task uses in a scope (id: a position
// and what's inside it, within root; a location; a class; a product: its items, or fleetSize new
// ones when none is built), one row each. Also over MCP: maintenance get.spares_year.
function sparesYearQuery({ id, root, months, serviceLevel, fleetSize, hoursPerDay, leaveOut } = {}) {
  const q = new URLSearchParams();
  if (id) q.set("id", id);
  if (root) q.set("root", root);
  if (months) q.set("months", String(months));
  if (serviceLevel) q.set("service_level", serviceLevel);
  if (fleetSize) q.set("fleet_size", String(fleetSize));
  if (hoursPerDay) q.set("hours_per_day", String(hoursPerDay));
  if (leaveOut?.length) q.set("leave_out", leaveOut.join(","));
  return q;
}
export function getSparesYear(opts = {}) {
  return request(`/api/maintenance/spares-year?${sparesYearQuery(opts)}`);
}
export async function getSparesYearCsv(opts = {}) {
  const q = sparesYearQuery(opts);
  q.set("format", "csv");
  const res = await authedFetch(`/api/maintenance/spares-year?${q}`);
  if (!res.ok) throw new Error(`The export failed (${res.status}). Try again.`);
  return res.blob();
}
// A package's next visit: its parts against usable stock and lead time; leaveOut: task ids off the visit.
export function getPackageParts(packageId, { leaveOut } = {}) {
  const q = new URLSearchParams();
  if (leaveOut?.length) q.set("leave_out", leaveOut.join(","));
  return request(`/api/maintenance/packages/${packageId}/parts?${q}`);
}
// A stock count: {location_id, counted, on, by?, reason?}: what was on the shelf on the day counted.
export function countMaintenanceStock(partId, body) {
  return postJson(`/api/maintenance/parts/${partId}/count`, body);
}

// The organisation's diagnostic bundle (local accounts, administrators): a zip
// of redacted logs, versions and health checks. Nothing is sent anywhere.
export function downloadDiagnostics() {
  return downloadFile("/api/org/diagnostics", "reliafy-diagnostics.zip");
}
// Where a saved non-repairable model is used, by its id ({rbds, fleets, analyses, positions|null}).
export function getModelUsedIn(id) {
  return request(`/api/models/${encodeURIComponent(id)}/used-in`);
}
