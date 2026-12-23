// Correlated lives (two or more lives of one unit joined by a copula), in the model
// frame's tabs: "Joint reliability" (the times first, then the chance every life survives
// and the chance every life has failed by its own time, with their 90% one-sided bounds,
// each beside what unrelated lives would give; the charts are CorrelatedLivesCharts),
// "Model characteristics" (each life's distribution and B-lives, the copula and its
// dependence parameter with its 90% two-sided interval, the families compared, the joint
// chances at each life's B10 and median) and Data. Labelled numbers only: what a
// dependence parameter means is in the guide. A fresh fit asks its functions.joint_path; a
// saved model its /joint-reliability route (the same field).
import { useEffect, useRef, useState } from "react";
import { useSearchParams } from "react-router-dom";
import CorrelatedLivesCharts from "./CorrelatedLivesCharts.jsx";
import DataTab from "./model/DataTab.jsx";
import { ModelTabs } from "./model/ModelFrame.jsx";
import { PlotPanel, ScrollCard, TablePanel } from "./model/ModelLayouts.jsx";
import Panel from "./Panel.jsx";
import ResultSummary from "./ui/ResultSummary.jsx";
import Field from "./ui/Field.jsx";
import { TextInput } from "./ui/Controls.jsx";
import { jointReliability } from "../api.js";
import { modelTabs, resolveTab } from "../modelFrame.js";
import { formatNumber, formatRange } from "../format.js";
import { askedOf, keepAsked } from "../calcMemory.js";
import { unitInText } from "./unitText.js";
import { LEVEL_TEXT } from "../levels.js";
import { RunButton } from "./ToolPage.jsx";
import { addressOfTimes, eachLifeRows, jointTiles, parseJointTimes, pct3, timesOfAddress } from "../correlatedLives.js";

