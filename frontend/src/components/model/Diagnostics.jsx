// The Diagnostics tab: "Can I trust this model?" Each check is a small chart
// or table titled with its question, the technical name in brackets and its
// result as labelled numbers (no reading of it); the fit statistics and the comparison with other models
// sit in the column beside them. Every number is one the fit (or the
// model's own endpoints) already gives; the goodness-of-fit test's
// bootstrap runs with the fit (or once, on asking, for a model saved before).
import { useEffect, useRef, useState } from "react";
import Plot from "../Plot.jsx";
import Select from "../Select.jsx";
import SegmentedControl from "../ui/SegmentedControl.jsx";
import RegressionChecks from "../RegressionChecks.jsx";
import { CheckCard, ChecksGrid } from "./ModelLayouts.jsx";
import GroupCurvesCheck from "./GroupCurves.jsx";
import Panel from "../Panel.jsx";
import { getModelValidation, getResiduals, likelihoodContour } from "../../api.js";
import { contourFigure } from "../../likelihoodContour.js";
import { FitTest, PValueButton, formatAd, useGofPValue } from "../GoodnessOfFit.jsx";
import { formatDecimals, formatNumber } from "../../format.js";
import { compareRows, criterionLabel, fitStatsCounts } from "../../lifeResults.js";
import { COLORWAY, DATA_INK, INK, REFERENCE, dataPoints, fitLine, referenceShape, legendBg, withAlpha } from "../../plotTheme.js";
import { checkFigure, checkRows, pText } from "../../modelChecks.js";
import { termName } from "../../modelFrame.js";
import { countsSummary, curveSummary, hazardShape, oddUnits, ppSummary } from "../../modelFrame.js";
import { unitInText } from "../unitText.js";
import { levelPct } from "../../levels.js";
import { valueAxisTitle } from "../../lifeData.js";
import ColumnTip from "../ui/ColumnTip.jsx";
import EmptyState from "../ui/EmptyState.jsx";

const fmt5 = (v) => formatNumber(v, { sig: 5 });
const tAxis = (unit) => ({ title: { text: valueAxisTitle(unit) }, rangemode: "tozero" });
const SMALL = { margin: { t: 6, r: 10, b: 40, l: 50 } };

// ---- The column beside the checks --------------------------------------------

// Which way is better, per criterion: the information criteria fall, the
// log-likelihood rises.
const BETTER = { log_likelihood: "higher is better", aic: "lower is better", aic_c: "lower is better",
  aicc: "lower is better", bic: "lower is better" };

// AIC and the other criteria (today's "Fit statistics"), in the panel's card style. Beside
// the rows (Observations), the failures BIC and AICc count as their n, said as a fact.
export function FitStatsCard({ gof, n, note, extra = [] }) {
  const rows = [...(gof || []), ...extra];
  const counts = fitStatsCounts(gof, n);
  return (
    <Panel mode="inline" compact title="Fit statistics"
           facts={[
             ...rows.map((g) => ({
               key: g.id, value: fmt5(g.value),
               label: <>{g.label}{BETTER[g.id] && <span className="text-muted xs"> · {BETTER[g.id]}</span>}</>,
             })),
             ...counts.facts,
           ]}>
      {!rows.length && <p className="text-muted sm mf-pad">No fit statistics for this model.</p>}
      <p className="text-muted sm mf-pad">
        {note ? `${note} ` : ""}{counts.note ? `${counts.note} ` : ""}Comparable only between models fitted to the same data.
      </p>
    </Panel>
  );
}

// "Would another distribution fit better?": every plain distribution fitted
// to the same data, ranked by AIC. A Best fit carries the ranking; any other
// fit runs it when the tab opens (once a page: ``cache``). ``self`` adds this
// model's own row when it isn't one of the plain distributions (a mixture,
// a spline).
const compared = new Map();

