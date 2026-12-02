import { useEffect, useMemo, useState } from "react";
import { Link } from "react-router-dom";
import Plot from "./Plot.jsx";
import { getJointUnit, predictJointUnit } from "../api.js";
import { formatCount, formatNumber } from "../format.js";
import { jointParamLabel } from "../paramLabels.js";
import { bandPair, fitLine } from "../plotTheme.js";
import { jointFitSentence, medianText, paramGroups, parseReadings, readingsText, riskBoundNote, sortRiskRows } from "../joint.js";
import { ModelTabs } from "./model/ModelFrame.jsx";
import { PlotCard, ScrollCard, TablePanel } from "./model/ModelLayouts.jsx";
import { RiskTable, SurvivalChart, UnitCharts, UnitSummary, rankColumn } from "./model/RiskTable.jsx";
import SegmentedControl from "./ui/SegmentedControl.jsx";
import { JointEffects } from "./model/Effects.jsx";
import { JointDiagnostics } from "./model/Diagnostics.jsx";
import { modelTabs, resolveTab } from "../modelFrame.js";
import { explorerPath } from "../assetTree.js";
import { LEVEL_TEXT, ciPct, levelPct } from "../levels.js";
import { unitInText } from "./unitText.js";
import Panel from "./Panel.jsx";
import "./CalcRail.css";
import Callout from "./ui/Callout.jsx";
import Field from "./ui/Field.jsx";
import { TextArea, TextInput } from "./ui/Controls.jsx";

// A fitted condition and life model in the model frame's five tabs:
//   Risk now     the running units' risk (highest first) and the chosen unit
//                in words; under them its updating prediction (its survival
//                from now and its reading's path). The table and the charts
//                are the shared ones (model/RiskTable.jsx). Always shown: where
//                positions on the asset tree use the model (`onPositions`), a
//                line adds a link to the Explorer's class fleet as well
//   Calculator   enter a unit (age, covariates, readings so far) and predict;
//                before that, a new unit's survival with typical covariates
//   Effects      what changes the risk: the hazard ratios, charted and in words
//   Diagnostics  the fit's checks: whether it settled, the units' readings
//                against the fitted path, the fit statistics and notes
//   Data         the counts and every parameter
// A shared page (no ``modelId``) shows the saved results; anything that asks
// the model again says to sign in.

const n3 = (v) => formatNumber(v);
// A covariate's name as a field label, in sentence case ("load" → "Load"); a name with capitals
// of its own ("pH", "RPM") stays as it is.
const fieldLabel = (c) => (c && c === c.toLowerCase() ? c.charAt(0).toUpperCase() + c.slice(1) : c);
const FAINT = "rgba(20, 23, 28, 0.18)";
const SIGN_IN = "Sign in to change this: a unit's prediction needs your own copy of the model.";

function Params({ params, level = "90%", unit = "" }) {
  const groups = paramGroups(params);
  return (
    <div className="joint-params">
      <table className="table">
        <thead>
          <tr>
            <th>Parameter</th>
            <th className="num">Estimate</th>
            <th className="num">{level} interval</th>
            <th>What it means</th>
          </tr>
        </thead>
        {groups.map((g) => (
          <tbody key={g.part}>
            <tr className="joint-part"><th colSpan={4}>{g.label}</th></tr>
            {g.rows.map((p) => (
              <tr key={p.name}>
                <td>{jointParamLabel(p, { unit })}</td>
                <td className="num">{n3(p.value)}</td>
                <td className="num">{p.lower == null ? "—" : `${n3(p.lower)} to ${n3(p.upper)}`}</td>
                <td className="joint-meaning">{p.meaning}</td>
              </tr>
            ))}
          </tbody>
        ))}
      </table>
    </div>
  );
}

