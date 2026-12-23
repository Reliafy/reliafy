// A repairable model's Diagnostics tab: "Can I trust this model?" as small
// checks titled with their question, the technical name in brackets and a
// one-line reading (components/model/ModelLayouts.jsx CheckCard), from what
// the fit already returns: the trend tests, the Duane plot of the data, each
// system against the model, the Cramér-von Mises test, the repair test
// (imperfect repair) and the fit statistics.
import { useState } from "react";
import { Link } from "react-router-dom";
import Plot from "./Plot.jsx";
import { CheckCard, ChecksGrid } from "./model/ModelLayouts.jsx";
import { CompareCheck, FitStatsCard } from "./model/Diagnostics.jsx";
import { DATA_INK, REFERENCE, dataPoints, fitLine, logTicks } from "../plotTheme.js";
import { formatDecimals, formatNumber } from "../format.js";
import {
  cvmCheck, dataText, duanePoints, fitSystemsHref, growingCheck, predictionCheckApplies, predictionRows, predictionWords, systemsCheck,
  observedSteps, trendCheck, trendMissing,
} from "../recurrentResults.js";
import { recurrentPredictionCheck } from "../api.js";
import Callout from "./ui/Callout.jsx";
import { ResultDetails } from "./ui/ResultSummary.jsx";
import useShowAnswer from "../useShowAnswer.js";
import { xTitle } from "./RecurrentCharts.jsx";
import { csvFileName } from "../csv.js";
import { pBelowText } from "../modelChecks.js";
import { duaneCsvRows } from "../recurrentCsv.js";

const SMALL = { margin: { t: 28, r: 10, b: 40, l: 54 } };
const pText = (p) => (p < 0.001 ? "p < 0.001" : `p = ${formatNumber(p, { sig: 2 })}`);
// Ticks a log axis can read whole ("20", not Plotly's bare "2" between 10 and 100).
const wholeTicks = (values) => {
  const v = values.filter((x) => Number.isFinite(x) && x > 0);
  return v.length ? logTicks(Math.min(...v), Math.max(...v), 5) || {} : {};
};
// Above the points: a growth test's climb from one corner to the other, so neither is clear of them.
const LEGEND = { orientation: "h", x: 0, xanchor: "left", y: 1.02, yanchor: "bottom" };

// "Is the failure rate changing?": the data's MCF against a straight line to
// its end (a constant rate). Bending above the line, failures come faster.
function TrendCheck({ r, name }) {
  const c = trendCheck(r);
  const obs = r.mcf?.observed || {};
  const end = r.end_of_observation ?? obs.x?.[obs.x.length - 1];
  const last = obs.mcf?.[obs.mcf.length - 1];
  const traces = [];
  if (end && last != null) {
    traces.push({ type: "scatter", mode: "lines", x: [0, end], y: [0, last],
                  line: { color: REFERENCE, width: 1, dash: "dash" }, hoverinfo: "skip", name: "A constant rate" });
  }
  const steps = observedSteps(r, 4);
  traces.push(dataPoints({ x: steps.x, y: steps.y, mode: "lines+markers", line: { color: DATA_INK, width: 1.25, shape: "hv" },
                           marker: { size: steps.sizes, line: { width: 0 } }, name: "The data" }));
  return (
    <CheckCard chart question="Is the failure rate changing?" term={c ? "Laplace and MIL-HDBK-189C trend tests" : null}
               finding={c?.words || trendMissing(r)}>
      <Plot fill data={traces} download={`${name} — trend`}
            layout={{ ...SMALL, legend: LEGEND, showlegend: true, xaxis: { title: { text: xTitle(r.unit) }, rangemode: "tozero" },
                      yaxis: { title: { text: r.trials ? "Failures so far" : "Failures per system" }, rangemode: "tozero" } }} />
    </CheckCard>
  );
}