function useComparison(result, compare, key) {
  const own = (result.selection?.candidates?.length || 0) > 1 ? result.selection : null;
  const [state, setState] = useState(() => (key && compared.has(key) ? { data: compared.get(key) } : null));
  // The latest ``compare``; a caller may pass a new function each render.
  const run = useRef(compare);
  run.current = compare;
  const can = !!compare;
  useEffect(() => {
    if (own || !can || (key && compared.has(key))) return undefined;
    let live = true;
    setState({ busy: true });
    run.current()
      .then((data) => { if (key) compared.set(key, data); if (live) setState({ data }); })
      .catch((err) => live && setState({ error: err.message }));
    return () => { live = false; };
  }, [own, can, key]);
  return { selection: own || state?.data || null, busy: !!state?.busy, error: state?.error || null };
}

// Optional, for other model families (a repairable Fit best): ``currentId``
// names this model's row among the candidates (no "this model" row is
// added); ``showReasons`` gives why each failed candidate couldn't be fitted, and
// lists ``selection.left_out`` with why each was left out.
export function CompareCheck({ result, compare, onPick, cacheKey, question = "Would another distribution fit better?",
  currentId = null, showReasons = false }) {
  const aic = (result.gof || []).find((g) => g.id === "aic")?.value;
  // Kept per model and fit: an edited fit compares again.
  const { selection, busy, error } = useComparison(result, compare, cacheKey ? `${cacheKey}:${result.n}:${aic}` : null);
  const key = selection?.criterion || "aic";
  const label = criterionLabel(key);
  const plain = currentId != null || (result.kind === "distribution" && result.distribution_id !== "mixture");
  const current = currentId ?? (plain ? result.distribution_id : "self");
  let candidates = selection?.candidates || [];
  const ownValue = (result.gof || []).find((g) => g.id === key)?.value;
  if (!plain && selection && Number.isFinite(Number(ownValue))) {
    candidates = [...candidates, { id: "self", name: `${result.distribution} (this model)`, [key]: ownValue }];
  }
  const rows = compareRows(candidates, key, current);
  // Each candidate's Anderson-Darling statistic, where the ranking carries it (a column, added only then).
  const adOf = Object.fromEntries(candidates.filter((c) => c.ad != null).map((c) => [c.id, c.ad]));
  const hasAd = Object.keys(adOf).length > 0;
  // Software growth models: the faults each leaves and when it has 95% of them found, a line under its name (two
  // more columns didn't fit the panel).
  const faultsOf = Object.fromEntries(candidates.filter((c) => c.faults_left != null).map((c) => [c.id, c]));
  const faultUnit = result.unit ? ` ${unitInText(result.unit)}` : "";
  const faultWords = (c) => `${formatNumber(c.faults_left)} faults left`
    + (c.faults_found_by != null ? ` · 95% found by ${formatNumber(c.faults_found_by)}${faultUnit}` : "");
  const mine = rows.find((r) => r.current);
  let finding;
  if (!selection) {
    finding = busy ? "Fitting every distribution to the same data…"
      : error ? `Couldn't compare: ${error}`
      : "Comparing needs the model's data, which isn't here.";
  } else if (rows.length) {
    const score = (r) => formatDecimals(r.value, { min: 1, max: 1 });
    finding = `Lowest ${label}: ${rows[0].name}, ${score(rows[0])}`
      + (mine && mine.delta > 0 ? ` · this model: ${score(mine)}` : "");
  }
  return (
    <CheckCard question={question} term={`${label} ranking`} finding={finding} className="mf-check-compare"
               footer={rows.length > 0 && (
                 <p className="text-muted">
                   Lower {label} is better.
                   {onPick ? " Pick a name to fit that one instead." : ""}
                 </p>
               )}>
      {rows.length > 0 && (
        <table className="table table-compact table-numbers">
          <thead><tr><th>Model</th><th>k <ColumnTip about="k">Number of parameters</ColumnTip></th><th>Δ{label}</th>
            {hasAd && <th>A-D <ColumnTip about="A-D">Anderson-Darling statistic: how far the data sit from each curve, tails weighted. Lower is closer.</ColumnTip></th>}
</tr></thead>
          <tbody>
            {rows.map((r) => {
              const pick = onPick && !r.current && r.id !== "self" && !String(r.id).includes(":");
              return (
                <tr key={r.id} className={r.current ? "is-selected" : undefined}>
                  <td>
                    {pick ? (
                      <button type="button" className="link" onClick={() => onPick(r.id)}
                              title={`Fit ${r.name} to these data instead`}>{r.name}</button>
                    ) : r.name}
                    {r.current && r.id !== "self" && <span className="text-muted xs"> · this model</span>}
                    {faultsOf[r.id] && <div className="text-muted xs">{faultWords(faultsOf[r.id])}</div>}
                  </td>
                  <td>{r.k ?? "—"}</td>
                  <td>{r.delta === 0 ? "0 (lowest)" : `+${formatDecimals(r.delta, { min: 1, max: 1 })}`}</td>
                  {hasAd && <td>{formatAd(adOf[r.id])}</td>}
                </tr>
              );
            })}
          </tbody>
        </table>
      )}
      {hasAd && (
        <p className="text-muted">
          A-D: each candidate's Anderson-Darling statistic, how far the data sit from its curve (lower is closer).
          Whether this model fits at all is the goodness-of-fit test below.
        </p>
      )}
      {selection?.failed?.length > 0 && (showReasons ? (
        <ul className="text-muted compare-notes">
          {selection.failed.map((f) => <li key={f.id || f.name}>Couldn&rsquo;t fit {f.name}: {f.reason}.</li>)}
        </ul>
      ) : (
        <p className="text-muted">Couldn't fit: {selection.failed.map((f) => f.name).join(", ")}.</p>
      ))}
      {showReasons && selection?.left_out?.length > 0 && (
        <ul className="text-muted compare-notes">
          {selection.left_out.map((f) => <li key={f.id || f.name}>Not ranked, {f.name}: {f.reason}.</li>)}
        </ul>
      )}
    </CheckCard>
  );
}