export function PathChart({ results, name, fill = false }) {
  const path = results.path || {};
  const unit = results.unit || "";
  const marker = results.marker || "reading";
  const traces = [];
  (path.sample || []).forEach((s, i) => {
    traces.push({
      type: "scatter", mode: "lines+markers", x: s.ages, y: s.values,
      line: { color: FAINT, width: 1 }, marker: { color: FAINT, size: 4 },
      name: "Units' readings", legendgroup: "units", showlegend: i === 0, hovertext: s.id, hoverinfo: "text+x+y",
    });
  });
  if (path.x) {
    traces.push(...bandPair(path.x, path.lower, path.upper, { name: `${levelPct(results.confidence ?? 0.95)} of units' paths` }));
    traces.push(fitLine({ x: path.x, y: path.mean, name: "Mean path" }));
  }
  const layout = {
    height: 360,
    xaxis: { title: { text: `Age since new${unit ? ` (${unitInText(unit)})` : ""}` } },
    yaxis: { title: { text: `${marker}${results.marker_unit ? ` (${results.marker_unit})` : ""}` } },
    showlegend: true,
  };
  return <Plot fill={fill} data={traces} layout={layout} download={`${name || "Model"} — reading path`} />;
}

// Risk now: the table and the chosen unit in words across the top, its two
// charts under them over the whole width.
function RiskNow({ modelId, results, name, unitId, onUnitId, onEnter }) {
  const [view, setView] = useState(null);
  const [error, setError] = useState(null);
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    if (!unitId || !modelId) return undefined;
    let live = true;
    setBusy(true); setError(null);
    getJointUnit(modelId, unitId)
      .then((v) => live && setView(v))
      .catch((e) => live && setError(e.message))
      .finally(() => live && setBusy(false));
    return () => { live = false; };
  }, [modelId, unitId]);
  const shown = view && view.unit_id === unitId ? view : null;
  // The horizon the table ranks by: the one that tells the units apart best (rankColumn), or the
  // one chosen. The words above the table name it.
  const labels = results.horizons?.labels || [];
  const [picked, setPicked] = useState(null);
  const col = picked != null && picked < labels.length ? picked : rankColumn(results.risk, labels);
  return (
    <div className={"detail-panel mf-joint-risk" + (shown ? "" : " mf-joint-risk-table")}>
      <div className="mf-joint-risk-top">
        <ScrollCard title="Running units' risk"
                    sub={`highest chance of failing in the next ${labels[col] || "stretch"} first; ties, shortest median life left first`}>
          {labels.length > 1 && (
            <SegmentedControl size="sm" label="Rank by the chance of failing in the next" showLabel value={String(col)}
                              onChange={(v) => setPicked(Number(v))}
                              options={labels.map((l, i) => ({ value: String(i), label: l }))} />
          )}
          <RiskTable rows={results.risk} labels={labels} unit={results.unit || ""} sortCol={col}
                     selected={unitId} onPick={onUnitId} live={!!modelId} />
        </ScrollCard>
        <section className="mf-joint-risk-words" id="joint-unit-view" aria-label="A unit's updating prediction">
          {shown && <UnitSummary view={shown} results={results} />}
          <p className="text-muted">
            Each unit's chance of failing over the next stretch, given its own readings so far. Each new reading
            moves the curve: a unit whose {results.marker || "reading"} climbs faster than the fleet's carries more risk.
            {" "}“&gt; 99.9%” means very likely, not certain.
          </p>
          {riskBoundNote(results.risk) && <p className="text-muted">{riskBoundNote(results.risk)}</p>}
          {!modelId && <p className="text-muted">{SIGN_IN}</p>}
          {error && <Callout tone="danger">{error}</Callout>}
          {busy && !shown && <p className="text-muted">Working…</p>}
          {!unitId && modelId && <p className="text-muted">Choose a unit in the table to see its prediction.</p>}
          {shown && shown.markers?.length > 0 && (
            <p className="text-muted">To try newer readings for this unit, enter it in the Calculator:{" "}
              <button type="button" className="link" onClick={() => onEnter(shown)}>copy its readings</button>.
            </p>
          )}
        </section>
      </div>
      {shown && <UnitCharts view={shown} results={results} name={name} />}
    </div>
  );
}

