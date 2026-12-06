import { usageText } from "../rbdMission.js";
import { useEffect, useMemo, useRef, useState } from "react";
import Plot from "./Plot.jsx";
import { getPhaseCovariates, rbdPhases } from "../api.js";
import { startBlocks, withPast } from "../missionSetup.js";
import { TextInput } from "./ui/Controls.jsx";
import { diagramGap } from "../rbdReadiness.js";
import { isNetwork, reliabilityPercent } from "../rbdMission.js";
import { graphSignature } from "./RbdValidation.jsx";
import ResultSummary, { ResultDetails } from "./ui/ResultSummary.jsx";
import { ACCENT, REFERENCE } from "../plotTheme.js";
import { formatCount, formatDecimals, formatNumber, formatPercent } from "../format.js";
import { unitInText } from "./unitText.js";
import "./RbdMission.css";
import ScrollCue from "./ui/ScrollCue.jsx";
import MissionCurve, { MissionProNote, driversText } from "./MissionCurve.jsx";
import { placeholderWarning } from "../explorerMissions.js";
import { InlineError } from "./ui/Callout.jsx";
import ColumnTip from "./ui/ColumnTip.jsx";

// The Calculator tab's "Phased mission" section (#160), under the diagram's
// own results when it has phases: the mission's reliability (exact, or
// simulated and said so), which phase is riskiest, one chart of where the
// missions fail, and the reliability at the end of each phase under Details.
// Worked out when the tab is open and the diagram or its phases change.

const pct = reliabilityPercent;

