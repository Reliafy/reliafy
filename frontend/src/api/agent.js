import { authHeaders, request, workspaceHeaders } from "./core.js";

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
