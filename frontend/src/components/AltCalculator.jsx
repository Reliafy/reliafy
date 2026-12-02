import { useEffect, useMemo, useRef, useState } from "react";
import { Link } from "react-router-dom";
import Plot from "./Plot.jsx";
import { bandPair, fitLine, legendBg } from "../plotTheme.js";
import { altBounds, cancelRbdJob, evaluateAlt, getRbdJob } from "../api.js";
import { CANCELLED_TEXT } from "../jobCancel.js";
import { unitInText } from "./unitText.js";
import SegmentedControl from "./ui/SegmentedControl.jsx";
import { PlotCard } from "./model/ModelLayouts.jsx";
import { enteredUnit, fromKelvin, inputStressName, kelvinWords, meanAtUse, toKelvin, useForModel, useRangeWarning } from "../altFrame.js";
import ProTag from "./ProTag.jsx";
import ExtrapolationNote from "./ui/ExtrapolationNote.jsx";
import { formatBound, formatChanceSig, formatRange, formatReadable } from "../format.js";
import { levelPct } from "../levels.js";
import { Checkbox } from "./ui/Controls.jsx";
import Panel from "./Panel.jsx";
import { missionPlaceholder } from "./calcRail.js";
import "./CalcRail.css";
import Callout from "./ui/Callout.jsx";
import EmptyState from "./ui/EmptyState.jsx";

// Four figures; very small or large values as "5.16 × 10⁻²⁶".
const fmt = (v) => formatReadable(v, { sig: 4 });
const pct = (v) => formatChanceSig(v, { sig: 4 });

const FUNCS = [
  { id: "sf", label: "Reliability R(t)", y: "Reliability" },
  { id: "ff", label: "Unreliability F(t)", y: "Unreliability" },
  { id: "hf", label: "Hazard rate h(t)", y: "Hazard" },
];

// SurPyval 0.23's bound methods (#231). The bootstrap refits the model 200
// times (a paid feature, run on the calculation service) and isn't available
// for inspection (interval-censored) data.
const METHODS = [
  { id: "wald", label: "Wald", hint: "Fisher matrix — instant" },
  { id: "lr", label: "Likelihood ratio", hint: "a second or two" },
  { id: "bootstrap", label: "Bootstrap", hint: "200 refits — Pro" },
];
const LEVELS = [0.9, 0.95, 0.99];
const POLL_FIRST_MS = 1500;
const POLL_MAX_MS = 6000;

// The calculator's inputs and its last answer, kept by the page so they
// survive a switch of tab. The use stress itself is the page's (the
// Life-stress tab shares it).
export function initAltCalc(results) {
  const r = results || {};
  const stresses = r.stresses || [];
  const perDim = (j) => (r.levels || []).map((l) => l.stress?.[j]).filter((v) => v != null);
  // Reference: the harshest tested level of each stress.
  // In the user's units (a temperature given in °C reads in °C).
  const ref = stresses.map((s, j) => {
    const a = perDim(j);
    return a.length ? String(fromKelvin(Math.max(...a), enteredUnit(s))) : "0";
  });
  return {
    ref, refOn: true, mission: "", confidence: 0.9, method: "wald", active: "sf",
    res: null, bounds: null, job: null, inputs: null,
  };
}