function WarningCard({ result }) {
  const warnings = [result.fit_warning && !result.no_finite_maximum ? result.fit_warning : null, ...(result.warnings || [])]
    .filter((w) => w && w !== result.unit_conversion?.note); // a note, said beside the parameters
  if (!warnings.length) return null;
  return (
    <div className="life-reading caveat">
      {warnings.map((w) => <p key={w} className="m-0">{w}</p>)}
    </div>
  );
}

// ---- Non-repairable: a distribution or a mixture -------------------------------

function noPoints() {
  return <p className="text-muted">Not stored with this model: refit it (⋯ › Edit fit) to see this check.</p>;
}

function CurveOverData({ result, name }) {
  const e = result.plot?.empirical;
  const c = result.functions?.curves;
  const s = curveSummary(e, result.unit);
  const traces = [];
  if (e) {
    traces.push({ type: "scatter", mode: "lines+markers", x: [0, ...e.x], y: [1, ...e.F.map((f) => 1 - f)],
                  line: { shape: "hv", color: DATA_INK, width: 1.25 }, marker: { color: DATA_INK, size: 5 },
                  name: `The data (${e.method})`, hovertemplate: "%{x:,.4~g}: R=%{y:.3f}<extra>data</extra>" });
  }
  if (c?.x) traces.push(fitLine({ x: c.x, y: c.sf, name: "The model", hovertemplate: "%{x:,.4~g}: R=%{y:.3f}<extra>model</extra>" }));
  return (
    <CheckCard chart question="Does the curve follow the data?" term="fitted curve over the data's own estimate"
               finding={s?.words || null}>
      {e ? (
        <Plot fill data={traces} download={`${name || result.distribution} — curve over the data`}
              layout={{ ...SMALL, xaxis: tAxis(result.unit), yaxis: { title: { text: "Reliability, R(t)" }, range: [0, 1.02] },
                        showlegend: true, legend: { x: 1, xanchor: "right", y: 1, yanchor: "top", bgcolor: legendBg() } }} />
      ) : noPoints()}
    </CheckCard>
  );
}