// ``currentState``: the calculator's As of now (the blocks' ages), so the mission flies from them.
export default function RbdPhasesResult({ graph, active, name, onEdit, currentState = null }) {
  const phases = graph?.phases;
  // A repairable diagram's phases are its next mission, with no repairs during it (the result says so).
  const eligible = !!phases?.length && !isNetwork(graph) && !diagramGap(graph);
  const asOf = currentState && Object.keys(currentState).length ? currentState : null;
  // Each aged block's stress so far (#906): what it ran at over its age, in place of the first phase's values.
  const [past, setPast] = useState({});
  const [covRows, setCovRows] = useState([]);
  const aged = useMemo(() => Object.entries(asOf || {}).filter(([, s]) => Number(s?.age) > 0)
    .map(([id, s]) => ({ block: id, age: Number(s.age), unit: graph?.unit || "",
                         label: (graph?.nodes || []).find((n) => n.id === id)?.data?.label || id })), [asOf, graph]);
  const covSig = eligible && aged.length ? JSON.stringify({ g: graphSignature(graph), p: phases || null }) : null;
  useEffect(() => {
    if (!active || !covSig) return undefined;
    let live = true;
    getPhaseCovariates(graph).then((d) => live && setCovRows(d?.rows || []), () => live && setCovRows([]));
    return () => { live = false; };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [active, covSig]);
  const pastBlocks = useMemo(() => startBlocks(aged, covSig ? covRows : []).filter((b) => b.keys.length), [aged, covRows, covSig]);
  const now = useMemo(() => withPast(asOf, past), [asOf, past]);
  const sig = useMemo(
    () => JSON.stringify({ g: graphSignature(graph), p: phases || null, c: graph?.ccf_groups || null, s: now }),
    [graph, phases, now]
  );
  const [state, setState] = useState({ sig: null, result: null, error: null, pro: false, loading: false });
  const latest = useRef(null);

  useEffect(() => {
    if (!active || !eligible || state.sig === sig) return undefined;
    const timer = window.setTimeout(() => {
      latest.current = sig;
      setState((s) => ({ ...s, loading: true }));
      rbdPhases(graph, now)
        .then((result) => latest.current === sig && setState({ sig, result, error: null, pro: false, loading: false }))
        .catch((e) => latest.current === sig && setState({ sig, result: null, error: e.message, pro: e.code === "pro_required", loading: false }));
    }, 300);
    return () => window.clearTimeout(timer);
    // graph is read through sig.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [active, eligible, sig]);

  if (!phases?.length) return null;
  if (!eligible) return null;
  const { result, error, loading } = state;
  const stale = state.sig !== sig;
  return (
    <section className="rbd-mission" aria-label="Phased mission" aria-busy={loading}>
      <MissionHead onEdit={onEdit} />
      {pastBlocks.length > 0 && <StressSoFar blocks={pastBlocks} value={past} onChange={setPast} />}
      {error && !stale && (state.pro ? <MissionProNote message={error} /> : <InlineError>{error}</InlineError>)}
      {!result && !error && <p className="text-muted">Working out the mission…</p>}
      {result && <MissionAnswer result={result} unit={graph.unit} name={name} dim={stale || loading} />}
    </section>
  );
}

// As of now's aged blocks whose covariates the phases set: the values each ran at over its age. Blank takes
// the first phase's values (said in the notes). One row a block, one box a covariate.
function StressSoFar({ blocks, value, onChange }) {
  const set = (id, key, x) => onChange({ ...value, [id]: { ...(value[id] || {}), [key]: x } });
  return (
    <ResultDetails summary={`Stress so far (${blocks.length} aged block${blocks.length === 1 ? "" : "s"})`}>
      <p className="text-muted sm">What each block ran at over its age, before the mission. Blank takes the first phase&apos;s values. Type a temperature with its unit (75 °C).</p>
      <ScrollCue>
        <table className="table table-compact">
          <thead><tr><th>Block</th><th className="num">Age</th><th>Stress so far</th></tr></thead>
          <tbody>
            {blocks.map((b) => (
              <tr key={b.block}>
                <td>{b.label}</td>
                <td className="num">{formatNumber(b.age)}{b.unit ? ` ${unitInText(b.unit)}` : ""}</td>
                <td>
                  <div className="cluster gap-2">
                    {b.keys.map((k) => (
                      <label key={k.key} className="cluster gap-1 items-center">
                        <span className="text-muted xs">{k.name}</span>
                        <TextInput size="compact" value={value[b.block]?.[k.key] ?? ""} aria-label={`${b.label}: ${k.name} so far`}
                                   placeholder={k.temperature ? `e.g. 75 ${k.unit || "°C"}` : "as phase 1"}
                                   onChange={(e) => set(b.block, k.key, e.target.value)} />
                        {!k.temperature && k.unit ? <span className="text-muted xs">{k.unit}</span> : null}
                      </label>
                    ))}
                  </div>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </ScrollCue>
    </ResultDetails>
  );
}

function MissionHead({ onEdit }) {
  return (
    <div className="rbd-mission-head">
      <h3>Phased mission</h3>
      {onEdit && (
        <button type="button" className="secondary sm" onClick={onEdit}>Edit phases</button>
      )}
    </div>
  );
}

function MissionAnswer({ result, unit, name, dim }) {
  const u = unit ? ` ${unitInText(unit)}` : "";
  const simulated = result.method === "simulated";
  const iv = result.interval;
  const risky = result.riskiest;
  const rows = result.phases || [];
  // Blocks with no model (a placeholder stands in): said with the answer, never left unsaid.
  const guessed = (result.placeholders || []).map((p) => p.label);
  const without = result.without_placeholders?.reliability ?? null;
  // Counted through every sub-system: "27 of 27 basic blocks are placeholders".
  const ph = placeholderWarning(result);
  const how = simulated
    ? `Simulated from ${iv?.n_samples ? formatCount(iv.n_samples) : "many"} missions.${result.method_reason ? ` ${result.method_reason}` : ""}`
    : "Worked out exactly.";
  const stats = [
    { label: result.current_state ? "Mission reliability, from ages now" : "Mission reliability", value: pct(result.reliability),
      hint: ph ? "not a real figure" : undefined },
    guessed.length && without != null
      ? { label: `Without ${guessed.length === 1 ? "that block" : "those blocks"}`, value: pct(without) } : null,
    simulated && iv ? { label: `Range (${Math.round((iv.confidence || 0.95) * 100)}%)`, value: `${pct(iv.lower)} to ${pct(iv.upper)}`,
      hint: "the simulation's precision" } : null,
    { label: "Mission length", value: `${formatNumber(result.duration)}${u}` },
    risky && rows.length > 1
      ? { label: "Riskiest phase", value: risky.name,
          hint: `${formatPercent(risky.failure_probability, { sig: 3 })} of missions fail in it · ${formatPercent(risky.share, { sig: 2 })} of the mission's failures` }
      : null,
  ].filter(Boolean);
  // Where the missions fail: one bar per phase, first phase on top.
  const names = rows.map((r) => r.name);
  const traces = [{
    type: "bar",
    orientation: "h",
    y: names,
    x: rows.map((r) => r.failure_probability),
    marker: { color: ACCENT },
    hovertemplate: "%{y}: %{x:.3~%} of missions fail in it<extra></extra>",
  }];
  const chartH = Math.min(360, 70 + 34 * rows.length);
  return (
    <div className={"rbd-mission-body" + (dim ? " is-stale" : "")}>
      <ResultSummary tone={ph ? "caveat" : "neutral"} stats={stats}>
        {ph && !guessed.length ? <>Not a real figure yet: {ph.count}. Give the blocks inside a model.</> : null}
        {guessed.length ? (
          <>
            Not a real figure yet: {ph?.nested ? `${ph.count}${ph.mostly ? ", so most of the answer rests on invented lives" : ""}. ` : ""}{guessed.join(", ")} {guessed.length === 1 ? "has" : "have"} no model, so a placeholder
            stands in. Give {guessed.length === 1 ? "it a model" : "each a model"}, or mark {guessed.length === 1 ? "it" : "them"} not needed in the phases.
          </>
        ) : null}
        {ph ? " " : null}{how}
      </ResultSummary>
      <MissionCurve result={result} unit={unit} name={name || "Mission"} />
      {rows.length > 1 && (
        <div className="rbd-mission-chart">
          <Plot
            data={traces}
            layout={{
              height: chartH,
              showlegend: false,
              margin: { l: 8, r: 16, t: 8, b: 40 },
              xaxis: { title: { text: "Missions that fail in the phase" }, tickformat: ".2~%", rangemode: "tozero" },
              yaxis: { autorange: "reversed", automargin: true, linecolor: REFERENCE },
            }}
            download={`${name || "Mission"} — failures by phase`}
          />
        </div>
      )}
      <ResultDetails summary="Each phase">
        <ScrollCue className="rbd-avail-imp-scroll">
          <table className="table table-numbers">
            <thead>
              <tr>
                <th>Phase</th>
                <th>Duration{unit ? ` (${unit})` : ""}</th>
                <th>Ends at{unit ? ` (${unit})` : ""}</th>
                <th>Fails in it <ColumnTip about="Fails in it">The chance the mission fails in this phase</ColumnTip></th>
                <th>Reliability at its end <ColumnTip about="Reliability at its end">The chance the mission is still going at the phase's end</ColumnTip></th>
                <th>If reached, fails in it <ColumnTip about="If reached, fails in it">Of the missions that reach this phase, the share that fail in it</ColumnTip></th>
                <th className="lbl">Weakest block <ColumnTip about="Weakest block">The block whose failures end the most missions in this phase, and its share of them</ColumnTip></th>
              </tr>
            </thead>
            <tbody>
              {rows.map((r) => (
                <tr key={r.name}>
                  <td>
                    {r.name}
                    {(r.not_needed?.length || r.standby?.length || r.votes?.length) ? (
                      <span className="rbd-mission-needs text-muted xs">
                        {[
                          r.not_needed?.length ? `without ${r.not_needed.join(", ")}` : null,
                          r.standby?.length ? `${r.standby.join(", ")} on standby` : null,
                          ...(r.votes || []).map((v) => `${v.label} needs ${v.n}`),
                        ].filter(Boolean).join(" · ")}
                      </span>
                    ) : null}
                  </td>
                  <td>
                    {formatNumber(r.duration)}
                    {usageText(r.usage) && <span className="rbd-mission-needs text-muted xs">{usageText(r.usage)}</span>}
                    {(r.demands || []).length > 0 && (
                      <span className="rbd-mission-needs text-muted xs">{r.demands.map((d) => `${d.label} called on ${d.n}×`).join(" · ")}</span>
                    )}
                  </td>
                  <td>{formatNumber(r.end)}</td>
                  <td>{formatNumber(r.failure_probability)}</td>
                  <td>{pct(r.reliability_at_end)}</td>
                  <td>{r.conditional_failure == null ? "—" : formatNumber(r.conditional_failure)}</td>
                  <td className="lbl">
                    {r.weakest ? <>{r.weakest.label} ({formatPercent(r.weakest.share, { sig: 2 })} of the phase&apos;s failures)</> : "—"}
                    {driversText(r) ? <span className="rbd-mission-needs text-muted xs">also {driversText(r)}</span> : null}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </ScrollCue>
        <p className="text-muted">
          A block that fails in one phase stays failed in the later ones, so the mission's reliability isn't the
          product of the phases'. {(result.notes || []).join(" ")}
        </p>
      </ResultDetails>
      {(result.renewals || []).length > 0 && (
        <div className="rbd-mission-renewals">
          <h4>If renewed before the mission</h4>
          <p className="text-muted">{result.renewals_note}</p>
          <ScrollCue>
            <table className="table table-numbers">
              <thead><tr><th>Part renewed</th><th>Mission completes</th><th>Change</th></tr></thead>
              <tbody>
                {result.renewals.map((x) => (
                  <tr key={x.id}>
                    <td>{x.label}{x.was === "failed" ? " (failed now)" : ""}</td>
                    <td>{pct(x.reliability)}</td>
                    <td>{x.reliability - result.reliability >= 0 ? "+" : "−"}{formatDecimals(Math.abs(x.reliability - result.reliability) * 100, { min: 2, max: 2 })} points</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </ScrollCue>
        </div>
      )}
    </div>
  );
}