// The times start on each life's own B10 (worked out with the fit). The last ones asked are kept: a fit's
// go with it when it's saved, a saved model's are in the page's address, so a copied link opens on them.
function JointCalculator({ result, modelId }) {
  const lives = result.lives || [];
  const u = unitInText(result.unit || "");
  const first = (result.joint || [])[0];
  const [query, setQuery] = useSearchParams();
  const [start] = useState(() => (modelId ? timesOfAddress(query.get("at"), lives.length)
    || timesOfAddress(askedOf(modelId, result.unit).t, lives.length) : null));
  const [texts, setTexts] = useState(() => (start || first?.at || lives.map(() => "")).map((v) => (v === "" ? "" : formatNumber(v, { sig: 5 }))));
  const [answer, setAnswer] = useState(start ? null : first || null);
  const [error, setError] = useState(null);
  const [busy, setBusy] = useState(false);
  // A saved model with no id to go by is on a shared page or in a report: its reader may not be signed in,
  // so there's nobody to ask, and the figures at the B10s stand alone.
  const saved = /^\/api\/models\//.test(result.functions?.joint_path || "");
  const path = saved && !modelId ? null : result.functions?.joint_path;

  const work = async (at) => {
    if (!path) return;
    setBusy(true);
    try {
      setAnswer(await jointReliability(path, at));
      const asked = addressOfTimes(at);
      keepAsked(modelId, result.unit, { t: asked });
      if (modelId) setQuery((q) => { q.set("at", asked); return q; }, { replace: true });
    } catch (err) {
      setError(err.message || "Those times couldn't be used.");
    } finally {
      setBusy(false);
    }
  };
  // The times kept, worked out as the page opens.
  const opened = useRef(false);
  useEffect(() => {
    if (opened.current || !start) return;
    opened.current = true;
    work(start);
  });

  const ask = (e) => {
    e?.preventDefault();
    const parsed = parseJointTimes(texts, lives.map((l) => l.column));
    setError(parsed.error || null);
    if (!parsed.error) work(parsed.at);
  };

  return (
    <>
      {path && (
        <form className="stack gap-3" onSubmit={ask}>
          {lives.map((life, k) => (
            <Field key={life.column} label={`Time for ${life.column}${u ? ` (${u})` : ""}`}>
              <TextInput value={texts[k] ?? ""} inputMode="decimal"
                         onChange={(ev) => setTexts((t) => t.map((v, i) => (i === k ? ev.target.value : v)))} />
            </Field>
          ))}
          <RunButton busy={busy} type="submit" />
        </form>
      )}
      {error && <p className="text-muted sm" role="alert">{error}</p>}
      {answer && (
        <ResultSummary stats={jointTiles(answer, lives, u)}>
          If unrelated: each life&rsquo;s own chances multiplied together. Bounds are {LEVEL_TEXT} one-sided
          {answer.all_fail != null ? ", lower on surviving and upper on failing." : " (lower)."}
        </ResultSummary>
      )}
      {eachLifeRows(answer, lives).length > 0 && (
        <div className="maint-scroll">
          <table className="table table-compact table-numbers">
            <thead><tr><th>On its own</th><th>At{u ? ` (${u})` : ""}</th><th>Survives</th><th>Fails</th></tr></thead>
            <tbody>
              {eachLifeRows(answer, lives).map((row) => (
                <tr key={row.life}><td>{row.life}</td><td>{row.at}</td><td>{row.reliability}</td><td>{row.failure}</td></tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </>
  );
}

// An interval's two ends, its level in the column's heading.
const interval = (ci) => (ci ? formatRange(ci[0], ci[1]) : "—");

function ParamRows({ params }) {
  return (params || []).map((p) => (
    <tr key={p.name}>
      <td><code>{p.name}</code>{p.words ? ` ${p.words}` : ""}</td>
      <td>{formatNumber(p.value, { sig: 4 })}</td>
      <td>{interval(p.ci)}</td>
    </tr>
  ));
}

// Every life at its own B10, then at its own median: both chances, each beside the lives unrelated.
function JointRows({ rows }) {
  const bounded = (v, b, sign) => (b == null ? pct3(v) : `${pct3(v)} (${sign} ${pct3(b)})`);
  return (
    <div className="maint-scroll">
      <table className="table table-compact table-numbers">
        <thead><tr><th>Every life at its own</th><th>Survive</th><th>If unrelated</th><th>Fail</th><th>If unrelated</th></tr></thead>
        <tbody>
          {rows.map((row) => (
            <tr key={row.label}>
              <td>{/B10/.test(row.label) ? "B10" : "Median"}</td>
              <td>{bounded(row.reliability, row.lower, "≥")}</td><td>{pct3(row.independent)}</td>
              <td>{bounded(row.all_fail, row.all_fail_upper, "≤")}</td><td>{pct3(row.all_fail_independent)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

// Every copula tried (or the one chosen), with a row for no copula at all, by AIC.
function CopulasCompared({ rows, note }) {
  const noted = rows.some((r) => r.note);
  return (
    <ScrollCard title="Copulas compared" sub={note}>
      <table className="table table-compact table-numbers">
        <thead><tr><th>Copula</th><th>AIC</th><th>ΔAIC</th>{noted && <th>Note</th>}</tr></thead>
        <tbody>
          {rows.map((r) => (
            <tr key={r.id}>
              <td>{r.name}{r.chosen ? " (kept)" : ""}</td>
              <td>{r.aic != null ? formatNumber(r.aic, { sig: 6 }) : "—"}</td>
              <td>{r.delta_aic != null ? formatNumber(r.delta_aic, { sig: 3 }) : "—"}</td>
              {noted && <td>{r.note || ""}</td>}
            </tr>
          ))}
        </tbody>
      </table>
    </ScrollCard>
  );
}

function Characteristics({ result }) {
  const cop = result.copula || {};
  const u = unitInText(result.unit || "");
  const b = (life, label) => (life.life?.b_lives || []).find((x) => x.label === label);
  const heading = (text) => <p className="text-muted sm mf-pad">{text}</p>;
  return (
    <TablePanel
      main={
        <ScrollCard title="Each life and the copula" sub={`Intervals are ${LEVEL_TEXT} two-sided; bounds on a life or a chance, ${LEVEL_TEXT} one-sided${u ? `. Lives in ${u}` : ""}.`}>
          {heading(`Copula: ${cop.name || "—"}`)}
          <div className="maint-scroll">
            <table className="table table-compact table-numbers">
              <thead><tr><th>Parameter</th><th>Value</th><th>{LEVEL_TEXT} interval</th></tr></thead>
              <tbody>
                <ParamRows params={cop.params} />
                {cop.kendall_tau != null && (
                  <tr>
                    <td>Kendall&rsquo;s τ</td><td>{formatNumber(cop.kendall_tau, { sig: 3 })}</td>
                    <td>{interval(cop.kendall_tau_ci)}</td>
                  </tr>
                )}
              </tbody>
            </table>
          </div>
          {heading("Each life")}
          <div className="maint-scroll">
            <table className="table table-compact table-numbers">
              <thead><tr><th>Life</th><th>Distribution</th><th>Failed</th><th>Running</th><th>B10</th><th>{LEVEL_TEXT} bound</th><th>B50</th></tr></thead>
              <tbody>
                {(result.lives || []).map((life) => (
                  <tr key={life.column}>
                    <td>{life.column}</td><td>{life.distribution}</td>
                    <td>{formatNumber(life.failures)}</td><td>{formatNumber(life.running)}</td>
                    <td>{formatNumber(b(life, "B10")?.value)}</td>
                    <td>{b(life, "B10")?.lower != null ? `≥ ${formatNumber(b(life, "B10").lower)}` : "—"}</td>
                    <td>{formatNumber(b(life, "B50")?.value)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          {heading("Each life's parameters")}
          <div className="maint-scroll">
            <table className="table table-compact table-numbers">
              <thead><tr><th>Life</th><th>Parameter</th><th>Value</th><th>{LEVEL_TEXT} interval</th></tr></thead>
              <tbody>
                {(result.lives || []).flatMap((life) => (life.params || []).map((p) => (
                  <tr key={`${life.column}-${p.name}`}>
                    <td>{life.column}</td><td><code>{p.name}</code></td><td>{formatNumber(p.value, { sig: 4 })}</td>
                    <td>{interval(p.ci)}</td>
                  </tr>
                )))}
              </tbody>
            </table>
          </div>
          {(result.joint || []).length > 0 && (
            <>
              {heading("The chance every life survives, and the chance every life has failed")}
              <JointRows rows={result.joint} />
            </>
          )}
        </ScrollCard>
      }
      side={<>
        <Panel mode="inline" compact className="mf-flex-none" title="Fit"
               facts={[
                 ...(result.gof || []).map((g) => ({ key: g.id, label: g.label, value: formatNumber(g.value, { sig: 6 }) })),
                 { key: "n", label: "Units", value: formatNumber(result.n) },
               ]}>
          <p className="text-muted xs mf-pad">{cop.method}</p>
        </Panel>
        {result.comparison && <CopulasCompared rows={result.comparison} note={result.comparison_note} />}
      </>}
    />
  );
}

export default function CorrelatedLivesResult({ result, modelId = null, split = null, datasetId = null, tab: wanted = undefined, onTab = null }) {
  const tabs = modelTabs(result) || [];
  const [own, setOwn] = useState(() => resolveTab(tabs, wanted));
  const tab = resolveTab(tabs, wanted !== undefined && onTab ? wanted : own);
  const setTab = (id) => { setOwn(id); onTab?.(id); };

  let body = null;
  if (tab === "together") {
    body = (
      <PlotPanel
        plot={<CorrelatedLivesCharts result={result} />}
        side={<>
          <JointCalculator key={modelId || "fresh"} result={result} modelId={modelId} />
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
