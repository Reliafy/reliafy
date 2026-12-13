// A competing-risks fit (#177): life data by failure mode, in the model
// frame's tabs (components/model/). Failure modes (the incidence chart and
// each mode's share), Effects (with covariates: the regression by mode),
// Calculator (the stored curves read at a time, or the time to a chance),
// Diagnostics (how much data stands behind each curve, Gray's test, the
// regression's fit) and Data (the counts, the incidence table, every
// coefficient and how it was fitted).
import { useState } from "react";
import { Link } from "react-router-dom";
import CompetingRisksPlot, { causeColor } from "./CompetingRisksPlot.jsx";
import Plot from "./Plot.jsx";
import Select from "./Select.jsx";
import SegmentedControl from "./ui/SegmentedControl.jsx";
import { ModelTabs } from "./model/ModelFrame.jsx";
import { CheckCard, ChecksGrid, PlotCard, PlotPanel, ScrollCard, TablePanel } from "./model/ModelLayouts.jsx";
import { ForestChart } from "./model/Effects.jsx";
import Panel from "./Panel.jsx";
import { boundText } from "./panel.js";
import { unitInText } from "./unitText.js";
import { formatNumber } from "../format.js";
import { DATA_INK, referenceShape } from "../plotTheme.js";
import { modelTabs, resolveTab } from "../modelFrame.js";
import {
  ANY_MODE, anyAt, bLives, causesAt, effectsByMode, incidenceCsv, incidenceRows, leadSentence, modeSupport, pct,
  timeToChance, widestBand,
} from "../competingRisks.js";
import { ciPct, levelPct } from "../levels.js";
import { csvFileName } from "../csv.js";
import "./NonParametric.css";
import "./CompetingRisks.css";
import Callout, { InlineError } from "./ui/Callout.jsx";
import Field from "./ui/Field.jsx";
import QuantityInput from "./ui/QuantityInput.jsx";
import Swatch from "./ui/Swatch.jsx";

import Card from "./ui/Card.jsx";
const cap = (s) => (s ? s.charAt(0).toUpperCase() + s.slice(1) : s);
const pText = (p) => (p == null ? "—" : p < 0.001 ? "< 0.001" : formatNumber(p, { sig: 2 }));
const band = (lo, hi) => (lo != null && hi != null ? `${pct(lo)}–${pct(hi)}` : "—");
const unitOf = (result) => (result.unit ? unitInText(result.unit) : "");
const at = (v, unit) => `${formatNumber(v)}${unit ? ` ${unit}` : ""}`;

function ModeName({ name, i }) {
  return (
    <Swatch color={causeColor(i)} className="cr-name">{cap(name)}</Swatch>
  );
}

// ---- Failure modes ----------------------------------------------------------

// "B10 2,790 hours (≥ 2,600, 90% one-sided)", or why there is none: the
// time 10% of units have failed from a mode, read off its curve.
function b10Text(life, unit, twoSided = "90%") {
  if (!life) return "";
  if (life.time == null) {
    return life.top != null && life.last != null
      ? `B10 not reached within the data (${pct(life.top)} by ${at(life.last, unit)})` : "B10 not reached within the data";
  }
  const bound = life.lower == null ? ""
    : life.bound === "lower" ? ` (≥ ${formatNumber(life.lower)}, ${levelPct(life.level)} one-sided)`
    : life.upper != null ? ` (${formatNumber(life.lower)}–${formatNumber(life.upper)}, ${twoSided} two-sided)` : "";
  return `B10 ${at(life.time, unit)}${bound}`;
}

// Gray's test as a label for the panel row: the smallest p-value over the modes.
function grayMinP(gray) {
  const ps = (gray.results || []).map((r) => r.p_value).filter((p) => p != null && Number.isFinite(p));
  return ps.length ? `Gray's test, smallest p ${Math.min(...ps) < 0.001 ? "" : "= "}${pText(Math.min(...ps))}` : "Gray's test";
}

