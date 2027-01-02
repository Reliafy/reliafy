import { useEffect, useState } from "react";
import { useNavigate, useParams } from "react-router-dom";
import LoadFailed from "../components/LoadFailed.jsx";
import { cancelRbdJob, downloadRbdRun, getRbdRun, listRbdRuns, rerunRbdRun } from "../api.js";
import PageHeader from "../components/ui/PageHeader.jsx";
import Chip from "../components/ui/Chip.jsx";
import { ResultDetails } from "../components/ui/ResultSummary.jsx";
import RunsKept from "../components/RunsKept.jsx";
import { isNotFound } from "../components/loadFailed.js";
import { AvailabilityView } from "../components/RbdCalculator.jsx";
import { hoursPerUnit } from "../components/rbdModelText.js";
import { windowLabelOf } from "../features/rbd/calculator/calcInputs.js";
import { pctDigits } from "../components/availabilityPrecision.js";
import { unitInText } from "../components/unitText.js";
import { formatCount, formatDecimals, formatNumber } from "../format.js";
import { formatDate, formatDateTime } from "../dates.js";
import { levelPct } from "../levels.js";
import { byText, jobStatusLine, runsPath, runtimeVsQuote, statusChip, viaText } from "../rbdRuns.js";
import "../components/RbdRuns.css";
import { RBDS_PATH, SYSTEM_MODELS_LABEL } from "../navigation.js";
import { PageTitle } from "../components/usePageTitle.js";
import Loading from "../components/ui/Loading.jsx";
import Callout from "../components/ui/Callout.jsx";
import ProPrompt from "../components/ui/ProPrompt.jsx";
import ProTag from "../components/ProTag.jsx";
import { errorText } from "../plan.js";

import Card from "../components/ui/Card.jsx";
const when = (iso) =>
  iso ? formatDateTime(iso) : "—";

// "±0.012 points, within the target" / "not reached within the time budget".
function precisionText(p) {
  if (!p || p.half_width == null) return "—";
  const d = pctDigits(p.half_width);
  const half = `±${formatDecimals(Math.abs(p.half_width * 100), { min: d, max: d })} points (${levelPct(p.confidence || 0.95)} two-sided)`;
  if (p.mode === "fixed") return `${half}, from a fixed number of replications`;
  if (p.mode === "quick") return `${half}, a quick estimate`;
  return p.reached ? `${half}, within the precision target` : `${half}; the target wasn't reached within the time budget`;
}

