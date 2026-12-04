// Pieces the Test planning tabs share: a number field, the run-and-show
// hook, the answer card, the assumptions list and the simulation check (Pro).
import { useEffect, useRef, useState } from "react";
import ResultSummary, { ResultDetails } from "./ui/ResultSummary.jsx";
import { cancelRbdJob, downloadTestPlanPython, getRbdJob, simulateTestPlan, testPlan } from "../api.js";
import { CANCELLED_TEXT, createRunGuard } from "../jobCancel.js";
import { percentApiMessage } from "../percent.js";
import ProTag from "./ProTag.jsx";
import { Select, TextInput } from "./ui/Controls.jsx";
import UiField from "./ui/Field.jsx";
import Callout from "./ui/Callout.jsx";
import { CardHeader } from "./ui/Card.jsx";
import ProPrompt from "./ui/ProPrompt.jsx";
import { formatNumber, formatPercent } from "../format.js";

// The shared Field (label above) round a TextInput; the value comes back as text.
export function Field({ label, value, onChange, type = "number", ...props }) {
  return (
    <UiField label={label}>
      <TextInput
        type={type}
        step={type === "number" ? "any" : undefined}
        value={value}
        onChange={(e) => onChange(e.target.value)}
        {...props}
      />
    </UiField>
  );
}

export function Choice({ label, value, onChange, options }) {
  return (
    <UiField label={label}>
      <Select value={value} onChange={(e) => onChange(e.target.value)}>
        {Object.entries(options).map(([v, text]) => (
          <option key={v} value={v}>{text}</option>
        ))}
      </Select>
    </UiField>
  );
}

// Run one calculator: the answer for the latest inputs (an older answer that
// arrives late is dropped).
export function usePlan(kind) {
  const [result, setResult] = useState(null);
  const [inputs, setInputs] = useState(null);
  const [error, setError] = useState(null);
  const [loading, setLoading] = useState(false);
  const ticket = useRef(0);
  const run = async (body) => {
    const mine = ++ticket.current;
    setLoading(true);
    setError(null);
    try {
      const out = await testPlan(kind, body);
      if (mine !== ticket.current) return;
      setResult(out);
      setInputs(body);
    } catch (e) {
      if (mine !== ticket.current) return;
      setError(percentApiMessage(e.message));
      setResult(null);
      setInputs(null);
    } finally {
      if (mine === ticket.current) setLoading(false);
    }
  };
  return { result, inputs, error, loading, run };
}

// ``disabled``: a field still needs fixing (its message says how).
export function ComputeButton({ loading, onClick, disabled = false }) {
  return (
    <button type="button" onClick={onClick} disabled={loading || disabled}>
      {loading ? "Computing…" : "Compute"}
    </button>
  );
}

export const TEST_PLAN_PYTHON_TIP =
  "A script that works out this plan with SurPyval from the inputs above, and prints the numbers on this page";

// "Download as Python" for a test plan: a SurPyval script for the inputs
// last calculated (kind: demonstration, sequential, life, accelerated or
// comparison). Free, like the plans.
export function TestPlanPythonButton({ kind, inputs }) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);
  const onClick = async () => {
    setBusy(true);
    setError(null);
    try {
      await downloadTestPlanPython(kind, inputs);
    } catch (e) {
      setError(percentApiMessage(e.message));
    } finally {
      setBusy(false);
    }
  };
  return (
    <>
      <button type="button" className="secondary" onClick={onClick} disabled={busy || !inputs}
              title={TEST_PLAN_PYTHON_TIP}>
        {busy ? "Preparing…" : "Download as Python"}
      </button>
      {error && <Callout tone="danger">{error}</Callout>}
    </>
  );
}

// The plan's figures as up to four labelled tiles, with an optional note (the method, a warning or
// a test's outcome); with ``kind`` and the ``inputs`` it was worked out from, the Python download.
// The server's ``summary`` sentence isn't shown: the figures speak for themselves.
export function PlanAnswer({ stats, tone = "neutral", note = null, kind = null, inputs = null }) {
  return (
    <>
      <ResultSummary tone={tone === "caveat" ? "caveat" : "neutral"} stats={stats}>
        {note}
      </ResultSummary>
      {kind && inputs && (
        <div className="row tp-actions">
          <TestPlanPythonButton kind={kind} inputs={inputs} />
        </div>
      )}
    </>
  );
}

export function Assumptions({ items, children = null, rows = [] }) {
  return (
    <ResultDetails rows={rows}>
      {children}
      {items?.length > 0 && (
        <>
          <CardHeader level={3} spaced title="Assumptions" />
          <ul className="demo-assumptions text-muted">
            {items.map((a) => (
              <li key={a}>{a}</li>
            ))}
          </ul>
        </>
      )}
    </ResultDetails>
  );
}

const POLL_FIRST_MS = 1500;
const POLL_MAX_MS = 6000;

function jobText(job) {
  if (job.status === "running") return "Simulating the test…";
  const ahead = job.queue_position;
  return ahead ? `Queued for the calculation service (${ahead} ahead)…` : "Queued for the calculation service…";
}

