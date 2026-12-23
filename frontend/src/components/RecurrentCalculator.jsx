import { useEffect, useRef, useState } from "react";
import { positiveAsk } from "../urlAsks.js";
import { Link } from "react-router-dom";
import Plot from "./Plot.jsx";
import { ACCENT, fitLine, pointMarker, referenceShape, withAlpha } from "../plotTheme.js";
import Select from "./Select.jsx";
import { formatBound, formatCount, formatNumber, roundSig } from "../format.js";
import { unitInText } from "./unitText.js";
import { calculateRecurrent, recurrentFromNow, recurrentNextFailure } from "../api.js";
import { nextFailureLines } from "../recurrentNextFailure.js";
import { covariateScale, growthCurve, isSoftwareGrowth, rateWords, trialsRange, trialsReliability, trialsShare } from "../recurrentResults.js";
import { LEVEL_TEXT } from "../levels.js";
import { SERVICE_LEVELS } from "../sparesPlan.js";
import { csvFileName } from "../csv.js";
import { calcCurveCsvRows } from "../recurrentCsv.js";
import { constantRateText, countRange, levelOptions, meanRange, runoutText } from "../recurrentStock.js";
import Panel from "./Panel.jsx";
import Field from "./ui/Field.jsx";
import QuantityInput from "./ui/QuantityInput.jsx";
import ExtrapolationNote from "./ui/ExtrapolationNote.jsx";
import { recordExtrapolation } from "../extrapolation.js";
import { TextInput } from "./ui/Controls.jsx";
import "./CalcRail.css";

import Card from "./ui/Card.jsx";
// Recurrent-event calculator: read off the repairable-system functions at a
// chosen time — expected cumulative failures N(t), the rate of occurrence of
// failures ROCOF(t), and the instantaneous MTBF(t) — and, over a window, the
// failures to expect with the average rate and MTBF. The power law
// (Crow-AMSAA) is evaluated in closed form from α, β; otherwise the fitted MCF
// curve is interpolated. Mirrors the life-data Calculator: one answer line —
// function, time, value — then the chart filling the tab, the window in the rail.
const FUNCS = [
  { id: "N", label: "Expected failures N(t)", y: "Expected failures per system" },
  { id: "rocof", label: "Failure rate (ROCOF)", y: "Failure rate" },
  { id: "mtbf", label: "Mean time between failures", y: "MTBF" },
];
// On success or failure trials, first the reliability of a trial: 1 less the failure rate there.
const TRIAL_FUNCS = [
  { id: "rel", label: "Reliability, each trial", y: "Reliability, each trial" },
  { id: "N", label: "Expected failures N(t)", y: "Expected failures" },
  { id: "rocof", label: "Failure rate (ROCOF)", y: "Failure rate" },
  { id: "mtbf", label: "Trials between failures", y: "Trials between failures" },
];

const fmt = (v) => (v == null || !Number.isFinite(v) ? "—" : formatNumber(v, { sig: 4 }));
const rangeText = (ci) => (ci && Number.isFinite(ci[0]) && Number.isFinite(ci[1])
  ? `${formatNumber(ci[0], { sig: 3 })}–${formatNumber(ci[1], { sig: 3 })}` : null);

// The server's figure for a function: { value, ci, lower }.
const serverPart = (res, id) => {
  if (!res) return null;
  if (id !== "rel") return id === "N" ? res.expected : id === "rocof" ? res.rocof : res.mtbf;
  const seen = trialsReliability("trials", res.rocof?.value, 1, res.rocof?.ci);
  return seen ? { value: seen.value, ci: seen.ci } : null;
};

function interp(x, y, xq) {
  if (!x || !y || xq < x[0] || xq > x[x.length - 1]) return null;
  for (let i = 1; i < x.length; i++) {
    if (xq <= x[i]) {
      const y0 = y[i - 1], y1 = y[i];
      if (y0 == null || y1 == null) return null;
      const x0 = x[i - 1], x1 = x[i];
      return y0 + (x1 === x0 ? 0 : (xq - x0) / (x1 - x0)) * (y1 - y0);
    }
  }
  return null;
}