// The Calculator: enter a unit and predict. Until then, a new unit's
// survival with typical covariates.
function JointCalculator({ modelId, results, name, entered, setEntered }) {
  const [view, setView] = useState(null);
  const [error, setError] = useState(null);
  const [busy, setBusy] = useState(false);
  const covNames = results.covariates || [];
  const unit = results.unit || "";
  const onPredict = async () => {
    const parsed = parseReadings(entered.readings);
    if (parsed.error) { setError(parsed.error); return; }
    setBusy(true); setError(null);
    try {
      const cov = Object.fromEntries(covNames.map((c) => [c, Number(entered.covariates[c])]));
      setView(await predictJointUnit(modelId, {
        age: entered.age === "" ? null : Number(entered.age), markers: parsed.readings, covariates: cov,
      }));
    } catch (e) { setError(e.message); setView(null); }
    finally { setBusy(false); }
  };
  const life = results.survival_new?.remaining_life?.life?.[1];
  return (
    <div className="mf-joint-calc">
      <Panel mode="inline" compact className="calc-rail-panel mf-joint-calc-form" title="Enter a unit">
        <div className="joint-enter calc-eval-body">
          <Field size="compact" label={`Age now${unit ? ` (${unitInText(unit)}, since new)` : " (since new)"}`}>
            <TextInput type="number" inputMode="decimal" min="0" step="any" value={entered.age}
                       onChange={(e) => setEntered({ ...entered, age: e.target.value })} />
          </Field>
          {covNames.map((c) => (
            <Field size="compact" key={c} label={fieldLabel(c)}>
              <TextInput type="number" inputMode="decimal" step="any" value={entered.covariates[c] ?? ""}
                         onChange={(e) => setEntered({ ...entered, covariates: { ...entered.covariates, [c]: e.target.value } })} />
            </Field>
          ))}
          <Field size="compact" className="joint-readings" label="Readings so far: age and value, one per line">
            <TextArea rows={5} value={entered.readings} placeholder={"0 2.1\n20 2.6\n40 3.0"}
                      onChange={(e) => setEntered({ ...entered, readings: e.target.value })} />
          </Field>
          <div>
            <button type="button" onClick={onPredict} disabled={busy || !modelId}
                    title={modelId ? undefined : SIGN_IN}>{busy ? "Working…" : "Predict"}</button>
          </div>
          {!modelId && <p className="text-muted m-0">{SIGN_IN}</p>}
          {error && <Callout tone="danger">{error}</Callout>}
        </div>
      </Panel>
      <div className="mf-joint-calc-out mf-unit">
        {view ? (
          <>
            <UnitSummary view={view} results={results} />
            <UnitCharts view={view} results={results} name={name} />
          </>
        ) : (
          <>
            <p className="joint-unit-sum">
              A new unit with typical covariates{life != null ? <>: half fail by <b>{medianText({ median_remaining: life, median_reached: true }, unit)}</b></> : ""}.
              {" "}Enter a unit's age and readings to see its own.
            </p>
            <p className="text-muted m-0">The shaded band is a {LEVEL_TEXT} two-sided range; a life bound is {LEVEL_TEXT} one-sided.</p>
            <PlotCard title="A new unit's survival">
              <SurvivalChart fill curve={results.survival_new} unit={unit} name={name} title="new unit survival"
                             alpha={1 - (results.confidence ?? 0.9)} />
            </PlotCard>
          </>
        )}
      </div>
    </div>
  );
}

