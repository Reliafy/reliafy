// Correlated lives (two or more lives of one unit joined by a copula), in the model
// frame's tabs: "Joint reliability" (the chance every life survives its own time, with
// its 90% one-sided lower bound, at any times typed; each life's own reliability and
// their product beside it; the curve with every life at the same time), "Model
// characteristics" (each life's distribution and B-lives, the copula and its dependence
// parameter with its 90% two-sided interval, the families compared) and Data. Labelled
// numbers only: what a dependence parameter means is in the guide. A fresh fit asks its
// functions.joint_path; a saved model its /joint-reliability route (the same field).
import { useState } from "react";
import Plot from "./Plot.jsx";
import DataTab from "./model/DataTab.jsx";
import { ModelTabs } from "./model/ModelFrame.jsx";
import { PlotCard, PlotPanel, ScrollCard, TablePanel } from "./model/ModelLayouts.jsx";
import Panel from "./Panel.jsx";
import ResultSummary from "./ui/ResultSummary.jsx";
import Field from "./ui/Field.jsx";
import { TextInput } from "./ui/Controls.jsx";
import { jointReliability } from "../api.js";
import { modelTabs, resolveTab } from "../modelFrame.js";
import { formatBound, formatNumber } from "../format.js";
import { bandPair, fitLine, referenceLine } from "../plotTheme.js";
import { unitInText } from "./unitText.js";
import { LEVEL_TEXT } from "../levels.js";
import { RunButton } from "./ToolPage.jsx";
import { eachLifeRows, jointTiles, parseJointTimes, pct3 } from "../correlatedLives.js";