// One simulation run (#112): its stored results (the availability view, bands
// and all), what it ran on, the precision it reached; re-run or download it.
export default function RbdRunsDetail() {
  const { runId } = useParams();
  const navigate = useNavigate();
  const [run, setRun] = useState(null);
  const [error, setError] = useState(null);
  const [busy, setBusy] = useState(false);
  const [gone, setGone] = useState(null); // no such run: how long runs are kept (GET /api/rbd-runs)

  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    let live = true;
    let timer = null;
    setRun(null);
    setError(null);
    setGone(null);
    const load = () =>
      getRbdRun(runId)
        .then((r) => {
          if (!live) return;
          setRun(r);
          // Still queued or running: look again shortly.
          if (r.status === "queued" || r.status === "running") timer = setTimeout(load, 3000);
        })
        .catch((err) => {
          if (!live) return;
          setError(err);
          if (isNotFound(err)) listRbdRuns({ limit: 1 }).then((d) => live && setGone({ retention: d.retention })).catch(() => {});
        });
    load();
    return () => {
      live = false;
      clearTimeout(timer);
    };
  }, [runId, attempt]);

  // The runner can cancel a run still queued or running (its result, if it
  // still finishes, is thrown away).
  const cancel = async () => {
    setBusy(true);
    setError(null);
    try {
      await cancelRbdJob(run.run_id);
      setRun((r) => ({ ...r, status: "cancelled", error: "Cancelled." }));
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  };

  const rerun = async () => {
    setBusy(true);
    setError(null);
    try {
      const out = await rerunRbdRun(runId);
      navigate(`/systems/runs/${out.run_id}`);
    } catch (err) {
      setError(err);
    } finally {
      setBusy(false);
    }
  };
  const download = (format) => downloadRbdRun(runId, format).catch((err) => setError(err.message));

  if (!run) {
    return (
      <div className="app rbd-runs">
        <PageHeader crumbs={[{ label: SYSTEM_MODELS_LABEL, to: RBDS_PATH }, { label: "Simulation runs", to: runsPath() }]} title="Simulation run" />
        {error ? (
          <LoadFailed onRetry={() => setAttempt((n) => n + 1)} error={error} to={runsPath()} label="See all simulation runs"
                      notFound="This run isn't there any more, or isn't yours. Runs are deleted once they've been kept their time." />
        ) : <Loading card />}
        <RunsKept data={gone} />
      </div>
    );
  }

  const inputs = run.inputs || {};
  const unit = inputs.unit || "";
  const u = unit ? ` ${unitInText(unit)}` : "";
  const chip = statusChip(run.status);
  const done = run.status === "done";
  const engines = [
    run.engines?.repyability && `RePyability ${run.engines.repyability}`,
    run.engines?.surpyval && `SurPyval ${run.engines.surpyval}`,
  ].filter(Boolean).join(" · ");
  const rows = [
    { label: "Ran", value: `${when(run.created_at)} · ${byText(run)}${run.via?.label ? ` in ${run.via.surface === "app" ? "the app" : run.via.label}` : ""}` },
    { label: "Where", value: run.where || "—" },
    { label: "Runtime", value: runtimeVsQuote(run) },
    { label: "Method", value: run.method.label },
    { label: "Window", value: inputs.window != null ? `${formatNumber(inputs.window)}${u}${inputs.window_chosen ? "" : " (automatic)"}${inputs.window_shortened ? ", shortened to keep it quick" : ""}` : "—" },
    { label: "Replications", value: formatCount(inputs.replications) },
    { label: "Precision", value: precisionText(run.precision) },
    { label: "Seed", value: inputs.seed ?? "—" },
    inputs.time_budget_s ? { label: "Time limit", value: `${formatNumber(inputs.time_budget_s)} s` } : null,
    { label: "Started from", value: inputs.current_state ? "The blocks' states then (as of now)" : "Every block new" },
    { label: "Diagram", value: `${inputs.blocks} ${inputs.blocks === 1 ? "block" : "blocks"}${inputs.diagram_changed_since ? ", changed since this run" : ""}` },
    run.kept_until ? { label: "Kept until", value: formatDate(run.kept_until) } : null,
    { label: "Engines", value: engines || "Not recorded" },
  ];

  return (
    <div className="app rbd-runs">
      <PageTitle name={run?.rbd_name} />
      <PageHeader
        crumbs={[{ label: SYSTEM_MODELS_LABEL, to: RBDS_PATH }, { label: "Simulation runs", to: runsPath(run.rbd_id) }]}
        title={run.rbd_name || "Simulation run"}
        badges={
          <>
            {!done && <Chip tone={chip.tone}>{chip.label}</Chip>}
            {run.method.key === "quick" && <Chip tone="warning">Quick estimate</Chip>}
          </>
        }
        meta={`${when(run.created_at)} · ${byText(run)} · ${viaText(run)} · ${runtimeVsQuote(run)}`}
        primary={
          <button type="button" onClick={rerun} disabled={busy}
                  title="Run the same inputs again: the diagram as it was then, its window and seed">
            {busy ? "Starting…" : <>Re-run{run.method.key !== "quick" && <ProTag />}</>}
          </button>
        }
        actions={run.rbd_id ? (
          <button type="button" className="secondary" onClick={() => navigate(`/systems/b/${run.rbd_id}`)}>Open diagram</button>
        ) : null}
        menu={
          done ? (
            <>
              <button type="button" className="ovm-item" onClick={() => download("csv")}>Download CSV</button>
              <button type="button" className="ovm-item" onClick={() => download("json")}>Download JSON</button>
            </>
          ) : null
        }
        id={run.run_id}
      >
        {inputs.diagram_changed_since && (
          <p className="rbd-runs-note text-muted sm">The diagram has changed since this run. Re-run uses it as it was then.</p>
        )}
      </PageHeader>

      {error?.code === "pro_required" ? <ProPrompt role="alert">{error.message}</ProPrompt>
        : error && <Callout tone="danger">{errorText(error)}</Callout>}

      {(run.status === "queued" || run.status === "running") && (
        <Card className="text-muted" role="status" aria-live="polite">
          {jobStatusLine(run)}
          {run.by?.you && (
            <div className="rbd-upgrade-actions">
              <button type="button" className="secondary" onClick={cancel} disabled={busy}>Cancel this run</button>
            </div>
          )}
        </Card>
      )}
      {run.status === "cancelled" && (
        <Card className="note" role="status">This run was cancelled before it finished, so it has no results.</Card>
      )}
      {run.status === "failed" && <Callout tone="danger">{run.error || "The calculation failed."}</Callout>}

      {done && run.result ? (
        <Card>
          <AvailabilityView result={run.result} unit={unit}
                            windowLabel={inputs.window_chosen ? windowLabelOf(inputs.window, hoursPerUnit(unit), unit) : null} />
          <ResultDetails summary="This run" rows={rows} />
        </Card>
      ) : (
        <Card>
          <ResultDetails summary="This run" rows={rows} open />
        </Card>
      )}
    </div>
  );
}
