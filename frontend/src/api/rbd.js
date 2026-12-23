import { downloadFile, request, withEvent } from "./core.js";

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
// ``periods``: how many simulated periods the diagram's own answer counted its guarantee on, so both say the same.
export function compareRbds(graph, otherId, { name = null, otherName = null, tMax = null, periods = null } = {}) {
  return request("/api/rbds/compare", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      graph,
      other_id: otherId,
      name,
      other_name: otherName,
      t_max: tMax ?? null,
      periods: periods ?? null,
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

// The time (and band) a saved diagram's shared pages and report sections show it at, and who kept it.
export function getRbdCalc(id) {
  return request(`/api/rbds/${id}/calc`);
}

// "Use for shared pages and reports": keep this time (and band) for them.
export function setRbdCalc(id, evaluateAt, band = null) {
  return request(`/api/rbds/${id}/calc`, {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ evaluate_at: evaluateAt, band }),
  });
}