// A simulation check's figures, labelled: how many tests were simulated, how many couldn't be
// fitted, the spread the fitted ones showed against the plan's, and how many landed within it.
function SimulatedFigures({ out }) {
  const sim = out.simulated || {};
  const n = sim.n_sim || 0;
  const fitted = n - (sim.unusable || 0);
  const noFit = sim.precision == null || !Number.isFinite(sim.precision);
  return (
    <div className="tp-sim-out" role="status">
      <ResultSummary
        tone={out.verdict === "weak" ? "caveat" : "neutral"}
        stats={[
          { label: "Simulated tests", value: formatNumber(n, { sig: 7 }) },
          { label: "Too few failures to fit", value: formatNumber(sim.unusable || 0, { sig: 7 }),
            hint: n ? formatPercent(out.unusable_share) : undefined },
          { label: "Spread factor, simulated", value: noFit ? "—" : formatNumber(sim.precision, { sig: 3 }),
            hint: `planned ${formatNumber(out.planned_precision, { sig: 3 })}` },
          !noFit && sim.within != null && { label: "Within the planned factor", value: formatPercent(sim.within),
            hint: `of the ${formatNumber(fitted, { sig: 7 })} fitted` },
        ]}
      >
        {noFit ? `Too few of the ${formatNumber(n, { sig: 7 })} simulated tests had enough failures to fit.`
          : out.verdict === "weak" ? `${formatPercent(out.unusable_share)} of the simulated tests had too few failures to fit, so they give no estimate.`
          : null}
      </ResultSummary>
    </div>
  );
}

// Check a life or accelerated test plan by simulating it (Pro): the
// precision above is a large-sample approximation, which can flatter a test
// with few failures. Runs as a compute job when the service has a queue.
export function SimulationCheck({ kind, inputs }) {
  const [busy, setBusy] = useState(false);
  const [job, setJob] = useState(null);
  const [out, setOut] = useState(null);
  const [error, setError] = useState(null);
  const [needsPro, setNeedsPro] = useState(false);
  const [cancelNote, setCancelNote] = useState(null);
  const runGuard = useRef(null);
  if (!runGuard.current) runGuard.current = createRunGuard();
  const key = JSON.stringify(inputs);

  useEffect(() => {
    runGuard.current.cancel();
    setOut(null); setJob(null); setError(null); setNeedsPro(false); setBusy(false); setCancelNote(null);
  }, [key]);

  const start = async () => {
    setBusy(true); setError(null); setOut(null); setNeedsPro(false); setCancelNote(null);
    const token = runGuard.current.start();
    try {
      const res = await simulateTestPlan(kind, inputs);
      if (!runGuard.current.isCurrent(token)) return; // cancelled while it ran
      runGuard.current.finish(token);
      if (res.job) { setJob(res.job); return; }
      setOut(res); setBusy(false);
    } catch (e) {
      if (!runGuard.current.isCurrent(token)) return;
      runGuard.current.finish(token);
      setBusy(false);
      if (e.status === 402 && e.code === "pro_required") setNeedsPro(true);
      else setError(percentApiMessage(e.message));
    }
  };

  // Stop waiting; a queued or running job is cancelled on the server too.
  const cancel = () => {
    runGuard.current.cancel();
    if (job?.job_id) cancelRbdJob(job.job_id).catch(() => {});
    setJob(null); setBusy(false); setCancelNote(CANCELLED_TEXT);
  };

  const jobId = job?.job_id;
  useEffect(() => {
    if (!jobId) return undefined;
    let cancelled = false;
    let timer = null;
    let delay = POLL_FIRST_MS;
    let failures = 0;
    const poll = async () => {
      try {
        const view = await getRbdJob(jobId);
        if (cancelled) return;
        failures = 0;
        if (view.status === "done") { setJob(null); setOut(view.result); setBusy(false); return; }
        if (view.status === "failed") {
          setJob(null); setBusy(false); setError(view.error || "The simulation failed."); return;
        }
        if (view.status === "cancelled") { setJob(null); setBusy(false); setCancelNote(CANCELLED_TEXT); return; }
        setJob((prev) => (prev && prev.job_id === jobId ? { ...prev, ...view } : prev));
      } catch (err) {
        if (cancelled) return;
        if (err.status === 404 || ++failures >= 6) {
          setJob(null); setBusy(false);
          setError(err.status === 404 ? "The simulation was lost: run it again." : err.message);
          return;
        }
      }
      delay = Math.min(delay * 1.3, POLL_MAX_MS);
      timer = setTimeout(poll, delay);
    };
    timer = setTimeout(poll, POLL_FIRST_MS);
    return () => { cancelled = true; clearTimeout(timer); };
  }, [jobId]);

  return (
    <div className="tp-sim">
      <CardHeader level={3} spaced title="Check it by simulation" />
      <p className="text-muted sm mt-1 mb-0">
        The precision above is an approximation that holds for large tests. To see how this exact test would do,
        simulate it hundreds of times, fit each result, and look at how far the estimates spread.
      </p>
      <button type="button" className="secondary" onClick={start} disabled={busy}>
        {busy ? "Simulating…" : "Simulate this test"}<ProTag />
      </button>
      {busy && (
        <button type="button" className="secondary ml-2" onClick={cancel}>
          Cancel
        </button>
      )}
      {busy && job && <p className="text-muted" role="status" aria-live="polite">{jobText(job)}</p>}
      {cancelNote && !busy && <p className="text-muted" role="status">{cancelNote}</p>}
      {needsPro && (
        <ProPrompt title="Checking by simulation is part of Pro.">
          It fits the model to hundreds of simulated tests on Reliafy&apos;s calculation service. Every plan on
          this page is free.
        </ProPrompt>
      )}
      {error && <Callout tone="danger">{error}</Callout>}
      {out && <SimulatedFigures out={out} />}
    </div>
  );
}