function JointData({ results }) {
  const r = results;
  const rows = [
    ["Units", r.n_items], ["Failed", r.n_events], ["Still running", r.n_running], ["Readings", r.n_readings],
  ];
  return (
    <TablePanel
      className="mf-l5-wide"
      main={
        <ScrollCard title="Every parameter" sub={`with ${ciPct(r)} intervals`}>
          <Params params={r.params} level={ciPct(r)} unit={r.unit || ""} />
          <p className="text-muted sm mf-pad">Times and rates in {r.unit ? r.unit.toLowerCase() : "the model's time unit"}.</p>
        </ScrollCard>
      }
      side={
        <>
          <Panel mode="inline" compact className="mf-flex-none" title="What it was fitted to"
                 facts={[
                   ...rows.filter(([, v]) => v != null).map(([k, v]) => ({ key: k, label: k, value: formatCount(v) })),
                   { key: "reading", label: "Reading", value: `${r.marker ?? ""}${r.marker_unit ? ` (${r.marker_unit})` : ""}` },
                 ]} />
          <Panel mode="inline" compact className="mf-flex-none" title="How it was fitted"
                 facts={[
                   { key: "link", label: "What the risk follows", value: r.link_label || "Level" },
                   r.exposure_above != null && {
                     key: "exposure", label: "Exposure counted above",
                     value: `${formatNumber(r.exposure_above)}${r.marker_unit ? ` ${r.marker_unit}` : ""}`,
                   },
                 ]}>
            <p className="text-muted sm mf-pad">{jointFitSentence(r)}</p>
            {r.exposure_text && <p className="text-muted sm mf-pad">{r.exposure_text}</p>}
            {(r.covariates || []).length > 0 && (
              <p className="text-muted sm mf-pad">Covariates: {r.covariates.join(", ")}.</p>
            )}
          </Panel>
        </>
      }
    />
  );
}

// `onPositions` (the model's own page, where positions on the asset tree use the
// model): a line above the tabs links to the Explorer, where those positions are
// scored too. Risk now for the model's own running units stays either way.
export default function JointResultView({ results, modelId, name, tab: wanted = undefined, onTab = null, onPositions = false }) {
  const r = results || {};
  const tabs = modelTabs({ ...r, kind: "joint" });
  const [own, setOwn] = useState(() => resolveTab(tabs, wanted));
  const tab = resolveTab(tabs, wanted !== undefined && onTab ? wanted : own);
  const setTab = (id) => { setOwn(id); onTab?.(id); };
  const [unitId, setUnitId] = useState(() => sortRiskRows((r.risk || []).filter((x) => x.risk), rankColumn(r.risk, r.horizons?.labels))[0]?.id || "");
  const covNames = useMemo(() => r.covariates || [], [r.covariates]);
  const [entered, setEntered] = useState(() => ({
    age: "", readings: "", covariates: Object.fromEntries(covNames.map((c) => [c, String(r.typical_covariates?.[c] ?? "")])),
  }));

  let body = null;
  if (tab === "risk") {
    body = (
      <RiskNow modelId={modelId} results={r} name={name} unitId={unitId} onUnitId={setUnitId}
               onEnter={(view) => {
                 setEntered({ age: String(view.age), readings: readingsText(view.markers),
                   covariates: Object.fromEntries(covNames.map((c) => [c, String(view.covariates?.[c] ?? "")])) });
                 setTab("calc");
               }} />
    );
  } else if (tab === "calc") {
    body = <JointCalculator modelId={modelId} results={r} name={name} entered={entered} setEntered={setEntered} />;
  } else if (tab === "effects") {
    body = <JointEffects results={r} name={name} />;
  } else if (tab === "diag") {
    body = <JointDiagnostics results={r} name={name} PathChart={PathChart} />;
  } else if (tab === "data") {
    body = <JointData results={r} />;
  }
  return (
    <ModelTabs
      tabs={tabs}
      value={tab}
      onChange={setTab}
      before={(!r.fit_ok || onPositions) && (
        <>
          {onPositions && (
            <p className="text-muted mf-before joint-risk-moved">
              Positions on your asset tree use this model too: see their risk in
              the <Link to={explorerPath("classes")}>Explorer, arranged by Classes</Link>.
            </p>
          )}
          {!r.fit_ok && (
            <p className="joint-warn mf-before" role="note">
              The fit didn't reach a verified maximum: treat these numbers with care (Diagnostics says more).
            </p>
          )}
        </>
      )}
    >
      {body}
    </ModelTabs>
  );
}