// The panel beside the chart: each mode's share of the failures by the
// horizon, its count and the chance of failing from it by then, the data,
// the group comparison (in Diagnostics) and when the highest mode changes.
function ModesAside({ result, onGroups }) {
  const unit = unitOf(result);
  const when = at(result.horizon, unit);
  const causes = result.causes || [];
  const gray = result.gray;
  const running = result.running || 0;
  const lead = leadSentence(result.leads, unit);
  const lives = bLives(result);
  const any = anyAt(result, result.horizon);
  return (
    <>
      <Panel mode="inline" compact className="cr-modes" title="Failure modes"
             sub={<span title="Each mode's chance by then over any mode's: the estimate, allowing for units still running">by {when} · share of failures</span>}
             facts={[
               ...causes.map((k, i) => ({
                 key: `m-${k.name}`, className: "cr-mode-row",
                 label: <>
                   <ModeName name={k.name} i={i} />
                   <span className="cr-mode-sub text-muted xs">
                     {pct(k.at?.cif)} of units{k.at?.lower != null && k.at?.upper != null ? ` (${ciPct(result)} two-sided ${band(k.at.lower, k.at.upper)})` : ""}
                   </span>
                   <span className="cr-mode-sub text-muted xs">
                     {formatNumber(k.failures_by ?? k.failures)} failure{(k.failures_by ?? k.failures) === 1 ? "" : "s"} by then
                     {k.failures_by != null && k.failures_by !== k.failures ? ` (${formatNumber(k.failures)} in all)` : ""}
                   </span>
                   <span className="cr-mode-sub text-muted xs">{b10Text(lives.find((b) => b.mode === k.name), unit, ciPct(result))}</span>
                 </>,
                 value: <><span className="sr-only">Share of failures: </span>{pct(k.share)}</>,
               })),
               causes.length > 1 && any && {
                 key: "any", className: "cr-mode-row",
                 label: <>
                   Any mode
                   <span className="cr-mode-sub text-muted xs">
                     {pct(any.cif)} of units{any.lower != null && any.upper != null ? ` (${ciPct(result)} two-sided ${band(any.lower, any.upper)})` : ""}
                   </span>
                   <span className="cr-mode-sub text-muted xs">{b10Text(lives[0], unit, ciPct(result))}</span>
                 </>,
                 value: <><span className="sr-only">Share of failures: </span>100%</>,
               },
               { key: "data", label: "Data", value: `${formatNumber(result.failed)} failed${running ? `, ${formatNumber(running)} running` : ""}` },
               gray?.available && {
                 key: "groups", label: `By ${gray.group_column}`, onClick: onGroups,
                 value: grayMinP(gray),
                 ariaLabel: `By ${gray.group_column}: ${grayMinP(gray)}. Open Diagnostics`,
               },
             ]}>
        {gray && !gray.available && <p className="text-muted xs cr-note mf-pad">{gray.reason}</p>}
      </Panel>
      {lead && (
        <div className="life-reading">
          <div className="life-reading-title">Highest chance by mode</div>
          <div>{lead}</div>
        </div>
      )}
      <EliminatedCard result={result} />
    </>
  );
}