function JointCalculator({ result }) {
  const lives = result.lives || [];
  const u = unitInText(result.unit || "");
  const first = (result.joint || [])[0];
  const [texts, setTexts] = useState(() => (first?.at || lives.map(() => "")).map((v) => (v === "" ? "" : formatNumber(v))));
  const [answer, setAnswer] = useState(first || null);
  const [error, setError] = useState(null);
  const [busy, setBusy] = useState(false);
  const path = result.functions?.joint_path;

  const ask = async (e) => {
    e?.preventDefault();
    const parsed = parseJointTimes(texts, lives.map((l) => l.column));
    if (parsed.error) { setError(parsed.error); return; }
    setError(null);
    if (!path) return;
    setBusy(true);
    try {
      setAnswer(await jointReliability(path, parsed.at));
    } catch (err) {
      setError(err.message || "Those times couldn't be used.");
    } finally {
      setBusy(false);
    }
  };

  return (
    <>
      {answer && (
        <ResultSummary stats={jointTiles(answer, lives, u)}>
          Joint reliability: the chance every life survives its own time. {answer.all_fail != null
            ? `${lives.length > 2 ? "All" : "Both"} fail by t: the chance every life has failed by its own time. Bounds are ${LEVEL_TEXT} one-sided (lower on reliability, upper on failure).`
            : `Its bound is ${LEVEL_TEXT} one-sided (lower).`}
        </ResultSummary>
      )}
      {eachLifeRows(answer, lives, u).length > 0 && (
        <div className="maint-scroll">
          <table className="table table-compact table-numbers">
            <thead><tr><th>Life on its own</th><th>At</th><th>Reliability</th><th>Failure probability</th></tr></thead>
            <tbody>
              {eachLifeRows(answer, lives, u).map((row) => (
                <tr key={row.life}><td>{row.life}</td><td>{row.at}</td><td>{row.reliability}</td><td>{row.failure}</td></tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      <form className="cluster items-end gap-3" onSubmit={ask}>
        {lives.map((life, k) => (
          <Field key={life.column} label={`${life.column}${u ? ` (${u})` : ""}`}>
            <TextInput value={texts[k] ?? ""} inputMode="decimal" aria-label={`Time for ${life.column}`}
                       onChange={(ev) => setTexts((t) => t.map((v, i) => (i === k ? ev.target.value : v)))} />
          </Field>
        ))}
      </form>
      <RunButton busy={busy} onClick={ask} reason={!path ? "Fit the model again to use the calculator." : null} />
      {error && <p className="text-muted sm" role="alert">{error}</p>}
    </>
  );
}

function JointCurve({ result }) {
  const c = result.curve;
  if (!c?.x?.length) return <p className="text-muted">No curve for this model.</p>;
  const traces = [
    ...bandPair(c.x, c.lower, c.joint, { name: `${LEVEL_TEXT} one-sided lower bound` }),
    fitLine({ x: c.x, y: c.joint, name: "Every life survives to t" }),
    referenceLine({ x: c.x, y: c.independent, name: "Product of each life's reliability" }),
  ];
  return (
    <Plot fill data={traces} download={`${result.distribution} — joint reliability`}
          layout={{ xaxis: { title: { text: `t, every life (${unitInText(result.unit || "") || "time"})` }, rangemode: "tozero" },
                    yaxis: { title: { text: "Reliability" }, range: [0, 1.02] },
                    legend: { orientation: "h", y: 1.12 }, margin: { t: 16, r: 8 } }} />
  );
}

function ParamRows({ params }) {
  return (params || []).map((p) => (
    <tr key={p.name}>
      <td><code>{p.name}</code>{p.words ? ` ${p.words}` : ""}</td>
      <td>{formatNumber(p.value, { sig: 4 })}</td>
      <td>{formatBound(p.value, { lower: p.ci?.[0], upper: p.ci?.[1] }) || "—"}</td>
    </tr>
  ));
}

function Characteristics({ result }) {
  const cop = result.copula || {};
  const u = unitInText(result.unit || "");
  const b = (life, label) => (life.life?.b_lives || []).find((x) => x.label === label);
  const heading = (text) => <p className="text-muted sm mf-pad">{text}</p>;
  return (
    <TablePanel
      main={
        <ScrollCard title="Each life and the copula" sub={`Parameters with their ${LEVEL_TEXT} two-sided interval; B-lives with their ${LEVEL_TEXT} one-sided lower bound${u ? `, in ${u}` : ""}.`}>
          {heading(`Copula: ${cop.name || "—"}`)}
          <div className="maint-scroll">
            <table className="table table-compact table-numbers">
              <thead><tr><th>Parameter</th><th>Value</th><th>Interval</th></tr></thead>
              <tbody>
                <ParamRows params={cop.params} />
                {cop.kendall_tau != null && (
                  <tr>
                    <td>Kendall&rsquo;s τ</td><td>{formatNumber(cop.kendall_tau, { sig: 3 })}</td>
                    <td>{formatBound(cop.kendall_tau, { lower: cop.kendall_tau_ci?.[0], upper: cop.kendall_tau_ci?.[1] }) || "—"}</td>
                  </tr>
                )}
              </tbody>
            </table>
          </div>
          {heading("Each life")}
          <div className="maint-scroll">
            <table className="table table-compact table-numbers">
              <thead><tr><th>Life</th><th>Distribution</th><th>Failed</th><th>Running</th><th>B10</th><th>Lower bound</th><th>B50</th></tr></thead>
              <tbody>
                {(result.lives || []).map((life) => (
                  <tr key={life.column}>
                    <td>{life.column}</td><td>{life.distribution}</td>
                    <td>{formatNumber(life.failures)}</td><td>{formatNumber(life.running)}</td>
                    <td>{formatNumber(b(life, "B10")?.value)}</td>
                    <td>{formatBound(b(life, "B10")?.value, { lower: b(life, "B10")?.lower }, { side: "lower" }) || "—"}</td>
                    <td>{formatNumber(b(life, "B50")?.value)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          {heading("Each life's parameters")}
          <div className="maint-scroll">
            <table className="table table-compact table-numbers">
              <thead><tr><th>Life</th><th>Parameter</th><th>Value</th><th>Interval</th></tr></thead>
              <tbody>
                {(result.lives || []).flatMap((life) => (life.params || []).map((p) => (
                  <tr key={`${life.column}-${p.name}`}>
                    <td>{life.column}</td><td><code>{p.name}</code></td><td>{formatNumber(p.value, { sig: 4 })}</td>
                    <td>{formatBound(p.value, { lower: p.ci?.[0], upper: p.ci?.[1] }) || "—"}</td>
                  </tr>
                )))}
              </tbody>
            </table>
          </div>
          {result.comparison && (
            <>
              {heading(`Copulas compared. ${result.comparison_note || ""}`)}
              <div className="maint-scroll">
                <table className="table table-compact table-numbers">
                  <thead><tr><th>Copula</th><th>AIC</th><th>ΔAIC</th><th>Note</th></tr></thead>
                  <tbody>
                    {result.comparison.map((r) => (
                      <tr key={r.id}>
                        <td>{r.name}{r.chosen ? " (kept)" : ""}</td>
                        <td>{r.aic != null ? formatNumber(r.aic, { sig: 6 }) : "—"}</td>
                        <td>{r.delta_aic != null ? formatNumber(r.delta_aic, { sig: 3 }) : "—"}</td>
                        <td>{r.note || ""}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </>
          )}
        </ScrollCard>
      }
      side={
        <Panel mode="inline" compact title="Fit"
               facts={[
                 ...(result.gof || []).map((g) => ({ key: g.id, label: g.label, value: formatNumber(g.value, { sig: 6 }) })),
                 { key: "n", label: "Units", value: formatNumber(result.n) },
               ]}>
          <p className="text-muted xs mf-pad">{cop.method}</p>
        </Panel>
      }
    />
  );
}

export default function CorrelatedLivesResult({ result, split = null, datasetId = null, tab: wanted = undefined, onTab = null }) {
  const tabs = modelTabs(result) || [];
  const [own, setOwn] = useState(() => resolveTab(tabs, wanted));
  const tab = resolveTab(tabs, wanted !== undefined && onTab ? wanted : own);
  const setTab = (id) => { setOwn(id); onTab?.(id); };

  let body = null;
  if (tab === "together") {
    body = (
      <PlotPanel
        plot={<PlotCard title="Every life surviving to the same time t"><JointCurve result={result} /></PlotCard>}
        side={<>
          <JointCalculator result={result} />
          {(result.joint || []).length > 0 && (
            <div className="maint-scroll">
              <table className="table table-compact table-numbers">
                <thead><tr><th>At</th><th>Joint reliability</th><th>Lower bound</th><th>Product</th></tr></thead>
                <tbody>
                  {result.joint.map((row) => (
                    <tr key={row.label}>
                      <td>{row.label}</td><td>{pct3(row.reliability)}</td>
                      <td>{formatBound(row.reliability, { lower: row.lower }, { side: "lower", fmt: pct3 }) || "—"}</td>
                      <td>{pct3(row.independent)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
          {(result.warnings || []).map((w) => <p key={w} className="text-muted xs">{w}</p>)}
        </>}
      />
    );
  } else if (tab === "chars") {
    body = <Characteristics result={result} />;
  } else if (tab === "data") {
    body = <DataTab result={result} split={split || result.split} datasetId={datasetId} />;
  }
  return <ModelTabs tabs={tabs} value={tab} onChange={setTab}>{body}</ModelTabs>;
}