function PPCheck({ result, name }) {
  const e = result.plot?.empirical;
  const s = ppSummary(e, result.unit);
  const traces = e ? [
    { type: "scatter", mode: "lines", x: [0, 1], y: [0, 1], line: { color: REFERENCE, width: 1, dash: "dash" },
      hoverinfo: "skip", name: "Where the points should lie" },
    dataPoints({ x: e.model_F, y: e.F, name: "Failures", customdata: e.x,
                 hovertemplate: "at %{customdata:,.4~g}: model %{x:.2f}, data %{y:.2f}<extra></extra>" }),
  ] : [];
  return (
    <CheckCard chart question="Are the failures where the model expects?" term="P-P plot"
               finding={s?.words || null}>
      {e ? (
        <Plot fill data={traces} download={`${name || result.distribution} — P-P plot`}
              layout={{ ...SMALL, showlegend: false,
                        xaxis: { title: { text: "Model's fraction failed" }, range: [0, 1] },
                        yaxis: { title: { text: "Data's fraction failed" }, range: [0, 1] } }} />
      ) : noPoints()}
    </CheckCard>
  );
}

// "Does the distribution fit the data at all?": the Anderson-Darling statistic, and its bootstrap p-value
// on asking (never inside the fit: it refits the model). AIC only ranks; this is the check that the best of
// them describes the data. Shown as the numbers, never a verdict or a reading.
function GofTestCheck({ result, modelId }) {
  const gof = useGofPValue(result.gof_test || null, modelId, result.functions?.gof_test_path || null);
  if (result.distribution_id === "mixture" || result.no_finite_maximum) return null;
  const test = gof.test;
  const p = test?.p_value;
  // A model saved before fits carried the statistic: the button still works it out.
  const legacy = !test && modelId ? { ...gof, canRun: true } : null;
  return (
    <CheckCard question="Does the distribution fit the data at all?" term="Anderson-Darling test"
               finding={p != null ? `Anderson-Darling p-value: ${p < 0.001 ? "< 0.001" : formatNumber(p, { sig: 2 })}` : null}>
      {test ? <FitTest test={test} bare gof={gof} />
        : legacy ? <PValueButton gof={legacy} />
        : <p className="text-muted">No test for this fit.</p>}
    </CheckCard>
  );
}

// "Which pairs of parameter values fit the data?": the log-likelihood over the two parameters, with the 90%
// joint region's edge (likelihood ratio), for a two-parameter distribution. Worked out on asking (the model's
// own endpoint, or an unsaved fit's contour_path), never stored with the fit.
function ContourCheck({ result, name, modelId }) {
  const path = result.functions?.contour_path || null;
  const key = modelId || path;
  const two = result.kind === "distribution" && result.distribution_id !== "mixture" && !result.no_finite_maximum
    && (result.params || []).length === 2;
  const { value: c, loading, error } = useFetched(null, () => likelihoodContour(modelId, modelId ? null : path),
                                                  two ? key : null);
  if (!two || !key) return null;
  const fig = contourFigure(c, result.distribution_id, result.unit);
  const term = "likelihood contour, likelihood-ratio region";
  if (loading) return <CheckCard question="Which pairs of parameter values fit the data?" term={term} finding="Working out the contour…" />;
  if (error || !fig) {
    return <CheckCard question="Which pairs of parameter values fit the data?" term={term}
                      finding={`Not available. ${error || c?.reason || ""}`.trim()} />;
  }
  return (
    <CheckCard chart question="Which pairs of parameter values fit the data?" term={term} finding={fig.finding}
               footer={c.method}>
      <Plot fill data={fig.traces} download={`${name || result.distribution} — likelihood contour`}
            layout={{ ...SMALL, xaxis: { title: { text: fig.xTitle } }, yaxis: { title: { text: fig.yTitle } },
                      showlegend: true, legend: { x: 1, xanchor: "right", y: 1, yanchor: "top", bgcolor: legendBg() } }} />
    </CheckCard>
  );
}