// Life if one mode were eliminated (training out installation errors, say):
// a Weibull fitted to the other modes' failures, with that mode's failures
// counted as still running. B10 with its 90% one-sided lower bound.
function EliminatedCard({ result }) {
  const rows = result.eliminated || [];
  if (!rows.length) return null;
  const unit = unitOf(result);
  const level = levelPct(rows.find((r) => r.confidence)?.confidence ?? 0.9);
  // As now on the same basis as each "No …" row: a Weibull fitted to every mode's failures. The
  // gains are read against it, never against the curves' B10 (two methods' difference isn't a gain).
  const now = result.eliminated_now;
  const curve = timeToChance(result, ANY_MODE, 0.1);
  return (
    <Panel mode="inline" compact className="cr-eliminated cr-modes" title="If a mode were eliminated"
           sub={`B10, with its ${level} one-sided lower bound`}
           facts={[
             now && {
               key: "now",
               label: <>
                 As now, every mode
                 <span className="cr-mode-sub text-muted xs">
                   Weibull fitted to every mode&apos;s failures{now.beta != null ? ` · shape ${formatNumber(now.beta, { sig: 3 })}` : ""}
                 </span>
                 {curve?.time != null && (
                   <span className="cr-mode-sub text-muted xs">From the curves: {at(curve.time, unit)}</span>
                 )}
                 {now.reason && <span className="cr-mode-sub text-muted xs">{now.reason}</span>}
               </>,
               value: now.b_life != null ? at(now.b_life, unit) : "—",
               bound: now.lower != null ? boundText({ lo: at(now.lower, unit), level: now.confidence ?? 0.9, side: "lower" }) : null,
             },
             ...rows.map((r) => ({
               key: `no-${r.cause}`,
               label: <>
                 No {r.cause.toLowerCase()}
                 <span className="cr-mode-sub text-muted xs">
                   {r.remaining.length === 1 ? `${cap(r.remaining[0])} alone` : `${r.remaining.map(cap).join(", ")} left`}
                   {r.beta != null ? ` · Weibull shape ${formatNumber(r.beta, { sig: 3 })}` : ""}
                 </span>
                 {r.gain != null && (
                   <span className="cr-mode-sub text-muted xs">{r.gain >= 0 ? "+" : "−"}{at(Math.abs(r.gain), unit)} on now</span>
                 )}
                 {r.gain_reason && <span className="cr-mode-sub text-muted xs">{r.gain_reason}</span>}
                 {r.reason && <span className="cr-mode-sub text-muted xs">{r.reason}</span>}
               </>,
               value: r.b_life != null ? at(r.b_life, unit) : "—",
               bound: r.lower != null ? boundText({ lo: at(r.lower, unit), level: r.confidence ?? 0.9, side: "lower" }) : null,
             })),
           ]}>
      <p className="text-muted sm mf-pad">
        Every row is a Weibull: &ldquo;As now&rdquo; fitted to every mode&apos;s failures, each &ldquo;No …&rdquo; to the
        other modes&apos; failures with the eliminated mode&apos;s failures counted as still running at the time they
        failed, so the differences compare like with like. They assume the modes act independently: fixing one
        doesn&apos;t change how the others wear.
      </p>
    </Panel>
  );
}

function ModesTab({ result, name, onGroups }) {
  const [stacked, setStacked] = useState(true);
  return (
    <PlotPanel
      plot={(
        <PlotCard
          controls={(
            <div className="plot-option-row">
            <SegmentedControl
              size="sm"
              label="Show"
              showLabel
              options={[
                { value: true, label: "Stacked", title: "The modes stacked: the top is the chance of failing from any mode" },
                { value: false, label: "Each mode",
                  title: result.mode_bounds === false ? "Each mode on its own" : `Each mode on its own, with its ${ciPct(result)} band` },
              ]}
              value={stacked}
              onChange={setStacked}
            />
            </div>
          )}
        >
          <CompetingRisksPlot fill result={result} unit={result.unit} stacked={stacked}
                              download={`${name || "Failure modes"} — chance of failing by mode`}
                              csv={{ rows: () => incidenceCsv(result), filename: csvFileName(name || "Failure modes", "chance of failing by mode") }} />
        </PlotCard>
      )}
      side={<ModesAside result={result} onGroups={onGroups} />}
      sideClassName="cr-side"
    />
  );
}

// ---- Effects ----------------------------------------------------------------

function EffectsTab({ result, name }) {
  const reg = result.regression;
  const label = reg.ratio_label === "hazard ratio" ? "hazard ratio" : "subdistribution hazard ratio";
  const rows = reg.coefficients.map((c) => ({
    name: reg.covariates.length > 1 ? `${cap(c.cause)}: ${c.covariate}` : cap(c.cause),
    ratio: c.ratio, lo: c.ratio_ci?.[0] ?? null, hi: c.ratio_ci?.[1] ?? null, p: c.p_value, level: ciPct(result),
  }));
  const words = effectsByMode(reg, ciPct(result));
  const failed = reg.maximum && reg.maximum !== "verified";
  return (
    <PlotPanel
      plot={(
        <PlotCard title={reg.covariates.length > 1 ? "Each covariate's effect on each mode"
          : `The effect of ${reg.covariates[0]} on each mode`}>
          <ForestChart rows={rows} ratioLabel={label} name={name} download={`${name || "Failure modes"} — effects by mode`} />
        </PlotCard>
      )}
      side={(
        <>
          <ScrollCard title="Each effect" sub={reg.model === "Cox" ? "cause-specific Cox" : "Fine-Gray"}>
            <ul className="mf-effects-words">
              {words.flatMap((m) => m.lines.map((l) => (
                <li key={`${m.mode}|${l.covariate}`}>
                  {l.text}
                  {l.p != null && <span className="text-muted sm"> · p {l.p < 0.001 ? "" : "= "}{pText(l.p)}</span>}
                </li>
              )))}
            </ul>
          </ScrollCard>
          <Panel mode="inline" compact className="mf-flex-none" title="The ratios">
            <p className="text-muted sm mf-pad">
              {reg.model === "Cox"
                ? "Cause-specific hazard ratios: on the failure rate from that mode, among units still running."
                : "Subdistribution hazard ratios: on the chance of failing from that mode, with the other modes acting."}
            </p>
            {failed && <InlineError role={null} className="mf-pad">The fit has no finite maximum: these ratios aren&apos;t estimates.</InlineError>}
          </Panel>
        </>
      )}
      sideClassName="cr-side cr-side-wide"
    />
  );
}