// ``onReach``: opens Plan ahead's MTBF and target, for when an MTBF is reached rather than what it is at a time.
export default function RecurrentCalculator({ r, name = null, modelId = null, onReach = null }) {
  const unit = String(r.unit || "").toLowerCase();
  const tLabel = unit ? `t (${unit})` : "t";
  const fitted = r.mcf?.fitted || {};
  const byName = Object.fromEntries((r.params || []).map((p) => [p.name, p.value]));
  const alpha = byName.alpha;
  const beta = byName.beta ?? r.beta;
  // Crow-AMSAA's power law, N(t) = (t/α)^β, in closed form; every other
  // model (Duane's own parameters, covariates, imperfect repair) off its
  // fitted MCF curve.
  const analytic = (r.model?.id || "crow_amsaa") === "crow_amsaa" && (r.family || "nhpp") === "nhpp" &&
    alpha > 0 && beta != null;

  const gridMax = (fitted.x?.length ? fitted.x[fitted.x.length - 1] : 0) || 1;
  const [t, setT] = useState(roundSig(gridMax / 2, 4) || 0);
  const [from, setFrom] = useState("");
  // The chance of not running out the window's stock is worked out for.
  const [level, setLevel] = useState("0.9");
  const renewal = r.family === "renewal";
  const regression = r.family === "regression";
  const trials = unit === "trials" && !renewal;
  const funcs = renewal ? FUNCS.filter((f) => f.id === "N") : trials ? TRIAL_FUNCS : FUNCS;
  const [active, setActive] = useState(funcs[0].id);
  // A covariate model is read at chosen covariate values (each category's
  // level, each number), the rest at the fleet's average.
  const covs = regression ? (r.covariates || []) : [];
  const [profile, setProfile] = useState(() => Object.fromEntries(covs.map((c) => [c.column,
    c.kind === "category" ? (c.reference ?? c.levels?.[0] ?? "") : (r.average_profile?.[c.column] ?? "")])));
  // The server's values with their 90% bounds (a saved model), beyond the
  // data too: { expected, rocof, mtbf, window } or an error.
  const [server, setServer] = useState(null);
  const [serverError, setServerError] = useState(null);
  const fitted_ = !r.from_params;

  const nt = Number(t);
  const tMax = Math.max(gridMax, (Number.isFinite(nt) ? nt : 0) * 1.05) || 1;

  // Point evaluators. A software growth model is in closed form too, so its
  // curve carries on past the end of the test.
  const growth = growthCurve(r);
  const mcfAt = (tv) => (growth ? growth.mcf(tv) : analytic ? Math.pow(tv / alpha, beta) : interp(fitted.x, fitted.mcf, tv));
  const rocofAt = (tv) => {
    if (growth) return growth.rocof(tv);
    if (analytic) return tv > 0 ? (beta / alpha) * Math.pow(tv / alpha, beta - 1) : (beta === 1 ? 1 / alpha : null);
    // Numeric slope of the fitted MCF.
    const h = tMax / 400;
    const a = mcfAt(Math.max(0, tv - h)), b = mcfAt(tv + h);
    return a != null && b != null ? (b - a) / (2 * h) : null;
  };
  const mtbfAt = (tv) => { const rr = rocofAt(tv); return rr && Number.isFinite(rr) && rr > 0 ? 1 / rr : null; };
  // A covariate model's curve at the chosen values is the average-covariate
  // curve times a constant (proportional intensity): the server gives it
  // (``curve_ratio``), at any t, past the curve's last point too (ANA-RCE-10).
  const scale = regression ? covariateScale(server, mcfAt(nt)) : 1;
  const valAt = (id, tv) => {
    const v = id === "N" ? mcfAt(tv) : id === "mtbf" ? mtbfAt(tv) : rocofAt(tv);
    if (v == null) return v;
    if (id === "rel") return v * scale <= 1 ? 1 - v * scale : null; // more than a failure a trial: no reliability
    return id === "mtbf" ? v / scale : v * scale;
  };

  // Curves over [0, tMax] for the active function.
  const M = 200;
  const gx = Array.from({ length: M }, (_, k) => (tMax * k) / (M - 1));
  const gy = gx.map((tv) => { const v = valAt(active, tv); return v != null && Number.isFinite(v) ? v : null; });

  const nFrom = from !== "" && Number.isFinite(Number(from)) ? Number(from) : null;
  const profileKey = JSON.stringify(profile);
  useEffect(() => {
    if (!modelId || !(nt > 0)) { setServer(null); return undefined; }
    let live = true;
    const timer = setTimeout(() => {
      calculateRecurrent(modelId, {
        t: nt, start: nFrom != null && nFrom < nt ? nFrom : null, profile: regression ? profile : null,
        serviceLevel: Number(level),
      }).then((res) => { if (live) { setServer(res); setServerError(null); } })
        .catch((e) => { if (live) { setServer(null); setServerError(e?.message || String(e)); } });
    }, renewal ? 450 : 250);
    return () => { live = false; clearTimeout(timer); };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [modelId, nt, nFrom, profileKey, level]);
  // Over a window [from, t]: the expected failures, and the average rate and
  // MTBF across it.
  const win = (() => {
    if (regression || nFrom == null || !(nt > nFrom)) return null;
    const a = mcfAt(nFrom), b = mcfAt(nt);
    if (a == null || b == null) return null;
    const n = b - a;
    return { n, rate: n / (nt - nFrom), mtbf: n > 0 ? (nt - nFrom) / n : null };
  })();

  // The server's figure wins where it has one: a covariate model at the chosen
  // values, an imperfect-repair model beyond the data.
  const sp = serverPart(server, active);
  const yv = sp?.value != null ? sp.value : regression ? null : valAt(active, nt);
  const yci = sp?.ci || null;
  const ylower = active === "mtbf" ? sp?.lower : null;
  const sWin = server?.window || null;
  // Success or failure trials: the window's reliability, and no stock to hold. Faults found in testing have none either.
  const software = isSoftwareGrowth(r);
  const trialWin = nFrom != null && nt > nFrom && trialsReliability(unit, sWin?.expected ?? win?.n, nt - nFrom, sWin?.mean_ci);
  const traces = [fitLine({ x: gx, y: gy, name: active, connectgaps: false })];
  if (yv != null && Number.isFinite(yv)) {
    traces.push({ ...pointMarker(), x: [nt], y: [yv] });
  }
  const yTitle = funcs.find((f) => f.id === active)?.y || active;
  const shapes = [referenceShape({ x: nt, line: { dash: "dot" } })];
  if (win) {
    // The window, shaded.
    shapes.push({ type: "rect", xref: "x", yref: "paper", x0: nFrom, x1: nt, y0: 0, y1: 1,
                  fillcolor: withAlpha(ACCENT, 0.08), line: { width: 0 }, layer: "below" });
  }
  const layout = {
    showlegend: false,
    xaxis: { title: { text: tLabel }, rangemode: "tozero" },
    yaxis: {
      title: {
        text: yTitle + (unit && active === "mtbf" ? ` (${unitInText(unit)})`
          : unit && active === "rocof" ? ` (per ${unitInText(unit).replace(/s$/, "")})` : ""),
      },
      rangemode: "tozero",
      ...(active === "rel" ? { tickformat: ".0%" } : {}),
    },
    shapes,
  };
  const ut = unit ? unitInText(unit) : "";
  // A failure rate reads per 1,000 (or more) units of time when small, never as 9.8e-4.
  const rocof = active === "rocof" && yv != null && Number.isFinite(yv) ? rateWords(yv, ut) : null;
  const scaled = (ci) => (rocof && Array.isArray(ci) ? ci.map((c) => (c == null ? c : c * rocof.k)) : ci);

  return (
    <div className="calc">
      <div className="calc-body">
        <div className="calc-main">
          <Card size="inner" pad="sm" className="calc-answer">
            <Select
              value={active}
              onChange={setActive}
              title="Function"
              className="calc-fn"
              options={funcs.map((f) => ({ value: f.id, label: f.label }))}
            />
            <span>at</span>
            <TextInput
              type="number" inputMode="decimal"
              className="calc-t-input"
              aria-label={`Evaluate at ${tLabel}`}
              min={0}
              step="any"
              value={t}
              onChange={(e) => setT(e.target.value)}
            />
            <span>{ut}:</span>
            <span className="calc-answer-value">
              <b>{rocof ? rocof.value : active === "rel" ? trialsShare({ value: yv }) : fmt(yv)}{active === "mtbf" && yv != null && ut ? ` ${ut}` : ""}</b>
              {rocof?.per && (
                <span className="calc-answer-ci text-muted"> {rocof.per}</span>
              )}
              {active === "rel" && yv != null && yci && (
                <span className="calc-answer-ci text-muted"> · {trialsRange({ ci: yci })} · {LEVEL_TEXT} two-sided</span>
              )}
              {active !== "rel" && yv != null && rangeText(scaled(yci)) && (
                <span className="calc-answer-ci text-muted"> · {formatBound(null, { lower: scaled(yci)[0], upper: scaled(yci)[1] }, { fmt })}</span>
              )}
              {yv != null && ylower != null && (
                <span className="calc-answer-ci text-muted"> · {formatBound(null, { lower: ylower }, { side: "lower", unit: ut, fmt })}</span>
              )}
            </span>
            {onReach && (active === "mtbf" || active === "rel") && (
              <button type="button" className="link sm" onClick={onReach}>{trials ? "When it reaches a reliability" : "When it reaches an MTBF"} ›</button>
            )}
          </Card>
          {covs.length > 0 && (
            <div className="row calc-profile" style={{ gap: 12, flexWrap: "wrap", margin: "0 0 8px" }}>
              {covs.map((c) => (
                <Field key={c.column} size="compact" label={c.column}>
                  {c.kind === "category" ? (
                    <Select value={String(profile[c.column] ?? "")} title={c.column}
                            onChange={(v) => setProfile((p) => ({ ...p, [c.column]: v }))}
                            options={(c.levels || []).map((l) => ({ value: String(l), label: String(l) }))} />
                  ) : (
                    <TextInput type="number" inputMode="decimal" step="any" value={profile[c.column] ?? ""}
                               onChange={(e) => setProfile((p) => ({ ...p, [c.column]: e.target.value }))} />
                  )}
                </Field>
              ))}
            </div>
          )}
          <ExtrapolationNote words={renewal || !fitted_ ? null : recordExtrapolation(r.end_of_observation, nt, ut)} />
          {calcNote({ r, modelId, server, serverError, active, renewal, regression, fitted: fitted_ })}
          <Plot fill data={traces} layout={layout} download={`${name || "Repairable model"} — ${yTitle}`}
                csv={{ rows: () => calcCurveCsvRows({ x: gx, y: gy, fn: active, unit }), filename: csvFileName(name || "Repairable model", yTitle) }} />
        </div>

        <div className="calc-side-rail">
          <Panel mode="inline" compact className="calc-rail-panel" title="Over a window">
            <div className="calc-eval-body">
              <Field size="compact" label="From" help={trials ? "To the number of trials chosen above the chart." : "To the time chosen above the chart."}>
                <QuantityInput min={0} placeholder="e.g. 0" suffix={ut || null} chars={8} value={from}
                               onChange={setFrom} />
              </Field>
              {(sWin || win) ? (
                <>
                  <dl className="rec-window" aria-live="polite">
                    <div><dt>Expected failures</dt><dd>{fmt(sWin?.expected ?? win?.n)} <span className="text-muted xs">{(r.n_systems ?? 1) > 1 ? "per system" : ""}</span></dd></div>
                    {trialWin && (
                      <div title="1 − the failures expected ÷ the trials in the window, its range from the expected number's">
                        <dt>Reliability, each trial</dt>
                        <dd>{trialsShare(trialWin)}{trialWin.ci && <span className="text-muted xs"> ({trialsRange(trialWin)}, {LEVEL_TEXT} two-sided)</span>}</dd>
                      </div>
                    )}
                    {sWin && <CountRows res={sWin} unit={ut} perSystem={(r.n_systems ?? 1) > 1} stocked={!trialWin && !software} />}
                    {win && <div><dt>Average failure rate</dt><dd>{rateWords(win.rate, ut).value}{rateWords(win.rate, ut).per ? <span className="text-muted xs"> {rateWords(win.rate, ut).per}</span> : null}</dd></div>}
                    {win && <div><dt>Average MTBF</dt><dd>{win.mtbf != null ? `${fmt(win.mtbf)}${ut ? ` ${ut}` : ""}` : "—"}</dd></div>}
                  </dl>
                  {sWin?.stock && !trialWin && !software && <LevelPicker value={level} onChange={setLevel} />}
                  {sWin?.range_note && <p className="text-muted sm mt-1 mb-0">{sWin.range_note}</p>}
                  {sWin && !sWin.ci && sWin.note && <p className="text-muted sm mt-1 mb-0">{sWin.note}</p>}
                </>
              ) : (
                <p className="text-muted sm mt-1 mb-0">
                  {nFrom != null && !(nt > nFrom)
                    ? "The window ends at the time chosen above the chart: make that later than the start."
                    : `Enter a start ${trials ? "" : "time "}to see the failures to expect between then and the ${trials ? "trial" : "time"} chosen` + (trials ? ", and the reliability of a trial over it." : software ? "." : ", with the stock to hold: for a budget or a spares order.")}
                </p>
              )}
              {!analytic && !modelId && (
                <p className="text-muted sm mt-1 mb-0">
                  Read off the fitted MCF{regression ? " at the fleet's average covariates (no real system)"
                    : r.mcf?.fitted?.simulated ? " (simulated)" : ""}: within the fitted range only. Save the model
                  for values beyond the data, with bounds.
                </p>
              )}
            </div>
          </Panel>
          {modelId && !regression && (
            <NextFailure modelId={modelId} unit={unit} trials={trials} start={renewal ? null : r.end_of_observation}
                         ageLabel={trials ? "Trials so far" : !renewal ? "A system's age now" : r.model?.id === "renewal"
                           ? "Time since its last repair" : "Age since new, with no failure yet"} />
          )}
          {modelId && fitted_ && !regression && <FromNow modelId={modelId} unit={unit} renewal={renewal} software={software || trials} trials={trials} />}
        </div>
      </div>
    </div>
  );
}

// Where the figures come from, and why one is missing.
function calcNote({ r, modelId, server, serverError, active, renewal, regression, fitted }) {
  let text = null;
  if (serverError) text = serverError;
  else if (server?.bounds_note) {
    text = `${server.bounds_note}${regression && server.profile ? ` At ${server.profile}.` : ""}`;
    if (renewal && server.rate_reason) text += ` ${server.rate_reason}`;
  } else if (!modelId) {
    text = fitted ? "Bounds come once the model is saved." : null;
  } else if (!fitted) {
    text = "No bounds: this model was built from parameters, so it has no fit uncertainty.";
  }
  // The blocks' own page gives averages: a figure close to this one, and not the same.
  if (active === "rel" && r.trials) text = ["At that one trial; Reliability by block has the average over each block’s trials.", text].filter(Boolean).join(" ");
  if (!text || (active !== "N" && renewal && !server?.rate_reason)) return null;
  return <p className="text-muted sm calc-bounds-note mt-1 mb-0">{text}</p>;
}

// "Will it get through the next stretch?": one system at its age now, the
// chance of a failure within a time ahead (with its 90% one-sided upper
// bound) and the time to its next failure: the analyse next_failure tool's
// numbers, from the server.
function NextFailure({ modelId, unit, start, ageLabel = "A system's age now", trials = false }) {
  const [age, setAge] = useState(() => (Number(start) > 0 ? String(roundSig(Number(start), 6)) : ""));
  const [ahead, setAhead] = useState("");
  const [res, setRes] = useState(null);
  const [err, setErr] = useState(null);
  const [busy, setBusy] = useState(false);
  const ut = unit ? unitInText(unit) : "";
  const ok = age !== "" && Number(age) >= 0 && Number(ahead) > 0;
  const run = async () => {
    if (!ok) return;
    setBusy(true);
    setErr(null);
    try {
      setRes(await recurrentNextFailure(modelId, { age: Number(age), within: [Number(ahead)] }));
    } catch (e) {
      setErr(e?.message || String(e));
      setRes(null);
    } finally {
      setBusy(false);
    }
  };
  const onKey = (e) => { if (e.key === "Enter") run(); };
  const lines = nextFailureLines(res, ut);
  return (
    <Panel mode="inline" compact className="calc-rail-panel" title="Next failure">
      <div className="calc-eval-body">
        <Field size="compact" label={ageLabel}>
          <QuantityInput min={0} placeholder="e.g. 8000" suffix={ut || null} chars={8} value={age}
                         onChange={setAge} onKeyDown={onKey} />
        </Field>
        <Field size="compact" label="The next">
          <span className="row gap-2 m-0">
            <QuantityInput min={0} placeholder="e.g. 1000" suffix={ut || null} chars={8} value={ahead}
                           onChange={setAhead} onKeyDown={onKey} />
            <button type="button" className="btn" onClick={run} disabled={busy || !ok}>
              {busy ? "Calculating…" : "Calculate"}
            </button>
          </span>
        </Field>
        {err && <p className="text-muted">{err}</p>}
        {res && (
          <>
            <dl className="rec-window" aria-live="polite">
              {lines.map((l) => (
                <div key={l.label} title={l.title}>
                  <dt>{l.label}</dt>
                  <dd>{l.value}{l.bound && <span className="text-muted xs" style={{ display: "block" }}>{l.bound}</span>}</dd>
                </div>
              ))}
            </dl>
            {res.bounds_note && <p className="text-muted sm mt-1 mb-0">{res.bounds_note}</p>}
            <p className="text-muted sm mt-1 mb-0">{res.assumption}</p>
          </>
        )}
        {!res && !err && (
          <p className="text-muted sm mt-1 mb-0">
            {trials ? "The chance of a failure in the next trials, and when the next one is likely."
              : "The chance one system fails in the next stretch from its age now, and when its next failure is likely."}
          </p>
        )}
      </div>
    </Panel>
  );
}

// "How many failures next year?": the fleet's failures over the next stretch
// from where each of the model's systems is now (the end of its record), with
// the systems that add most.
// ``software``: faults found in testing, which nobody holds stock for.
function FromNow({ modelId, unit, renewal, software = false, trials = false }) {
  // ?next=<hours> (urlAsks.js): the stretch filled in and worked out as the tab opens.
  const [h, setH] = useState(() => positiveAsk("next") || "");
  const [level, setLevel] = useState("0.9");
  const [res, setRes] = useState(null);
  const [err, setErr] = useState(null);
  const [busy, setBusy] = useState(false);
  const ut = unit ? unitInText(unit) : "";
  const run = async (lv = level) => {
    if (!(Number(h) > 0)) return;
    setBusy(true);
    setErr(null);
    try {
      setRes(await recurrentFromNow(modelId, Number(h), Number(lv)));
    } catch (e) {
      setErr(e?.message || String(e));
      setRes(null);
    } finally {
      setBusy(false);
    }
  };
  const asked = useRef(!!positiveAsk("next"));
  useEffect(() => {
    if (!asked.current || !modelId) return;
    asked.current = false;
    run();
  }, [modelId]); // eslint-disable-line react-hooks/exhaustive-deps
  return (
    <Panel mode="inline" compact className="calc-rail-panel" title="From now on">
      <div className="calc-eval-body">
        <Field size="compact" label="The next" help={trials ? "From the end of the data." : "From where each system is now."}>
          <span className="row gap-2 m-0">
            <QuantityInput min={0} placeholder="e.g. 8000" suffix={ut || null} chars={8} value={h}
                           onChange={setH} onKeyDown={(e) => { if (e.key === "Enter") run(); }} />
            <button type="button" className="btn" onClick={() => run()} disabled={busy || !(Number(h) > 0)}>
              {busy ? (renewal ? "Simulating…" : "Calculating…") : "Calculate"}
            </button>
          </span>
        </Field>
        {err && <p className="text-muted">{err}</p>}
        {res && (
          <>
            <dl className="rec-window" aria-live="polite">
              {/* One system is no fleet (FLT-J06). */}
              <div><dt>{(res.n_systems ?? 0) > 1 ? "Fleet failures" : "Failures"}</dt><dd>≈ {fmt(res.expected)}</dd></div>
              <CountRows res={{ ci: res.interval, mean_ci: res.mean_interval, stock: res.stock,
                                constant_rate: res.constant_rate }} unit={ut} stocked={!software} />
              {(res.n_systems ?? 0) > 1 && (res.systems || []).slice(0, 3).map((s) => (
                <div key={s.system}><dt>{s.system}</dt><dd>{fmt(s.expected)}</dd></div>
              ))}
            </dl>
            {res.stock && !software && <LevelPicker value={level} onChange={(v) => { setLevel(v); run(v); }} />}
            {res.range_note && <p className="text-muted sm mt-1 mb-0">{res.range_note}</p>}
            <p className="text-muted sm mt-1 mb-0">{res.note}</p>
          </>
        )}
        {!res && !err && (
          <p className="text-muted sm mt-1 mb-0">
            {trials ? "The failures to expect in the next trials, from the end of the data."
              : "For a budget: every system in the model from the end of its record, counting each repeat failure."}
          </p>
        )}
      </div>
    </Panel>
  );
}

// A count over a stretch: how many failures there could be (the range for
// spares), the expected number's own range, the stock to hold and the
// record's average rate over the same stretch.
function CountRows({ res, unit, perSystem = false, stocked = true }) {
  const each = perSystem ? " per system" : "";
  const count = countRange(res.ci);
  const mean = meanRange(res.mean_ci);
  const stockLevel = res.stock ? `${Math.round(res.stock.level * 1000) / 10}%` : null;
  return (
    <>
      {count && (
        <div title="How many failures there could be: chance as well as the fit's own uncertainty">
          <dt>How many, {LEVEL_TEXT} range</dt><dd>{count}<span className="text-muted xs">{each}</span></dd>
        </div>
      )}
      {mean && (
        <div title="The range of the expected number: the fit's uncertainty only, without chance">
          <dt>Expected number, {LEVEL_TEXT} range</dt><dd>{mean}</dd>
        </div>
      )}
      {res.stock && stocked && (
        <div>
          <dt>Stock to hold</dt>
          <dd>{formatCount(res.stock.hold)}{each} <span className="text-muted xs">for a {stockLevel} chance of not running out; {runoutText(res.stock)}</span>
            <span className="text-muted xs" data-testid="stock-when-to-use" style={{ display: "block" }}>
              Use this for a stream of replacements counted as one process, such as a fleet's replacements against fleet hours.
              For a fleet of individual items with known ages and a lead time, use the spares card in <Link to="/forecasts">Forecasts</Link>.
            </span>
          </dd>
        </div>
      )}
      {res.constant_rate && (
        <div title="The whole record's failures over its time, as a store ordering on the average would see it">
          <dt>At the record's average rate</dt><dd>{constantRateText(res.constant_rate, unit)}</dd>
        </div>
      )}
    </>
  );
}

// The chance of not running out a stock level is worked out for.
function LevelPicker({ value, onChange }) {
  return (
    <Field size="compact" label="Chance of not running out">
      <Select value={value} onChange={onChange} title="Chance of not running out"
              options={levelOptions(SERVICE_LEVELS)} />
    </Field>
  );
}
