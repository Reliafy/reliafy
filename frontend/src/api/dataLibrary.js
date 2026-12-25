import { positionsQuery, request } from "./core.js";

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