// ---- Calculator -------------------------------------------------------------

export const initCrCalc = (result) => ({
  mode: "value",
  t: String(result?.horizon ?? ""),
  p: "10",
  which: ANY_MODE,
});

function CrCalculator({ result, name, state, setState }) {
  const unit = unitOf(result);
  const set = (patch) => setState((s) => ({ ...s, ...patch }));
  const last = result.curves?.x?.length ? result.curves.x[result.curves.x.length - 1] : null;
  const tNum = Number(state.t);
  const tOk = state.t !== "" && Number.isFinite(tNum) && tNum >= 0;
  const pNum = Number(state.p);
  const pOk = state.p !== "" && Number.isFinite(pNum) && pNum > 0 && pNum < 100;
  const timeMode = state.mode === "time";
  const causes = result.causes || [];
  const whichLabel = state.which === ANY_MODE ? "any mode" : state.which;

  let answer;
  let shapes = [];
  let table = null;
  if (!timeMode) {
    const rows = tOk ? causesAt(result, tNum) : [];
    const any = tOk ? anyAt(result, tNum) : null;
    shapes = tOk ? [referenceShape({ x: tNum, line: { dash: "dot" } })] : [];
    const top = rows.reduce((a, b) => ((b.cif || 0) > (a?.cif || 0) ? b : a), null);
    answer = (
      <Card size="inner" pad="sm" className="calc-answer">
        <span>
          Chance of failing by <b>{tOk ? at(tNum, unit) : "—"}</b>
          {top?.cif ? <>: <b>{top.name}</b> leads with <b>{pct(top.cif)}</b> of units</> : null}
          {causes.length > 1 && any?.cif != null ? <>; any mode <b>{pct(any.cif)}</b></> : null}
        </span>
      </Card>
    );
    table = tOk && (
      <div className="cr-calc-scroll">
        <table className="table table-numbers">
          <thead>
            <tr><th>Failure mode</th><th>Chance by then</th><th>{ciPct(result)} band (two-sided)</th><th>Share of failures</th></tr>
          </thead>
          <tbody>
            {rows.map((r, i) => (
              <tr key={r.name}>
                <td className="cr-left"><ModeName name={r.name} i={i} /></td>
                <td><b>{pct(r.cif)}</b></td>
                <td>{band(r.lower, r.upper)}</td>
                <td>{pct(r.share)}</td>
              </tr>
            ))}
            {causes.length > 1 && (
              <tr className="cr-any-row">
                <td className="cr-left">Any mode</td>
                <td><b>{pct(any?.cif)}</b></td>
                <td>{band(any?.lower, any?.upper)}</td>
                <td>100%</td>
              </tr>
            )}
          </tbody>
        </table>
      </div>
    );
  } else {
    const r = pOk ? timeToChance(result, state.which, pNum / 100) : null;
    if (r?.time != null) {
      shapes = [referenceShape({ y: pNum / 100, line: { dash: "dot" } }), referenceShape({ x: r.time, line: { dash: "dot" } })];
    } else if (pOk) {
      shapes = [referenceShape({ y: pNum / 100, line: { dash: "dot" } })];
    }
    let range = null;
    if (r?.time != null) {
      if (r.bound === "lower") {
        // A life: 90% one-sided lower bound (the B-life rule).
        range = r.lower != null ? `at least ${at(r.lower, unit)} (${levelPct(r.level)} one-sided)` : null;
      } else if (r.lower != null && r.upper != null) range = `${at(r.lower, unit)} to ${at(r.upper, unit)} (${ciPct(result)} two-sided)`;
      else if (r.lower != null) range = `at least ${at(r.lower, unit)} (${ciPct(result)}; no upper bound from these data)`;
    }
    answer = (
      <Card size="inner" pad="sm" className="calc-answer">
        <span>
          Time until <b>{pOk ? `${formatNumber(pNum)}%` : "—"}</b> of units have failed from <b>{whichLabel}</b>:
        </span>
        <span className="calc-answer-value">
          {r?.time != null ? <b>{at(r.time, unit)}</b> : <b>—</b>}
          {range && <span className="calc-answer-ci text-muted"> — {range}</span>}
        </span>
      </Card>
    );
    if (pOk && r?.time == null) {
      table = (
        <Callout tone="warning">
          Not reached within the data: {whichLabel} reaches only {pct(r?.top ?? 0)} by{" "}
          {at(r?.last, unit)}, the last time in the data.
        </Callout>
      );
    }
  }
  const beyond = !timeMode && tOk && last != null && tNum > last;

  return (
    <div className="calc cr-calc">
      <div className="calc-body">
        <div className="calc-main">
          {answer}
          {beyond && (
            <Callout tone="warning">
              {at(tNum, unit)} is past the last time in the data ({at(last, unit)}): the curves stop there, so
              these are the values at {at(last, unit)}.
            </Callout>
          )}
          {table}
          <CompetingRisksPlot
            fill
            result={result}
            unit={result.unit}
            stacked={false}
            showAll={!timeMode || state.which === ANY_MODE}
            only={timeMode ? (state.which === ANY_MODE ? [] : [state.which]) : null}
            shapes={shapes}
            download={`${name || "Failure modes"} — calculator`}
          />
        </div>
        <div className="calc-side-rail">
          <Panel mode="inline" compact className="calc-rail-panel" title="Inputs">
            <div className="calc-eval-body">
              <SegmentedControl
                label="What to calculate"
                size="sm"
                className="calc-mode"
                value={state.mode}
                onChange={(v) => set({ mode: v })}
                options={[
                  { value: "value", label: "Chance by a time" },
                  { value: "time", label: "Time to a chance",
                    title: "The time by which a share of units have failed from a mode, or from any mode" },
                ]}
              />
              {timeMode ? (
                <>
                  <Field size="compact" label="Failed from">
                    <Select
                      value={state.which}
                      onChange={(v) => set({ which: v })}
                      ariaLabel="Failed from"
                      options={[
                        { value: ANY_MODE, label: "Any mode" },
                        ...causes.map((k) => ({ value: k.name, label: cap(k.name) })),
                      ]}
                    />
                  </Field>
                  <Field size="compact" label="Share of units failed">
                    <QuantityInput min={0.01} max={99.99} unit="%" chars={5}
                                   value={state.p} onChange={(v) => set({ p: v })} />
                  </Field>
                  {!pOk && state.p !== "" && <InlineError>Give a share between 0 and 100%.</InlineError>}
                </>
              ) : (
                <Field size="compact" label="By">
                  <QuantityInput min={0} suffix={unit || null} chars={8}
                                 value={state.t} onChange={(v) => set({ t: v })} />
                </Field>
              )}
              <p className="calc-note text-muted xs">
                Read off the curves on the Failure modes tab
                {result.mode_bounds === false ? ", whose modes have no band of their own" : `, with their ${ciPct(result)} bands`}.
                {last != null && ` The data ends at ${at(last, unit)}.`}
              </p>
            </div>
          </Panel>
        </div>
      </div>
    </div>
  );
}