function DistributionDiagnostics({ result, name, compare, onPick, modelId }) {
  return (
    <ChecksGrid
      side={
        <>
          <WarningCard result={result} />
          <CompareCheck result={result} compare={compare} onPick={onPick} cacheKey={modelId} showReasons
                        question={result.distribution_id === "mixture" ? "Is a mixture worth it?" : undefined} />
          <GofTestCheck result={result} modelId={modelId} />
          <FitStatsCard gof={result.gof} n={result.n} note={result.gof_note} />
        </>
      }
    >
      <CurveOverData result={result} name={name} />
      <PPCheck result={result} name={name} />
      <ContourCheck result={result} name={name} modelId={modelId} />
    </ChecksGrid>
  );
}

// ---- Royston-Parmar ---------------------------------------------------------

function FlexibleDiagnostics({ result, name, compare, modelId }) {
  const c = result.functions?.curves || {};
  const shape = hazardShape(c.x, c.hf);
  return (
    <ChecksGrid
      side={
        <>
          <WarningCard result={result} />
          <CompareCheck result={result} compare={compare} cacheKey={modelId}
                        question="Does a plain distribution fit as well?" />
          <FitStatsCard gof={result.gof} n={result.n} note={result.gof_note} />
        </>
      }
    >
      <CheckCard chart question="Is the hazard shape believable?" term="fitted hazard rate"
                 finding={shape ? shape.words : null}>
        {c.hf ? (
          <Plot fill data={[fitLine({ x: c.x, y: c.hf, name: "Hazard rate", hovertemplate: "%{x:,.4~g}: h=%{y:.3~g}<extra></extra>" })]}
                download={`${name || result.distribution} — hazard rate`}
                layout={{ ...SMALL, showlegend: false, xaxis: tAxis(result.unit),
                          yaxis: { title: { text: "Hazard rate, h(t)" }, rangemode: "tozero" } }} />
        ) : <p className="text-muted">This model gives no hazard rate.</p>}
      </CheckCard>
    </ChecksGrid>
  );
}

// ---- Discrete ---------------------------------------------------------------

function DiscreteDiagnostics({ result, name }) {
  const k = result.counts;
  const u = result.unit ? unitInText(result.unit) : "count";
  const s = countsSummary(k, result.unit);
  return (
    <ChecksGrid side={<>
      <WarningCard result={result} />
      {/* Best fit for counts: the ranking of every discrete model on the same counts. */}
      {(result.selection?.candidates?.length || 0) > 1 && (
        <CompareCheck result={result} currentId={result.distribution_id} showReasons
                      question="Would another count model fit better?" />
      )}
      <FitStatsCard gof={result.gof} n={result.n} />
    </>}>
      <CheckCard chart question="Do the failures at each count match the model?" term="observed against expected"
                 finding={s ? `${s.words} Units still running count only up to the count they reached.` : null}>
        {k ? (
          <Plot fill download={`${name || result.distribution} — observed and expected failures`}
                data={[
                  { type: "bar", x: k.k, y: k.failed, name: "Failed (the data)", marker: { color: withAlpha(INK, 0.35) } },
                  { type: "scatter", mode: "lines+markers", x: k.k, y: k.expected, name: "Expected (the model)",
                    line: { color: COLORWAY[0], width: 2 }, marker: { size: 6 } },
                ]}
                layout={{ ...SMALL, bargap: 0.25, showlegend: true,
                          xaxis: { title: { text: `Failed at (${u})` } },
                          yaxis: { title: { text: "Units" }, rangemode: "tozero" } }} />
        ) : noPoints()}
      </CheckCard>
    </ChecksGrid>
  );
}

// ---- Regression -------------------------------------------------------------

