import { authedFetch, excelForm, fmeaExcelUrl, postJson, request, sendJson, withEvent } from "../core.js";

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