// ---- Diagnostics ------------------------------------------------------------

// Each mode's chance by the horizon with its band (90%), as a dot and a bar.
function BandsChart({ result, name }) {
  const unit = unitOf(result);
  const rows = (result.causes || []).map((k) => ({ name: cap(k.name), ...k.at }));
  const any = anyAt(result, result.horizon);
  if ((result.causes || []).length > 1) rows.push({ name: "Any mode", ...any });
  const has = (r) => r.lower != null && r.upper != null;
  const trace = {
    type: "scatter", mode: "markers",
    x: rows.map((r) => r.cif), y: rows.map((r) => r.name),
    marker: { color: rows.map((r, i) => (r.name === "Any mode" ? DATA_INK : causeColor(i))), size: 10, symbol: "square" },
    error_x: {
      type: "data", symmetric: false, color: DATA_INK, thickness: 1.5, width: 6,
      array: rows.map((r) => (has(r) ? r.upper - r.cif : 0)),
      arrayminus: rows.map((r) => (has(r) ? r.cif - r.lower : 0)),
    },
    customdata: rows.map((r) => (has(r) ? `${pct(r.lower)} to ${pct(r.upper)}` : "no band")),
    hovertemplate: `%{y}: %{x:.1%} (${ciPct(result)} %{customdata})<extra></extra>`,
  };
  return (
    <Plot fill data={[trace]} download={`${name || "Failure modes"} — bands`}
          layout={{
            showlegend: false, margin: { t: 8, r: 16, b: 46, l: 12 },
            xaxis: { title: { text: `Chance of failing by ${at(result.horizon, unit)}` }, tickformat: ".0%",
                     range: [0, Math.min(1, Math.max(0.05, ...rows.map((r) => r.upper ?? r.cif ?? 0)) * 1.1)], nticks: 6 },
            yaxis: { type: "category", autorange: "reversed", automargin: true, showgrid: false, ticks: "" },
          }} />
  );
}