function useFetched(stored, fetcher, key) {
  const [got, setGot] = useState(null);
  useEffect(() => {
    if (stored || !key) return undefined;
    let live = true;
    setGot(null);
    fetcher().then((v) => live && setGot({ v })).catch((err) => live && setGot({ error: err.message }));
    return () => { live = false; };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [stored, key]);
  return { value: stored || got?.v || null, loading: !stored && !!key && !got, error: got?.error || null };
}

// The PH test's result as numbers: its global p, then any covariate below its level.
function phResult(ph) {
  const flagged = (ph.flagged || []).map((c) => termName(c).label);
  return [`Global ${pText(ph.global?.p)}`, flagged.length ? `p < ${ph.alpha}: ${flagged.join(", ")}` : null]
    .filter(Boolean).join(" · ");
}

function ResidualChecks({ result, name }) {
  const path = result.functions?.residuals_path;
  const ph = result.diagnostics?.ph_test;
  const { value: res, loading, error } = useFetched(null, () => getResiduals(path), path);
  const [which, setWhich] = useState(0);
  const u = result.unit ? ` (${unitInText(result.unit)})` : "";
  const dots = (color) => ({ type: "scatter", mode: "markers", marker: { size: 4, color, opacity: 0.55 }, hoverinfo: "x+y" });
  const empty = (text) => <p className="text-muted">{text}</p>;
  const body = (draw) => (loading ? empty("Calculating the residuals…")
    : error ? empty(`Couldn't load the residuals: ${error}`)
    : !res ? empty("No residuals for this model.")
    : draw());
  const sch = res?.schoenfeld || [];
  const s = sch[Math.min(which, sch.length - 1)];
  const odd = res?.available ? oddUnits(res.deviance) : null;
  // None of the three can be drawn, for one reason: say it once, on one line.
  if (res && !res.available) {
    return (
      <EmptyState inline className="rg-residuals">
        <b>Residual plots (Schoenfeld, martingale, deviance).</b> {res.reason || "Not available for this model."}
      </EmptyState>
    );
  }
  return (
    <>
      <CheckCard chart question="Does each effect stay constant over time?" term="Schoenfeld residuals, PH test"
                 figure={ph?.available ? checkFigure({ symbol: "χ²", statistic: ph.global?.statistic, p: ph.global?.p }) : null}
                 finding={ph?.available ? phResult(ph)
                   : ph?.reason ? ph.reason.replace(/^Not available:\s*/, "") : null}
                 footer={sch.length > 1 && (
                   <Select value={String(Math.min(which, sch.length - 1))} onChange={(v) => setWhich(Number(v))}
                           ariaLabel="Covariate" options={sch.map((x, i) => ({ value: String(i), label: termName(x.covariate).label }))} />
                 )}>
        {body(() => (s ? (
          <Plot fill download={`Scaled Schoenfeld residuals — ${termName(s.covariate).label}`}
                data={[
                  { ...dots(COLORWAY[0]), x: s.x, y: s.y, name: termName(s.covariate).label },
                  { type: "scatter", mode: "lines", x: s.trend.x, y: s.trend.y, line: { color: COLORWAY[0], width: 2 },
                    name: "Trend", hoverinfo: "skip" },
                ]}
                layout={{ ...SMALL, showlegend: false, shapes: [referenceShape({ y: s.coef, line: { dash: "dot" } })],
                          xaxis: { title: { text: `Failure time${u}` } },
                          yaxis: { title: { text: `Effect of ${termName(s.covariate).label}, β(t)` } } }} />
        ) : empty("No covariates to check.")))}
      </CheckCard>
      <CheckCard chart question="Is each effect a straight line?" term="martingale residuals">
        {body(() => (
          <Plot fill download={`${name || "Model"} — martingale residuals`}
                data={[{ ...dots(COLORWAY[0]), x: res.martingale.x, y: res.martingale.y, name: "martingale" }]}
                layout={{ ...SMALL, showlegend: false, shapes: [referenceShape({ y: 0, line: { dash: "dot" } })],
                          xaxis: { title: { text: "Linear predictor" } }, yaxis: { title: { text: "Martingale residual" } } }} />
        ))}
      </CheckCard>
      <CheckCard chart question="Any odd units?" term="deviance residuals"
                 finding={odd?.words || null}>
        {body(() => (
          <Plot fill download={`${name || "Model"} — deviance residuals`}
                data={[{ ...dots(COLORWAY[0]), x: res.deviance.x, y: res.deviance.y, name: "deviance" }]}
                layout={{ ...SMALL, showlegend: false,
                          shapes: [referenceShape({ y: 2.5, line: { dash: "dot" } }), referenceShape({ y: -2.5, line: { dash: "dot" } })],
                          xaxis: { title: { text: "Linear predictor" } }, yaxis: { title: { text: "Deviance residual" } } }} />
        ))}
      </CheckCard>
    </>
  );
}

// The model's own assumption checks (SurPyval's diagnose()): a table of
// tests with each one's statistic and p-value; no reading and no advice.
function ModelChecksCard({ checks }) {
  if (!checks) return null;
  if (!checks.available) {
    return <CheckCard question="Do the model's own assumptions hold?"
                      finding={checks.reason || "Not available for this model."} />;
  }
  const rows = checkRows(checks);
  return (
    <CheckCard question="Do the model's own assumptions hold?" term="model checks">
      <div className="rs-table-wrap">
        <table className="table table-compact">
          <thead><tr><th>Check</th><th>Covariate</th><th className="num">Statistic</th><th className="num">p-value</th></tr></thead>
          <tbody>
            {rows.map((r) => (
              <tr key={r.key} title={r.detail}>
                <td>{r.title}<span className="text-muted xs"> · {r.sub}</span></td>
                <td>{r.covariates || "—"}</td>
                <td className="num">{r.statistic || "—"}</td>
                <td className="num">{r.p ? r.p.replace(/^p (= )?/, "") : "—"}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </CheckCard>
  );
}

const n2 = (v) => formatDecimals(v, { min: 2, max: 2 });
const n3 = (v) => formatDecimals(v, { min: 3, max: 3 });

function AccuracyChecks({ result, modelId }) {
  const stored = result.validation;
  const { value: v, loading, error } = useFetched(stored, () => getModelValidation(modelId), stored ? null : modelId);
  const u = result.unit ? ` ${unitInText(result.unit)}` : "";
  const time = (t) => formatNumber(t);
  if (loading) return <CheckCard question="How good is this model?" finding="Scoring the model against its data…" />;
  if (!v || error || !v.available) {
    const reason = error ? "The scores couldn't be loaded." : v?.reason || "Not computed for this model.";
    return <CheckCard question="How good is this model?" finding={`Not available. ${reason.replace(/^Not available:\s*/, "")}`} />;
  }
  const c = v.concordance;
  const b = v.brier;
  return (
    <>
      <CheckCard question="Does it put units in the right order?" term="Harrell's C"
                 footer={(v.note || v.sample_note) && <p className="text-muted">{v.note} {v.sample_note || ""}</p>}>
        <p className="mf-big-number">{n2(c.value)}</p>
        <p className="text-muted">Reference: 0.5 = random order, 1 = perfect order.</p>
      </CheckCard>
      <CheckCard question="How far off are its predictions?" term="integrated Brier score"
                 finding={b ? null : "Not available: too few distinct failure times to score over."}>
        {b && (
          <>
            <p className="mf-big-number">{n3(b.model)}</p>
            <p className="text-muted">
              No-covariate baseline (one survival curve for every unit): {n3(b.baseline)}. Lower is better; from{" "}
              {time(b.from)} to {time(b.to)}{u}.
            </p>
          </>
        )}
      </CheckCard>
      <CheckCard chart={v.auc?.length > 0} question="Does it tell failed from running?" term="time-dependent AUC"
                 finding="Reference: 0.5 = random, 1 = perfect separation of failed from running units.">
        {v.auc?.length > 0 ? (
          <Plot fill data={[{ type: "bar", x: v.auc.map((a) => `by ${time(a.time)}${u}`), y: v.auc.map((a) => a.value),
                              marker: { color: COLORWAY[0] }, hovertemplate: "%{x}: %{y:.2f}<extra></extra>" }]}
                layout={{ ...SMALL, showlegend: false, yaxis: { range: [0, 1], title: { text: "AUC" } },
                          xaxis: { type: "category" }, shapes: [referenceShape({ y: 0.5, line: { dash: "dot" } })] }} />
        ) : <p className="text-muted">Not available for this model.</p>}
      </CheckCard>
    </>
  );
}

const VIEWS = [
  { value: "assumptions", label: "Assumptions" },
  { value: "accuracy", label: "Predictive accuracy" },
  { value: "stats", label: "Fit statistics" },
];

function RegressionDiagnostics({ result, name, modelId }) {
  const [view, setView] = useState("assumptions");
  const stats = <FitStatsCard gof={result.gof} n={result.n} note={result.gof_note} />;
  if (result.tvc) {
    return (
      <ChecksGrid side={<><WarningCard result={result} />{stats}</>}>
        <CheckCard question="Do the fixed-covariate checks apply?"
                   finding="No: each unit's covariates change along its life, so the proportional-hazards test, the residuals and the ranking scores (which take one set of values per unit) don't apply here." />
      </ChecksGrid>
    );
  }
  const toolbar = (
    <SegmentedControl label="Which checks" size="sm" value={view} onChange={setView} options={VIEWS} />
  );
  if (view === "stats") {
    return <ChecksGrid toolbar={toolbar} side={<WarningCard result={result} />}>{stats}</ChecksGrid>;
  }
  if (view === "accuracy") {
    return <ChecksGrid toolbar={toolbar} side={stats}><AccuracyChecks result={result} modelId={modelId} /></ChecksGrid>;
  }
  return (
    <ChecksGrid toolbar={toolbar} className="rg-checks"
                side={<><WarningCard result={result} />
                  <RegressionChecks diagnostics={result.diagnostics} modelId={modelId}
                                    residualsPath={result.functions?.residuals_path} unit={result.unit} /></>}>
      <GroupCurvesCheck result={result} name={name} modelId={modelId} />
      {/* The residual plots are a Cox model's (and a proportional-hazards model's). */}
      {result.effect === "hazard" && !result.frailty ? <ResidualChecks result={result} name={name} /> : null}
      <ModelChecksCard checks={result.diagnostics?.model_checks} />
    </ChecksGrid>
  );
}

// ---- Condition and life ---------------------------------------------------------

export function JointDiagnostics({ results, name, PathChart }) {
  const r = results || {};
  const extra = [
    r.log_likelihood != null && { id: "log_likelihood", label: "Log-likelihood", value: r.log_likelihood },
    r.aic != null && { id: "aic", label: "AIC", value: r.aic },
  ].filter(Boolean);
  return (
    <ChecksGrid
      side={
        <>
          <CheckCard question="Did the fit settle?" term="maximum likelihood"
                     finding={r.fit_ok ? "Yes: the fit reached a verified maximum."
                       : "No: the fit didn't reach a verified maximum, so treat these numbers with care."} />
          <FitStatsCard gof={extra} n={r.n_items} />
          {(r.notes || []).length > 0 && (
            <Panel mode="inline" compact title="Notes">
              {r.notes.map((n) => <p className="text-muted sm mf-pad" key={n}>{n}</p>)}
            </Panel>
          )}
        </>
      }
    >
      <CheckCard chart question={`Do the units' readings follow the fitted path?`} term={`${(r.path_label || "").toLowerCase()} path`}
                 finding={`Faint lines: some units' readings of ${r.marker || "the reading"}. The band is where ${levelPct(r.confidence ?? 0.95)} of units' true paths lie (a new unit with typical covariates).`}>
        <PathChart results={r} name={name} fill />
      </CheckCard>
    </ChecksGrid>
  );
}

export default function Diagnostics({ result, name, compare, onPick, modelId }) {
  switch (result.kind) {
    case "regression":
      return <RegressionDiagnostics result={result} name={name} modelId={modelId} />;
    case "flexible":
      return <FlexibleDiagnostics result={result} name={name} compare={compare} modelId={modelId} />;
    case "discrete":
      return <DiscreteDiagnostics result={result} name={name} />;
    default:
      return <DistributionDiagnostics result={result} name={name} compare={compare} onPick={onPick} modelId={modelId} />;
  }
}