// "Is reliability growing?": the Duane plot, the cumulative MTBF against time
// on log-log axes: rising is growth.
function GrowthCheck({ r, name }) {
  const c = growingCheck(r);
  const d = duanePoints(r);
  const unit = r.unit ? ` (${String(r.unit).toLowerCase()})` : "";
  const traces = [
    dataPoints({ x: d.observed.x, y: d.observed.y, name: "The data", marker: { size: 5, color: DATA_INK } }),
  ];
  if (d.fitted.x.length) traces.push(fitLine({ x: d.fitted.x, y: d.fitted.y, name: "The model" }));
  return (
    <CheckCard chart question="Is reliability growing?" term="Duane plot" finding={c?.words || null}>
      {d.observed.x.length > 1 ? (
        <Plot fill data={traces} download={`${name} — Duane plot`}
              csv={{ rows: () => duaneCsvRows(r), filename: csvFileName(name, "Duane plot") }}
              layout={{ ...SMALL, legend: LEGEND, showlegend: true,
                        xaxis: { type: "log", ...wholeTicks([...d.observed.x, ...d.fitted.x]), title: { text: `${xTitle(r.unit)}, log scale` } },
                        yaxis: { type: "log", ...wholeTicks([...d.observed.y, ...d.fitted.y]), title: { text: r.trials ? "Trials between failures, so far" : `Cumulative MTBF${unit}` } } }} />
      ) : <p className="text-muted">Too few failures to draw.</p>}
    </CheckCard>
  );
}