function GrayCheck({ gray, unit }) {
  if (!gray.available) {
    return <CheckCard question={`Do the modes differ by ${gray.group_column}?`} term="Gray's test" finding={gray.reason} />;
  }
  return (
    <CheckCard question={`Do the modes differ by ${gray.group_column}?`} term="Gray's test"
               footer={`The share of each group's units failing from each mode by ${at(gray.horizon, unit)}; `
                 + "p-values under 0.05 are marked."}>
      <table className="table table-compact table-numbers">
        <thead>
          <tr>
            <th>Failure mode</th>
            {gray.groups.map((g) => <th key={g}>{gray.group_column} {g}</th>)}
            <th>p-value</th>
          </tr>
        </thead>
        <tbody>
          {gray.results.map((r) => (
            <tr key={r.cause} className={r.significant ? "cr-sig" : undefined}>
              <td>{cap(r.cause)}{r.significant && <span className="sr-only"> (p under 0.05)</span>}</td>
              {r.by_group.map((b) => <td key={b.group}>{pct(b.cif)}</td>)}
              <td title={r.error || undefined}>{r.error ? "—" : pText(r.p_value)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </CheckCard>
  );
}

function RegressionCheck({ reg }) {
  const ok = !reg.maximum || reg.maximum === "verified";
  const notes = reg.warnings || [];
  return (
    <CheckCard question="Did the regression fit?" term={reg.model === "Cox" ? "cause-specific Cox" : "Fine-Gray"}
               finding={ok
                 ? `The fit found its maximum${notes.length ? ", with a note from the fit" : ""}.`
                 : "The fit has no finite maximum: the ratios on Effects aren't estimates."}>
      {reg.aic != null && <p className="text-muted">AIC {formatNumber(reg.aic, { sig: 5 })}</p>}
      {notes.map((w) => <p className="text-muted" key={w}>{w}</p>)}
    </CheckCard>
  );
}

function CrDiagnostics({ result, name }) {
  const unit = unitOf(result);
  const support = modeSupport(result);
  const total = support.rows.reduce((s, r) => s + (Number(r.failures) || 0), 0);
  const running = result.running || 0;
  const n = result.n || (result.failed || 0) + running;
  return (
    <ChecksGrid
      className="cr-checks"
      side={(
        <>
          <Panel mode="inline" compact className="mf-flex-none" title="The data"
                 facts={[
                   { key: "units", label: "Units", value: formatNumber(n, { sig: 6 }) },
                   { key: "failed", label: "Failed", value: formatNumber(result.failed, { sig: 6 }) },
                   { key: "running", label: "Still running", value: `${formatNumber(running, { sig: 6 })}${n ? ` (${pct(running / n)})` : ""}` },
                   { key: "modes", label: "Failure modes", value: String(support.rows.length) },
                   result.last_failure != null && { key: "last", label: "Last failure", value: at(result.last_failure, unit) },
                 ]} />
          <Panel mode="inline" compact className="mf-flex-none" title="About these checks">
            <p className="text-muted sm mf-pad">
              No distribution is assumed, so there is no fit to test: each curve is the data&apos;s own. These checks
              say how much data stands behind each curve
              {result.gray ? " and whether the groups differ" : ""}.
            </p>
          </Panel>
        </>
      )}
    >
      <CheckCard question="Is there enough data for each mode?" term="failures per mode"
                 finding={support.words}>
        <table className="table table-compact table-numbers">
          <thead><tr><th>Failure mode</th><th>Failures</th><th>Share of failures by {at(result.horizon, unit)}</th></tr></thead>
          <tbody>
            {support.rows.map((r, i) => (
              <tr key={r.name}>
                <td><ModeName name={r.name} i={i} />{r.few && <span className="cr-few"> · few</span>}</td>
                <td>{formatNumber(r.failures, { sig: 6 })}</td>
                <td>{r.share != null ? pct(r.share) : total ? pct(r.failures / total) : "—"}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </CheckCard>
      <CheckCard chart question="How sure is each mode's chance?" term={result.mode_bounds === false ? "Kaplan-Meier bounds" : `Aalen's ${ciPct(result)} bounds`}
                 finding={result.mode_bounds === false
                   ? "Each mode's curve comes without a band here; only any mode has one."
                   : widestBand(result, unit)}>
        <BandsChart result={result} name={name} />
      </CheckCard>
      {result.gray && <GrayCheck gray={result.gray} unit={unit} />}
      {result.regression && <RegressionCheck reg={result.regression} />}
    </ChecksGrid>
  );
}

// ---- Data -------------------------------------------------------------------

function howNotes(result) {
  const out = [];
  out.push(result.mode_bounds === false
    ? "Non-parametric cumulative incidence (Aalen-Johansen): no distribution is assumed. The chance of failing from "
      + `any mode has Kaplan-Meier ${ciPct(result)} pointwise bounds; each mode's own curve comes without a band.`
    : `Non-parametric cumulative incidence (Aalen-Johansen), with Aalen's ${ciPct(result)} pointwise bounds: no distribution is `
      + "assumed.");
  out.push("A mode's curve is the chance of failing from it by each time while the other modes still act, so the "
    + "curves add up to the chance of failing from any mode.");
  if (result.cause_column) out.push(`Failure modes from “${result.cause_column}”; a blank mode is a unit still running.`);
  if (result.gray) out.push(`Groups from “${result.gray.group_column}”, compared with Gray's test.`);
  const reg = result.regression;
  if (reg) {
    out.push(`${reg.model === "Cox" ? "Cause-specific Cox" : "Fine-Gray"} regression on ${reg.covariates.join(", ")}`
      + (reg.aic != null ? ` (AIC ${formatNumber(reg.aic, { sig: 5 })}).` : "."));
  }
  return out;
}

function CrDataTab({ result, datasetId }) {
  const unit = unitOf(result);
  const names = (result.causes || []).map((k) => k.name);
  const rows = incidenceRows(result);
  const reg = result.regression;
  const running = result.running || 0;
  return (
    <TablePanel
      className="mf-l5-wide"
      main={(
        <>
          <Panel mode="inline" compact className="mf-flex-none" title="What it was fitted to"
                 aside={datasetId && <Link className="link" to={`/data/${datasetId}`}>Open the dataset ›</Link>}
                 facts={[
                   result.n != null && { key: "units", label: "Units", value: formatNumber(result.n, { sig: 6 }) },
                   { key: "failed", label: "Failed", value: formatNumber(result.failed, { sig: 6 }) },
                   running > 0 && { key: "running", label: "Still running", value: formatNumber(running, { sig: 6 }) },
                   { key: "modes", label: "Failure modes", value: String(names.length) },
                   result.unit && { key: "unit", label: "Time unit", value: unit },
                 ]} />
          <ScrollCard title="Chance of failing by each time" sub="at each failure time, from the data">
            <table className="table table-compact">
              <thead>
                <tr>
                  <th>Time{unit ? ` (${unit})` : ""}</th>
                  {names.map((n) => <th className="mf-num" key={n}>{cap(n)}</th>)}
                  {names.length > 1 && <th className="mf-num">Any mode</th>}
                </tr>
              </thead>
              <tbody>
                {rows.map((r) => (
                  <tr key={r.x}>
                    <td>{formatNumber(r.x, { sig: 4 })}</td>
                    {r.modes.map((v, i) => <td className="mf-num" key={names[i]}>{pct(v)}</td>)}
                    {names.length > 1 && <td className="mf-num">{pct(r.any)}</td>}
                  </tr>
                ))}
              </tbody>
            </table>
          </ScrollCard>
        </>
      )}
      side={(
        <>
          <Panel mode="inline" compact className="mf-flex-none" title="Failures by mode" sub={`by ${at(result.horizon, unit)}`}>
            <div className="cr-table-wrap">
              <table className="table table-compact table-numbers">
                <thead><tr><th>Mode</th><th>Failures by then</th><th>Share of failures</th><th>Chance</th><th>{ciPct(result)} band (two-sided)</th></tr></thead>
                <tbody>
                  {(result.causes || []).map((k, i) => (
                    <tr key={k.name}>
                      <td><ModeName name={k.name} i={i} /></td>
                      <td>{formatNumber(k.failures_by ?? k.failures, { sig: 6 })}</td>
                      <td>{pct(k.share)}</td>
                      <td>{pct(k.at?.cif)}</td>
                      <td>{band(k.at?.lower, k.at?.upper)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </Panel>
          {reg ? (
            <ScrollCard title="Every coefficient" sub={`per mode, with ${ciPct(result)} intervals`}>
              <table className="table table-compact table-numbers">
                <thead>
                  <tr><th>Mode</th><th className="lbl">Covariate</th><th>β</th>
                    <th>{reg.ratio_label === "hazard ratio" ? "Hazard ratio" : "Subdist. HR"}</th>
                    <th>{ciPct(result)} interval</th><th>p</th></tr>
                </thead>
                <tbody>
                  {reg.coefficients.map((c) => (
                    <tr key={`${c.cause}|${c.covariate}`}>
                      <td>{cap(c.cause)}</td>
                      <td className="lbl">{c.covariate}</td>
                      <td>{formatNumber(c.coef, { sig: 4 })}</td>
                      <td>{formatNumber(c.ratio, { sig: 3 })}</td>
                      <td>{c.ratio_ci?.[0] != null ? `${formatNumber(c.ratio_ci[0])}–${formatNumber(c.ratio_ci[1])}` : "—"}</td>
                      <td>{pText(c.p_value)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </ScrollCard>
          ) : (
            <Panel mode="inline" compact className="mf-flex-none" title="Parameters">
              <p className="text-muted sm mf-pad">None: the curves assume no distribution, so there are no fitted parameters.</p>
            </Panel>
          )}
          <Panel mode="inline" compact className="mf-flex-none" title="How it was fitted">
            {howNotes(result).map((t) => <p className="text-muted sm mf-pad" key={t}>{t}</p>)}
          </Panel>
        </>
      )}
    />
  );
}

// ---- The tabs ---------------------------------------------------------------

// ``tab`` / ``onTab``: the open tab (a page keeps it in its address);
// without them the view keeps its own. ``datasetId``: the data it was
// fitted to, for the Data tab.
export default function CompetingRisksResult({ result, name = null, datasetId = null, tab: wanted = undefined, onTab = null }) {
  const tabs = modelTabs(result) || [];
  const [own, setOwn] = useState(() => resolveTab(tabs, wanted));
  const tab = resolveTab(tabs, wanted !== undefined && onTab ? wanted : own);
  const setTab = (id) => {
    setOwn(id);
    onTab?.(id);
  };
  // The calculator's inputs survive a tab switch; a new result resets them.
  const [calc, setCalc] = useState(() => initCrCalc(result));
  const [prev, setPrev] = useState(result);
  if (result !== prev) {
    setPrev(result);
    setCalc(initCrCalc(result));
    setOwn(resolveTab(modelTabs(result) || [], null));
  }

  let body = null;
  switch (tab) {
    case "modes":
      body = <ModesTab result={result} name={name} onGroups={() => setTab("diag")} />;
      break;
    case "effects":
      body = <EffectsTab result={result} name={name} />;
      break;
    case "calc":
      body = <CrCalculator result={result} name={name} state={calc} setState={setCalc} />;
      break;
    case "diag":
      body = <CrDiagnostics result={result} name={name} />;
      break;
    case "data":
      body = <CrDataTab result={result} datasetId={datasetId} />;
      break;
    default:
  }
  return <ModelTabs tabs={tabs} value={tab} onChange={setTab}>{body}</ModelTabs>;
}