// Use-level calculator for an ALT model: enter the field/use stress (below the
// tested stresses) and read the extrapolated reliability curve with its
// confidence band, characteristic / mean / BX lives (with lower bounds), the
// reliability over a mission, and the acceleration factor against a reference
// (test) stress. Evaluation happens on the server (the fitted model lives there).
// The inputs sit in a rail on the right; the answer and the chart fill the rest.
export default function AltCalculator({ modelId, results, use, onUse, state, setState }) {
  const stresses = results.stresses || [];
  const unit = results.unit || "";
  const methods = results.bounds_methods || ["wald", "lr", "bootstrap"];
  const interval = !!results.interval_censored;
  const st = state;
  const set = (patch) => setState((cur) => ({ ...cur, ...(typeof patch === "function" ? patch(cur) : patch) }));

  const [boundsBusy, setBoundsBusy] = useState(!!st.job);
  const [boundsError, setBoundsError] = useState(null);
  const [needsPro, setNeedsPro] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);
  const ticket = useRef(0);

  const missionTime = () => {
    if (!String(st.mission).trim()) return null;
    const t = Number(st.mission);
    if (!Number.isFinite(t) || t <= 0) throw new Error("The mission time must be a positive number.");
    return t;
  };

  // Bounds by the chosen method for the current result: Wald comes with the
  // evaluation; the others are a second request (a job for the bootstrap).
  const loadBounds = async (m, base, inputs) => {
    const mine = ++ticket.current;
    set({ job: null }); setBoundsError(null); setNeedsPro(false);
    if (m === "wald") { set({ bounds: base?.bounds || null }); setBoundsBusy(false); return; }
    set({ bounds: null }); setBoundsBusy(true);
    try {
      const out = await altBounds(modelId, { ...inputs, method: m, tMax: base?.t_max });
      if (mine !== ticket.current) return;
      if (out.job) { set({ job: out.job }); return; }
      set({ bounds: out }); setBoundsBusy(false);
    } catch (e) {
      if (mine !== ticket.current) return;
      setBoundsBusy(false);
      if (e.status === 402 && e.code === "pro_required") setNeedsPro(true);
      else setBoundsError(e.message);
    }
  };

  const run = async () => {
    setBusy(true); setError(null);
    try {
      const u = useForModel(results, use);
      if (!u) throw new Error("Enter a number for each use-level stress.");
      const rf = st.refOn ? st.ref.map((v, j) => toKelvin(Number(v), enteredUnit(stresses[j]))) : undefined;
      if (rf && rf.some((v) => !Number.isFinite(v))) throw new Error("Enter a number for each reference stress.");
      const mt = missionTime();
      const out = await evaluateAlt(modelId, u, rf, { missionTime: mt, confidence: st.confidence });
      const inputs = { useStress: u, confidence: st.confidence, missionTime: mt };
      set({ res: out, inputs });
      loadBounds(st.method, out, inputs);
    } catch (e) { setError(e.message); } finally { setBusy(false); }
  };

  // A new method re-runs only the bounds, against the result on screen.
  const pickMethod = (m) => {
    set({ method: m });
    if (st.res && st.inputs) loadBounds(m, st.res, st.inputs);
  };

  // Stop computing the bounds: the answer is ignored, and a queued or running
  // bootstrap job is cancelled on the server too.
  const cancelBounds = () => {
    ++ticket.current;
    if (st.job?.job_id) cancelRbdJob(st.job.job_id).catch(() => {});
    set({ job: null }); setBoundsBusy(false); setBoundsError(CANCELLED_TEXT);
  };

  // Poll a queued bootstrap job until it's done.
  const jobId = st.job?.job_id;
  useEffect(() => {
    if (!jobId) return undefined;
    let cancelled = false;
    let timer = null;
    let delay = POLL_FIRST_MS;
    let failures = 0;
    setBoundsBusy(true);
    const poll = async () => {
      try {
        const view = await getRbdJob(jobId);
        if (cancelled) return;
        failures = 0;
        if (view.status === "done") {
          set({ job: null, bounds: view.result }); setBoundsBusy(false);
          return;
        }
        if (view.status === "failed" || view.status === "cancelled") {
          set({ job: null }); setBoundsBusy(false);
          setBoundsError(view.status === "cancelled" ? CANCELLED_TEXT : view.error || "The calculation failed.");
          return;
        }
        set((cur) => ({ job: cur.job && cur.job.job_id === jobId ? { ...cur.job, ...view } : cur.job }));
      } catch (err) {
        if (cancelled) return;
        if (err.status === 404 || ++failures >= 6) {
          set({ job: null }); setBoundsBusy(false);
          setBoundsError(err.status === 404 ? "The calculation was lost — run it again." : err.message);
          return;
        }
      }
      delay = Math.min(delay * 1.3, POLL_MAX_MS);
      timer = setTimeout(poll, delay);
    };
    timer = setTimeout(poll, POLL_FIRST_MS);
    return () => { cancelled = true; clearTimeout(timer); };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [jobId]);

  const res = st.res;
  const bounds = st.bounds;
  const active = st.active;
  const curves = res?.curves || {};
  const traceX = curves.x || [];
  const traceY = curves[active] || [];
  const band = bounds?.band;
  const showBand = band && (active === "sf" || active === "ff");
  const conf = bounds?.confidence ?? st.confidence;
  const levelText = levelPct(conf);

  const traces = useMemo(() => {
    const out = [];
    if (showBand) {
      const flip = (arr) => arr.map((v) => (v == null ? null : 1 - v));
      // R(t) bounds carry over to F(t) = 1 − R(t), the sides swapped.
      const lo = active === "sf" ? band.lower : flip(band.upper);
      const hi = active === "sf" ? band.upper : flip(band.lower);
      out.push(...bandPair(band.x, lo, hi, { name: `${levelText} band` }));
    }
    out.push(fitLine({ x: traceX, y: traceY, name: "Estimate" }));
    return out;
  }, [showBand, band, active, traceX, traceY, levelText]);

  const layout = useMemo(() => ({
    margin: { t: 8, r: 12, b: 44, l: 58 },
    xaxis: { title: { text: unit ? `Time (${unit})` : "Time" } },
    yaxis: { title: { text: FUNCS.find((f) => f.id === active)?.y || "" } },
    showlegend: !!showBand,
    legend: { x: 1, xanchor: "right", y: 1, yanchor: "top", bgcolor: legendBg() },
  }), [active, unit, showBand]);

  const m = res?.metrics || {};
  // SurPyval's mean life with its two-sided interval; none where it is infinite.
  const mean = meanAtUse(res);
  const af = res?.acceleration_factor;
  const bl = bounds?.b_lives || {};
  const mb = bounds?.mission;
  const u = unit ? ` ${unitInText(unit)}` : "";
  // B-life and mission bounds are one-sided lower bounds; the life's range is two-sided.
  const lower = (b) => (b && b.lower != null
    ? <small className="alt-lower">{formatBound(null, { lower: b.lower }, { side: "lower", level: conf, unit: unitInText(unit), fmt })}</small> : null);
  // The answer on screen is for another use stress than the one entered now.
  const stale = res && JSON.stringify(useForModel(results, use)) !== JSON.stringify(res.use_stress);
  const inKelvin = kelvinWords(results, use);
  // The range on the life at the use stress (two-sided), where the bounds give one.
  const lifeCi = Array.isArray(bounds?.characteristic_life?.ci) && bounds.characteristic_life.ci.every(Number.isFinite)
    ? bounds.characteristic_life.ci : null;
  // Far outside the tested stresses: said in words beside the answer.
  const farWarning = res ? useRangeWarning(results, res.use_stress, af) : null;

  return (
    <div className="alt-calc mf-alt-calc">
      <div className="alt-calc-out">
        {res ? (
          <>
            <div className="alt-metrics" role="status" aria-live="polite">
              <div className="alt-metric">
                <span className="k">Characteristic life</span><span className="v">{fmt(m.characteristic_life)}{u}</span>
                {lifeCi && <small className="alt-lower">{formatBound(null, { lower: lifeCi[0], upper: lifeCi[1] }, { level: conf, unit: unitInText(unit), fmt })}</small>}
              </div>
              {mean && (
                <div className="alt-metric">
                  <span className="k">Mean life (MTTF)</span><span className="v">{fmt(mean.value)}{u}</span>
                  {mean.ci && (
                    <small className="alt-lower" title="Wald (the delta method on the log of the mean), whichever bounds method is chosen">
                      {formatBound(null, { lower: mean.ci[0], upper: mean.ci[1] }, { level: mean.level, unit: unitInText(unit), fmt })}
                    </small>
                  )}
                </div>
              )}
              <div className="alt-metric"><span className="k">B10 life</span><span className="v">{fmt(m.b10)}{u}</span>{lower(bl.b10)}</div>
              <div className="alt-metric"><span className="k">B1 life</span><span className="v">{fmt(m.b1)}{u}</span>{lower(bl.b1)}</div>
              <div className="alt-metric"><span className="k">B50 (median)</span><span className="v">{fmt(m.b50)}{u}</span></div>
              {m.mission_time != null && (
                <div className="alt-metric">
                  <span className="k">R({fmt(m.mission_time)}{u})</span>
                  <span className="v">{pct(m.mission_reliability)}</span>
                  {mb && mb.lower != null && <small className="alt-lower">{formatBound(null, { lower: mb.lower }, { side: "lower", level: conf, fmt: pct })}</small>}
                </div>
              )}
              {af && (
                <div className="alt-metric accent">
                  <span className="k">Acceleration factor</span>
                  <span className="v">{fmt(af.value)}×</span>
                </div>
              )}
            </div>
            {stale && <p className="hint alt-calc-note">You changed the use stress: press Compute to update.</p>}
            <ExtrapolationNote words={farWarning} />
            {res.no_finite_maximum && <Callout tone="warning">{res.no_finite_maximum.message || "This fit has no finite maximum: the extrapolation means nothing."}</Callout>}
            {boundsBusy && (
              <p className="hint alt-calc-note" role="status" aria-live="polite">
                {st.job ? jobText(st.job) : `Computing ${METHODS.find((x) => x.id === st.method)?.label.toLowerCase()} bounds…`}{" "}
                <button type="button" className="link sm" onClick={cancelBounds}>Cancel</button>
              </p>
            )}
            {needsPro && (
              <div className="card note alt-calc-note" role="status">
                <p className="m-0">
                  <b>Bootstrap bounds are part of Pro.</b> They refit the model 200 times on Reliafy's calculation
                  service. Wald and likelihood-ratio bounds are free.
                </p>
                <div className="rbd-upgrade-actions"><Link className="cta cta-solid" to="/billing">Upgrade to Pro</Link></div>
              </div>
            )}
            {boundsError && <Callout tone="warning">{boundsError}</Callout>}
            {res.bounds_note && st.method === "wald" && !bounds && <Callout tone="warning">{res.bounds_note}</Callout>}
            {curves.warning && <Callout tone="warning">{curves.warning}</Callout>}
            {(bounds?.warnings || []).map((w, i) => <Callout tone="warning" key={i}>{w}</Callout>)}
            <PlotCard controls={(
              <>
                <SegmentedControl
                  label="Function"
                  size="sm"
                  value={active}
                  onChange={(v) => set({ active: v })}
                  options={FUNCS.map((f) => ({ value: f.id, label: f.label }))}
                />
                {bounds && (
                  <span className="muted alt-band-note">
                    {bounds.method_name} bounds{bounds.n_boot ? ` (${bounds.n_boot} refits)` : ""}: band two-sided {levelText}
                    {" "}on {active === "ff" ? "F(t)" : "R(t)"}; B-life and mission figures one-sided {levelText} lower bounds.
                  </span>
                )}
              </>
            )}>
              <Plot fill data={traces} layout={layout} download={`Use-level ${FUNCS.find((f) => f.id === active)?.label}`} />
            </PlotCard>
          </>
        ) : (
          <EmptyState className="alt-calc-before" body={<>Enter your use stress on the right and press{" "}
              <button type="button" className="link" onClick={run} disabled={busy}>Compute at use level</button>:
              the life, the B-lives and the reliability there, with their bounds.</>} />
        )}
      </div>

      <Panel mode="inline" compact className="calc-rail-panel alt-calc-rail" title="Inputs">
        <div className="alt-calc-inputs">
          {stresses.map((s, j) => (
            <label key={s.key} className="alt-use-field">
              <span>Use {inputStressName(s)}</span>
              <input type="number" value={use[j] ?? ""} inputMode="decimal" step="any"
                     onChange={(e) => onUse(use.map((v, k) => (k === j ? e.target.value : v)))} />
            </label>
          ))}
          {inKelvin && <p className="muted alt-use-kelvin">{inKelvin}: the model is fitted in kelvin.</p>}
          <Checkbox className="alt-ref-toggle" checked={st.refOn} onChange={(e) => set({ refOn: e.target.checked })}
                    label="Acceleration factor against a reference" />
          {st.refOn && stresses.map((s, j) => (
            <label key={s.key} className="alt-use-field">
              <span>Reference {inputStressName(s)}</span>
              <input type="number" value={st.ref[j] ?? ""} inputMode="decimal" step="any"
                     onChange={(e) => set((cur) => ({ ref: cur.ref.map((v, k) => (k === j ? e.target.value : v)) }))} />
            </label>
          ))}
          <label className="alt-use-field">
            <span>Mission time{unit ? ` (${unit})` : ""} <span className="muted">optional</span></span>
            <input type="number" value={st.mission} inputMode="decimal" min="0" step="any" placeholder={missionPlaceholder(unit)}
                   onChange={(e) => set({ mission: e.target.value })} />
          </label>
          <div className="alt-bounds-pick">
            <span className="alt-bounds-k">Confidence bounds</span>
            <SegmentedControl
              label="Confidence level"
              size="sm"
              value={st.confidence}
              onChange={(v) => set({ confidence: v })}
              options={LEVELS.map((c) => ({ value: c, label: `${Math.round(c * 100)}%` }))}
            />
            <SegmentedControl
              label="Bounds method"
              size="sm"
              className="alt-method-seg"
              value={st.method}
              onChange={pickMethod}
              options={METHODS.filter((x) => methods.includes(x.id)).map((x) => ({
                value: x.id, title: x.hint, label: x.id === "bootstrap" ? <>{x.label}<ProTag /></> : x.label,
              }))}
            />
            <span className="muted alt-method-hint">
              {METHODS.find((x) => x.id === st.method)?.hint}
              {!methods.includes("bootstrap") && interval && " · Bootstrap bounds aren't available for inspection (interval) data."}
            </span>
          </div>
          <button onClick={run} disabled={busy}>{busy ? "Computing…" : "Compute at use level"}</button>
          {error && <Callout tone="danger">{error}</Callout>}
          {(bounds?.coefficients || []).length > 0 && (
            <div className="alt-calc-cis">
              <div className="alt-bounds-k">Parameter intervals ({levelText}, {bounds.method_name})</div>
              <table className="table table-compact table-numbers alt-ci-table">
                <thead><tr><th>Parameter</th><th>Estimate</th><th>Interval</th></tr></thead>
                <tbody>
                  {bounds.coefficients.map((c) => (
                    <tr key={c.name}>
                      <td>{c.name} <span className="muted">({c.kind === "shape" ? "shape" : "life-stress"})</span></td>
                      <td>{fmt(c.value)}</td>
                      <td>{c.ci ? formatRange(c.ci[0], c.ci[1], fmt) : "—"}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
      </Panel>
    </div>
  );
}

function jobText(job) {
  if (!job) return "";
  if (job.status === "running") return "Bootstrapping: refitting the model…";
  const ahead = job.queue_position;
  return ahead ? `Queued for the calculation service (${ahead} ahead)…` : "Queued for the calculation service…";
}