// "Does any system fail more than the model expects?": each system's
// failures against the model's expectation over its own window. A saved
// model links to fitting the top system (or a chosen set) by itself.
function SystemsCheck({ r, modelId }) {
  const c = systemsCheck(r);
  if (!c) return null;
  const top = c.rows[0]?.system;
  return (
    <CheckCard question="Does any system fail more than the model expects?" term="martingale residuals"
               finding={(
                 <>
                   {c.words}
                   {c.covers && <>{" "}{c.covers.text}</>}
                   {c.covers?.missing && modelId && <>{" "}<Link className="link" to={`/models/recurrent/new?from=${encodeURIComponent(modelId)}`}>Fit again with how many didn’t ›</Link></>}
                   {c.covers?.missing && !modelId && " The Model step takes how many there are."}
                 </>
               )} className="rec-systems"
               footer={(
                 <>
                   <p className="text-muted">Most excess failures first, each over its own window.</p>
                   {modelId && top && (
                     <p className="text-muted">
                       <Link className="link" to={fitSystemsHref(modelId, [top])}>Fit {top} alone ›</Link>
                       {" · "}
                       <Link className="link" to={fitSystemsHref(modelId)}>Fit some systems by themselves ›</Link>
                     </p>
                   )}
                 </>
               )}>
      <table className="table table-compact table-numbers">
        <thead><tr><th>System</th><th>Failures</th><th>Expected</th></tr></thead>
        <tbody>
          {c.rows.map((s) => (
            <tr key={s.system}>
              <td>{s.system}</td>
              <td>{formatNumber(s.failures)}</td>
              <td>{formatNumber(s.expected, { sig: 3 })}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </CheckCard>
  );
}

// "Is repair as good as new, or as bad as old?": the likelihood-ratio tests
// of the fit against each kind of repair (imperfect repair).
function RepairCheck({ rt }) {
  if (!rt) return null;
  const rows = [rt.perfect, rt.minimal].filter(Boolean);
  return (
    <CheckCard question="Is repair as good as new, or as bad as old?" term="repair test"
               footer={<p className="text-muted">Likelihood-ratio tests at the {Math.round((rt.level ?? 0.1) * 100)}% level (ruled out when {pBelowText(rt.level ?? 0.1)}).</p>}>
      <dl className="rec-stats-dl">
        {rows.map((h) => (
          <div key={h.hypothesis}>
            <dt>{h.hypothesis === "perfect repair" ? "As good as new" : h.hypothesis === "minimal repair" ? "As bad as old" : h.hypothesis}</dt>
            <dd>{h.rejected ? "ruled out" : "can't be ruled out"} · {pText(h.p_value)}</dd>
          </div>
        ))}
      </dl>
    </CheckCard>
  );
}

// "Which software model predicts best?": how each model, fitted to the
// failures so far, would have predicted each next one (the prequential
// likelihood, the u-plot and the y-plot, in numbers). Run on a saved model,
// kept with it.
function PredictionCheck({ r, modelId, p, setP }) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);
  const [ran, setRan] = useState(null); // run just now: its table is brought into view
  const tableRef = useShowAnswer(ran);
  if (!predictionCheckApplies(r) || (!p && !modelId)) return null;
  const run = async () => {
    setBusy(true);
    setError(null);
    try {
      const { result } = await recurrentPredictionCheck(modelId);
      setP(result);
      setRan(result);
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  };
  const rows = predictionRows(p);
  const dist = (v) => (v ? `${formatNumber(v.d, { sig: 2 })} (5% limit ${formatNumber(v.crit, { sig: 2 })})${v.beyond ? " · past it" : ""}` : "—");
  const words = predictionWords(p);
  const finding = words ? words.finding : busy ? "Refitting every model at every failure…" : null;
  return (
    <CheckCard question="Which software model predicts best?" term="prequential likelihood" finding={finding} className="rec-prediction"
               footer={(
                 <>
                   {p && <p className="text-muted">{words?.steps}</p>}
                   {p && <ResultDetails summary="How it is worked out"><p className="text-muted m-0">{p.method}</p></ResultDetails>}
                   {modelId && (
                     <button type="button" className="secondary" onClick={run} disabled={busy}>
                       {busy ? "Checking… (up to a minute)" : p ? "Run the check again" : "Run the prediction check"}
                     </button>
                   )}
                   {error && <Callout tone="danger">{error}</Callout>}
                 </>
               )}>
      {rows && (
        <div className="maint-scroll" ref={tableRef}>
          <table className="table table-compact table-numbers">
            <thead><tr><th>Model</th><th>Predicted</th><th>Δ log-likelihood</th><th>u-plot</th><th>Failures came</th><th>y-plot</th></tr></thead>
            <tbody>
              {rows.map((row) => (
                <tr key={row.id} className={row.id === r.model?.id ? "is-selected" : undefined}>
                  <td>{row.name}{row.id === r.model?.id && <span className="text-muted xs"> · this model</span>}</td>
                  <td title={row.failedReason || undefined}>{row.predicted} of {row.steps}</td>
                  <td>{row.delta == null ? (row.scored ? "—" : "not scored") : row.delta === 0 ? "0 (highest)" : `−${formatDecimals(row.delta, { min: 2, max: 2 })}`}</td>
                  <td>{dist(row.u)}</td>
                  <td>{row.u ? (row.u.side === "sooner" ? "sooner than predicted" : "later than predicted") : "—"}</td>
                  <td>{dist(row.y)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </CheckCard>
  );
}

export default function RecurrentDiagnostics({ r, name, modelId = null }) {
  const cvm = cvmCheck(r);
  // The check's table is wide: once it has run, it takes the width of the two charts rather than the side column.
  const [predicted, setPredicted] = useState(r.prediction_check || null);
  const prediction = <PredictionCheck r={r} modelId={modelId} p={predicted} setP={setPredicted} />;
  const wide = predictionRows(predicted) != null;
  return (
    <ChecksGrid
      className="rec-diag"
      side={
        <>
          {cvm && (
            <CheckCard question="Do the failure times follow the model?" term="Cramér-von Mises" figure={cvm.figure}
                       finding={cvm.words} />
          )}
          {r.selection?.candidates?.length > 0 && (
            <CompareCheck result={r} question="Which repairable model fits best?" showReasons
                          currentId={r.selection.winner?.id ?? r.selection.candidates[0].id} />
          )}
          {!wide && prediction}
          <RepairCheck rt={r.repair_test} />
          <SystemsCheck r={r} modelId={modelId} />
          <FitStatsCard gof={r.gof} note={dataText(r) ? `Fitted to ${dataText(r)}.` : null} />
        </>
      }
    >
      <TrendCheck r={r} name={name} />
      <GrowthCheck r={r} name={name} />
      {wide && prediction}
    </ChecksGrid>
  );
}
