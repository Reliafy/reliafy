import { useEffect, useState } from "react";
import Plot from "./Plot.jsx";
import { Link } from "react-router-dom";
import { COLORWAY, DANGER, DATA_INK, bandPair, dataPoints, fitLine, optimumMarker, referenceShape, lineDash, seriesSymbol } from "../plotTheme.js";
import { degradationReliability } from "../api.js";
import { unitInText } from "./unitText.js";
import { paramView } from "./LifeSummary.jsx";
import { formatBound, formatCount, formatDecimals, formatNumber, formatPercent, formatRange, formatWithUnit } from "../format.js";
import { ModelTabs } from "./model/ModelFrame.jsx";
import { CheckCard, ChecksGrid, NumbersSheet, PlotCard, PlotPanel, ScrollCard, TablePanel } from "./model/ModelLayouts.jsx";
import ChartPair from "./model/ChartPair.jsx";
import CsvButton from "./CsvButton.jsx";
import { csvFileName } from "../csv.js";
import Panel from "./Panel.jsx";
import Field from "./ui/Field.jsx";
import QuantityInput from "./ui/QuantityInput.jsx";
import { InducedLifeCard, InducedLifeCheck, useInducedLife } from "./DegradationInducedLife.jsx";
import {
  PATH_FORMULAS, POPULATION_METHODS, bLives, pathChosenText, bandLevel, degradationTabs, crossingCsvRows, crossingRows, itemList, leftOutWords, lifeBoundLevel, meanAnswer, notHeading, pathParams, pathRanking,
  reliabilityAt, resolveDegradationTab, scatterCheck, thresholdText, timeAtReliability,
} from "../degradationFrame.js";
import WearProcessView from "./WearProcessView.jsx";
import "./DegradationResultView.css";
import Callout from "./ui/Callout.jsx";

// What a crossing time is (CMA-J01): a point on the item's own fitted line, from every reading of it in the
// dataset. A tracked item's remaining life (Condition monitoring) is a different figure: from the readings
// registered there, starting from the spread of the model's paths, with a range. Said here so the two don't
// read as two answers to one question.
export const CROSSING_BASIS = "Soonest first. The best estimate starts from the spread of all the items' paths and "
  + "moves to the item's own readings, as Condition monitoring does for a tracked item. The own line is where the "
  + "item's fitted line alone reaches the threshold: the life model is fitted to these.";
const NO_RANGE = "Two readings an item leave no scatter to work a range from, so each item has only the point where "
  + "its own line reaches the threshold: the life model is fitted to these.";

// A fitted degradation model in the model frame's five tabs:
//   Paths                  each item's readings and fitted path against the
//                          failure threshold, beside the model in brief
//   Calculator             the population's reliability curve with its band:
//                          the time at a reliability (the design life) and
//                          the reliability at a time
//   Model characteristics  the mean life and the B-lives with their one-sided bounds
//   Diagnostics            do the two routes to a life agree (the induced
//                          life), does the path shape suit the readings
//                          (residuals): one chart at a time where two would
//                          be too thin; which path shape fits best (AICc)
//   Data                   what it was fitted to, the items' crossing times
//                          and every parameter
// ``modelId`` (a saved model the viewer can ask) fetches the band at another
// confidence and the induced life; a shared page shows the saved figures.

// Per-item colours: the theme's series colours while each item can have its own, with a dash and a
// marker of its own and its name in the legend; past that, every item is plain ink (colours are never
// reused) and named on hover.
const fewItems = (n) => n <= COLORWAY.length;
const itemColour = (n) => (i) => (n <= COLORWAY.length ? COLORWAY[i] : DATA_INK);
const SIGN_IN = "Sign in to a copy of this model to change the confidence.";
const SMALL = { margin: { t: 6, r: 10, b: 40, l: 56 } };

const pct = (v) => formatNumber(v, { sig: 3 });
const pctOf = (v) => formatPercent(v, { sig: 3 });

// Each item's measurements and fitted path against the failure threshold.
function pathTraces(r, xTitle, yTitle, tUnit, mUnit) {
  const units = r.units || [];
  const colour = itemColour(units.length);
  const few = fewItems(units.length);
  const data = [];
  units.forEach((u, idx) => {
    const color = colour(idx);
    // Paler past the item's last reading: from there on the line is the fit's, not the item's.
    const last = Math.max(...u.scatter.x);
    const cut = u.line.x.findIndex((x) => x > last);
    const parts = cut < 1 ? [[0, u.line.x.length, few ? 1 : 0.6]] : [[0, cut + 1, few ? 1 : 0.6], [cut, u.line.x.length, few ? 0.45 : 0.25]];
    parts.forEach(([from, to, opacity]) => data.push({
      x: u.line.x.slice(from, to), y: u.line.y.slice(from, to), mode: "lines", type: "scatter",
      line: { color, width: 1.5, dash: few ? lineDash(idx) : "solid" }, opacity, name: u.id,
      hoverinfo: "skip", showlegend: false,
    }));
    data.push(dataPoints({
      x: u.scatter.x, y: u.scatter.y, marker: { color, symbol: few ? seriesSymbol(idx) : "circle" }, name: u.id,
      showlegend: few,
      hovertemplate: `<b>%{fullData.name}</b><br>%{x:,}${tUnit}<br>%{y}${mUnit}<extra></extra>`,
    }));
  });
  const layout = {
    showlegend: few,
    ...(few ? {} : { margin: { t: 24 } }),
    xaxis: { title: { text: xTitle } },
    yaxis: { title: { text: yTitle } },
    // The failure threshold: red, it is where an item has failed.
    shapes: [referenceShape({ y: r.threshold, line: { color: DANGER, width: 1.5 } })],
    annotations: [{
      xref: "paper", x: 1, y: r.threshold, xanchor: "right", yanchor: "bottom",
      text: `Threshold ${thresholdText(r)}`, showarrow: false, font: { color: DANGER },
    }],
  };
  return { data, layout };
}

// The population's reliability curve with its band, the chosen reliability,
// the design life (the band's lower end there) and the best estimate; the
// chosen time's reading when there is one.
function relTraces(curves, xTitle, rel, life, atTime) {
  const data = [];
  if (curves.lower && curves.upper) data.push(...bandPair(curves.x, curves.lower, curves.upper, { name: `${pct(bandLevel(curves))}% confidence band (two-sided)` }));
  data.push(fitLine({ x: curves.x, y: curves.sf, name: "Reliability" }));
  const layout = {
    showlegend: false,
    margin: { t: 16 },
    xaxis: { title: { text: xTitle } },
    yaxis: { title: { text: "Reliability" }, range: [0, 1.02] },
    shapes: [referenceShape({ y: rel, line: { dash: "dot" } })],
    annotations: [{
      xref: "paper", x: 1, y: rel, xanchor: "right", yanchor: "bottom",
      text: `R = ${pct(rel * 100)}%`, showarrow: false,
    }],
  };
  if (life?.lower != null) {
    layout.shapes.push(referenceShape({ x: life.lower, yref: "y", y0: 0, y1: rel }));
    data.push(optimumMarker({ x: [life.lower], y: [rel], name: "Design life", text: undefined, mode: "markers", hoverinfo: "x" }));
    layout.annotations.push({ x: life.lower, y: 0, yanchor: "bottom", xanchor: "left", xshift: 4, text: "Design life", showarrow: false });
  }
  if (life?.value != null) {
    data.push(dataPoints({
      x: [life.value], y: [rel], name: "Best estimate", hoverinfo: "x",
      marker: { symbol: "circle-open", size: 8, line: { color: DATA_INK, width: 1.5 } },
    }));
  }
  if (atTime?.value != null) {
    layout.shapes.push(referenceShape({ x: atTime.t, line: { dash: "dot" } }));
    data.push(dataPoints({
      x: [atTime.t], y: [atTime.value], name: "At this time", hoverinfo: "x+y",
      marker: { symbol: "diamond", size: 9, color: DATA_INK },
    }));
  }
  return { data, layout };
}

// "3,210–3,950 hours" (or "—").
const spanText = (lo, hi, u) => (lo != null && hi != null ? `${formatRange(lo, hi)}${u}` : "—");

// The model's life model, parameters by their plain names (shape before scale).
function lifeParams(r) {
  const life = r.life_model || {};
  const asResult = { distribution: life.distribution, distribution_id: life.distribution_id, unit: r.unit };
  const order = ["beta", "alpha", "mu", "sigma"];
  return [...(life.params || [])]
    .sort((a, b) => order.indexOf(a.name) - order.indexOf(b.name))
    .map((p) => ({ ...paramView(asResult, p), name: p.name }));
}

// SurPyval's caveat that the between-unit covariance is on its boundary, so the life bounds drawn
// from it are unreliable (CMA-J08): beside every life bound.
function BoundsCaveat({ r }) {
  return r?.bounds_caveat ? <Callout tone="warning" role={null} title="Life bounds unreliable">{r.bounds_caveat}</Callout> : null;
}

// ---- Paths --------------------------------------------------------------------

function PathsTab({ r, name, design, onDiag, onCalc, onData }) {
  const xTitle = r.unit ? `Time (${r.unit})` : "Time";
  const yTitle = r.measurement_unit ? `Measurement (${r.measurement_unit})` : "Measurement";
  const tUnit = r.unit ? ` ${unitInText(r.unit)}` : "";
  const mUnit = r.measurement_unit ? ` ${r.measurement_unit}` : "";
  const paths = pathTraces(r, xTitle, yTitle, tUnit, mUnit);
  const units = r.units || [];
  const never = notHeading(r);
  const mean = meanAnswer(r);
  const formula = PATH_FORMULAS[r.path_model?.id];
  const best = (r.path_selection || []).length > 1 ? r.path_selection[0] : null;
  return (
    <PlotPanel
      plot={
        <PlotCard>
          <Plot fill data={paths.data} layout={paths.layout} download={`${name || "Degradation model"} — degradation paths`} />
        </PlotCard>
      }
      side={
        <>
          <FirstToCross r={r} onData={onData} />
          <Panel mode="inline" compact title="The model"
                 facts={[
                   { key: "path", label: "Path", value: r.path_model?.name || "—", bound: formula ? `y = ${formula}` : null },
                   { key: "threshold", label: "Threshold", value: thresholdText(r) },
                   { key: "life", label: "Life", value: r.life_model?.distribution || "—" },
                   ...lifeParams(r).map((p) => ({ key: `p-${p.name}`, label: p.label, value: p.value })),
                   mean.kind === "mean" && { key: "mean", label: "Mean life", value: `${formatNumber(mean.value)}${tUnit}` },
                   { key: "data", label: "Data",
                     value: `${formatCount(r.n_units ?? units.length)} items${never ? `, ${never} not heading to the threshold` : ""}` },
                   r.left_out?.length > 0 && { key: "left", label: "Readings left out of the fit", value: formatCount(r.left_out.length),
                     bound: leftOutWords(r) },
                   r.against_wear?.length > 0 && { key: "against", label: "Readings moving away from the threshold",
                     value: itemList(r.against_wear),
                     title: "Items with a later reading further from the threshold than an earlier one (against the wear): gauge scatter or a reading to check" },
                   best && onDiag && { key: "paths", label: "Path comparison", value: `AICc ${formatNumber(best.aicc, { sig: 4 })}`, onClick: onDiag,
                                       ariaLabel: `Path comparison: ${best.name} has the lowest AICc. Open Diagnostics` },
                 ]} />
          {design && <DesignLife design={design} onCalc={onCalc} />}
          <BoundsCaveat r={r} />
          <p className="life-method text-muted xs">
            Each item's path is extended to the threshold; the {r.life_model?.distribution || "life"} model is fitted
            to those crossing times, and gives a new item's life: one with no readings yet. These items have their own
            times, on the Data tab. A path is paler past its item's last reading.{!fewItems(units.length) && " Hover a point for its item."}
          </p>
        </>
      }
    />
  );
}

// Who gets there first: the three soonest items, each with its lower bound, and the way to them all.
function FirstToCross({ r, onData }) {
  const rows = crossingRows(r).filter((x) => x.time != null || x.own != null);
  if (!rows.length) return null;
  const unit = r.unit ? unitInText(r.unit) : "";
  return (
    <>
      <Panel mode="inline" compact title="First of these items to reach the threshold"
             facts={rows.slice(0, 3).map((x) => ({
               key: x.id, label: x.id, value: formatWithUnit(x.time ?? x.own, unit),
               bound: x.lower != null ? formatBound(null, { lower: x.lower }, { side: "lower", level: x.level, unit }) : null,
             }))} />
      {onData && rows.length > 3 && (
        <button type="button" className="link quiet deg-to-calc" onClick={onData}>All {formatCount(rows.length)} items ›</button>
      )}
    </>
  );
}

// The design life as a fact row: the B-life's best estimate, with its one-sided
// lower bound (the band's lower end at the chosen reliability) under it.
function DesignLife({ design, onCalc }) {
  const { life, relPct, lifeLevel, unit } = design;
  const u = unit ? ` ${unitInText(unit)}` : "";
  const label = `B${pct(100 - relPct)} life`;
  const fact = life?.value != null || life?.lower != null
    ? { key: "b", label,
        value: life.value != null ? `${formatNumber(life.value)}${u}` : "—",
        bound: life.lower != null
          ? formatBound(null, { lower: life.lower }, { side: "lower", level: lifeLevel / 100, unit: u.trim() }) || null
          : "Lower bound: not on the band" }
    : { key: "b", label, value: `Not reached within the curve (${pct(relPct)}% survival)` };
  return (
    <>
      <Panel mode="inline" compact title="Design life of a new item" facts={[fact]} />
      {onCalc && <button type="button" className="link quiet deg-to-calc" onClick={onCalc}>Another reliability or confidence ›</button>}
    </>
  );
}

// ---- Calculator ---------------------------------------------------------------

function CalculatorTab({ r, name, curves, band, relPct, setRelPct, time, setTime }) {
  const xTitle = r.unit ? `Time (${r.unit})` : "Time";
  const u = r.unit ? ` ${unitInText(r.unit)}` : "";
  const rel = Math.min(Math.max(relPct / 100, 1e-6), 1 - 1e-6);
  const life = timeAtReliability(curves, rel);
  const t = time === "" ? null : Number(time);
  const at = t != null ? reliabilityAt(curves, t) : null;
  const traces = relTraces(curves, xTitle, rel, life, at && !at.beyond ? { ...at, t } : null);
  const level = bandLevel(curves);
  const os = lifeBoundLevel(curves);
  return (
    <PlotPanel
      plot={
        <PlotCard>
          <Plot fill data={traces.data} layout={traces.layout} download={`${name || "Degradation model"} — reliability and design life`} />
        </PlotCard>
      }
      side={
        <>
          <Panel mode="inline" compact title="Ask the model">
            <div className="calc-eval-body">
              <Field size="compact" label="Reliability">
                <QuantityInput inputMode="numeric" min="1" max="99" step="1" unit="%" chars={4} value={relPct}
                               onChange={(v) => setRelPct(Number(v))} />
              </Field>
              <Field size="compact" label="Time">
                <QuantityInput min="0" value={time} placeholder="any time" suffix={r.unit ? unitInText(r.unit) : null} chars={8}
                               onChange={setTime} />
              </Field>
              <BandInput band={band} />
            </div>
          </Panel>
          {band.error && <div className="life-reading caveat" role="alert">{band.error}</div>}
          <BoundsCaveat r={r} />
          <div className="deg-answers" aria-live="polite">
            <Panel mode="inline" compact title={`Time to ${pct(relPct)}% reliability`}
                   facts={[
                     // The bound under the estimate is the design life: the cautious figure to plan with.
                     { key: "best", label: "Best estimate", value: life?.value != null ? `${formatNumber(life.value)}${u}` : "—",
                       bound: formatBound(null, { lower: life?.lower }, { side: "lower", level: os, unit: u.trim() }) || null,
                       title: "The design life: a one-sided lower bound on the time to this reliability" },
                     { key: "band", label: `${pct(level)}% band`, value: spanText(life?.bandLower, life?.upper, u) },
                   ]} />
            {at && (
              <Panel mode="inline" compact title={`Reliability at ${formatNumber(t)}${u}`}
                     facts={at.beyond ? [] : [{
                       key: "rel", label: "Best estimate", value: formatPercent(at.value, { sig: 3 }),
                       // A chance of surviving: its one-sided lower bound (the app's rule); curves from
                       // before it have only the plotted band, shown two-sided as it is.
                       bound: (at.bound != null ? formatBound(null, { lower: at.bound }, { side: "lower", level: os, fmt: pctOf })
                         : formatBound(null, { lower: at.lower, upper: at.upper }, { level, fmt: pctOf })) || null,
                       title: at.bound != null ? "At least this likely to survive to that time: a one-sided lower bound" : undefined,
                     }]}>
                {at.beyond && <p className="text-muted sm mf-pad">Past the curve's end, where 99% have failed.</p>}
              </Panel>
            )}
          </div>
          <p className="life-method text-muted xs">
            The design life is a one-sided {pct(os)}% lower bound on the time to that reliability
            {curves?.life_lower ? "" : ` (the lower end of the two-sided ${pct(level)}% band)`}, the cautious figure to plan with.
            {" "}Both are for an item with no readings yet: one with readings has its own time on the Data tab.
            {curves?.life_lower ? ` The reliability at a time gets a one-sided ${pct(os)}% lower bound too (at least this likely to survive).` : ""}{" "}
            The shaded band, two-sided {pct(level)}%, is the uncertainty in the population curve from tracking only {r.n_units ?? (r.units || []).length} items.
          </p>
        </>
      }
    />
  );
}

// The band's confidence, typed (the Calculator) — fetched again on Enter or
// leaving the field. A shared page can't ask the model.
function BandInput({ band }) {
  const [text, setText] = useState(String(band.level));
  const [prev, setPrev] = useState(band.level);
  if (band.level !== prev) {
    setPrev(band.level);
    setText(String(band.level));
  }
  const commit = () => {
    const v = Number(text);
    if (v > 0 && v < 100 && v !== band.level) band.set(v);
    else setText(String(band.level));
  };
  return (
    <>
      <Field size="compact" label="Confidence">
        <QuantityInput inputMode="numeric" min="1" max="99" step="1" unit="%" chars={4} value={text}
                       disabled={!band.can || band.busy}
                       onChange={setText} onBlur={commit}
                       onKeyDown={(e) => { if (e.key === "Enter") commit(); }} />
      </Field>
      {!band.can && <span className="life-method sign-in-note text-muted xs">{SIGN_IN}</span>}
      {band.busy && <span className="life-method text-muted xs">Calculating…</span>}
    </>
  );
}

// ---- Model characteristics ------------------------------------------------------

function CharsTab({ r, curves, band, onCalc }) {
  const u = r.unit ? ` ${unitInText(r.unit)}` : "";
  const mean = meanAnswer(r);
  const rows = bLives(curves);
  const median = rows.find((b) => b.label === "B50");
  const b10 = rows.find((b) => b.label === "B10");
  const level = bandLevel(curves);
  const os = lifeBoundLevel(curves);
  return (
    <NumbersSheet className="model-chars">
      <Panel mode="inline" compact className="model-chars-card" title="Mean and design life"
             facts={[
               { key: "mean", label: "Mean life (MTTF)", value: mean.kind === "mean" ? `${formatNumber(mean.value)}${u}` : "None" },
               // The design life is B10's one-sided lower bound (or the band's lower end, for a model saved before).
               b10?.lower != null && {
                 key: "b10", label: "B10 (design life)", value: b10.value != null ? `${formatNumber(b10.value)}${u}` : "—",
                 bound: formatBound(null, { lower: b10.lower }, { side: "lower", level: os, unit: u.trim() }),
                 title: curves?.life_lower ? "The design life: B10's one-sided lower bound" : `The design life: the ${pct(level)}% band's lower end`,
               },
               median?.value != null && {
                 key: "median", label: "Median (B50)", value: `${formatNumber(median.value)}${u}`,
                 bound: formatBound(null, { lower: median.lower }, { side: "lower", level: os, unit: u.trim() }) || null,
               },
             ]}>
        <div className="model-chars-what text-muted sm">
          {mean.kind === "mean" ? (
            <p>The average time to reach the threshold, from the life model fitted to the items' crossing times (the
              fit gives the mean alone, with no band). Half the items reach it by the median.</p>
          ) : <p>{mean.why}</p>}
          {mean.caveat && <p className="text-muted">{mean.caveat}</p>}
        </div>
      </Panel>
      <Panel mode="inline" compact className="model-chars-card" title="B-lives"
             facts={rows.map((b) => ({
               key: b.label, label: b.label === "B50" ? "B50 (median)" : b.label,
               value: b.value != null ? `${formatNumber(b.value)}${u}` : "—",
               // Each B-life with its one-sided lower bound (the app's rule for life bounds), the
               // same figure the design life and the answer line give.
               bound: formatBound(null, { lower: b.lower }, { side: "lower", level: os, unit: u.trim() }) || null,
               title: `${b.label}: the time by which ${Math.round(b.p * 100)}% have reached the threshold`,
             }))}>
        {!rows.length && <p className="text-muted sm mf-pad">This model gives no reliability curve.</p>}
        <BoundsCaveat r={r} />
        <p className="text-muted sm mf-pad">
          B10 is the time by which 10% have reached the threshold (90% still in service). Each lower bound is
          one-sided {pct(os)}%; B10's is the design life. {!band.can && <span className="sign-in-note">{SIGN_IN}</span>}
        </p>
        {onCalc && (
          <button type="button" className="link model-chars-blives" onClick={onCalc}>
            Another reliability: use the Calculator ›
          </button>
        )}
      </Panel>
    </NumbersSheet>
  );
}

// ---- Diagnostics --------------------------------------------------------------

function ResidualsCheck({ r, name }) {
  const s = scatterCheck(r);
  const units = r.units || [];
  const colour = itemColour(units.length);
  const mUnit = r.measurement_unit ? ` ${r.measurement_unit}` : "";
  const traces = units.map((u, i) => dataPoints({
    x: u.scatter.x, y: u.residuals, name: u.id,
    marker: { color: colour(i), size: 6, symbol: fewItems(units.length) ? seriesSymbol(i) : "circle" },
    hovertemplate: `<b>%{fullData.name}</b><br>%{x:,}${r.unit ? ` ${unitInText(r.unit)}` : ""}: %{y:+.3~g}${mUnit}<extra></extra>`,
  }));
  const shapes = [referenceShape({ y: 0, line: { dash: "solid" } })];
  if (s?.sigma) {
    shapes.push(referenceShape({ y: 2.5 * s.sigma }), referenceShape({ y: -2.5 * s.sigma }));
  }
  return (
    <CheckCard chart question="Do the readings scatter evenly about each path?" term="residuals"
               finding={s?.words}
               footer={<p className="text-muted">Each reading less its item's path; dashed: ±2.5 σ. A curve or a funnel says the path shape doesn't suit the readings.</p>}>
      <Plot fill data={traces} download={`${name || "Degradation model"} — residuals`}
            layout={{ ...(fewItems(units.length) ? {} : SMALL), showlegend: fewItems(units.length), shapes,
                      xaxis: { title: { text: r.unit ? `Time (${r.unit})` : "Time" } },
                      yaxis: { title: { text: `Reading − path${r.measurement_unit ? ` (${r.measurement_unit})` : ""}` }, zeroline: false } }} />
    </CheckCard>
  );
}

function PathRankingCheck({ r }) {
  const ranking = pathRanking(r);
  if (!ranking) return null;
  return (
    <CheckCard question="Which path shape fits the readings best?" term="AICc ranking"
               finding={ranking.words}
               footer={<p className="text-muted">Every shape fitted to every item's readings; lower AICc is better, and the lowest whose paths keep heading to the threshold is used. A shape with no score wasn't fitted, for the reason given.</p>}>
      <table className="table table-compact table-numbers">
        <thead><tr><th>Path</th><th>ΔAICc</th></tr></thead>
        <tbody>
          {ranking.rows.map((row) => (
            <tr key={row.id} className={row.current ? "is-selected" : undefined}>
              <td>{row.name}{row.current && <span className="text-muted xs"> · used</span>}
                {row.turnsBack && <span className="text-muted xs"> · turns back before the threshold ({row.turnsBack.join(", ")})</span>}</td>
              <td>{row.delta == null ? <span className="text-muted">not fitted: {row.notFitted}</span>
                : row.delta === 0 ? "0 (lowest)" : `+${formatDecimals(row.delta, { min: 1, max: 1 })}`}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </CheckCard>
  );
}

function DiagTab({ r, name, modelId }) {
  const induced = useInducedLife(modelId);
  const s = scatterCheck(r);
  const ranking = pathRanking(r);
  // The two charted checks are alternatives: where both can't sit side by
  // side at a readable width, a switch shows one.
  const checks = [
    modelId && {
      id: "induced",
      label: "Two routes to a life",
      node: <InducedLifeCheck induced={induced} unit={r.unit} name={name} />,
    },
    s && {
      id: "resid",
      label: "Scatter about each path",
      node: <ResidualsCheck r={r} name={name} />,
    },
  ].filter(Boolean);
  const notes = [
    !ranking && r.path_model?.name && `The ${r.path_model.name.toLowerCase()} path was chosen when fitting, so no other shapes were compared.`,
    !s && "The readings' scatter about each path isn't stored with this model: fit it again to see that check.",
    !modelId && "The induced life needs a copy of this model: sign in to see it.",
  ].filter(Boolean);
  return (
    <ChecksGrid
      className="deg-diag"
      side={
        <>
          {ranking && <PathRankingCheck r={r} />}
          {modelId && <InducedLifeCard induced={induced} unit={r.unit} />}
          {notes.length > 0 && (
            <Panel mode="inline" compact className="mf-flex-none" title="About these checks">
              {notes.map((n) => <p className="text-muted sm mf-pad" key={n}>{n}</p>)}
            </Panel>
          )}
        </>
      }
    >
      {checks.length ? <ChartPair label="Check" items={checks} /> : (
        <p className="text-muted">No checks for this model beyond the path comparison.</p>
      )}
    </ChecksGrid>
  );
}

// ---- Data ---------------------------------------------------------------------

function DataTab({ r, name, datasetId }) {
  const units = r.units || [];
  const never = notHeading(r);
  const rows = crossingRows(r);
  const ranged = rows.some((x) => x.time != null);
  const time = (v, opts) => (v == null ? "—" : formatNumber(v, opts));
  const counts = [
    ["Items", r.n_units ?? units.length],
    never ? ["Not heading to the threshold", never] : null,
    ["Readings", r.n_measurements],
  ].filter((row) => row && row[1] != null);
  const v = Number(r.measurement_var);
  const sigma = Number.isFinite(v) && v >= 0 ? Math.sqrt(v) : null;
  const mUnit = r.measurement_unit ? ` ${r.measurement_unit}` : "";
  const formula = PATH_FORMULAS[r.path_model?.id];
  const chosen = pathChosenText(r);
  return (
    <TablePanel
      main={
        <>
          <Panel mode="inline" compact className="mf-flex-none" title="What it was fitted to"
                 aside={datasetId && <Link className="link" to={`/data/${datasetId}`}>Open the dataset ›</Link>}
                 facts={[
                   ...counts.map(([k, n]) => ({ key: k, label: k, value: formatCount(Number(n)) })),
                   r.left_out?.length > 0 && { key: "left", label: "Readings left out", value: formatCount(r.left_out.length), bound: leftOutWords(r) },
                   r.unit && { key: "unit", label: "Time unit", value: unitInText(r.unit) },
                   r.measurement_unit && { key: "munit", label: "Measurement unit", value: r.measurement_unit },
                 ]} />
          <ScrollCard className="deg-crossings" title={r.unit ? `When each item reaches the threshold, in ${unitInText(r.unit)}` : "When each item reaches the threshold"} sub={ranged ? CROSSING_BASIS : NO_RANGE}
                      actions={rows.length > 0 && <CsvButton rows={() => crossingCsvRows(r)} filename={csvFileName(name || "Degradation model", "items")}
                                                             what="the items' times" />}>
            <table className="table table-compact">
              <thead><tr><th>Item</th>
                {ranged && <><th className="mf-num">Best estimate</th><th className="mf-num">At least (90%)</th></>}
                <th className="mf-num">Its own line</th><th className="mf-num">Last read at</th><th className="mf-num">Readings</th></tr></thead>
              <tbody>
                {rows.map((x) => (
                  <tr key={x.id}>
                    <td className="deg-item">{x.id}</td>
                    {ranged && (
                      <>
                        <td className="mf-num">{time(x.time, { sig: 4 })}</td>
                        <td className="mf-num">{time(x.lower, { sig: 4, round: "down" })}</td>
                      </>
                    )}
                    <td className="mf-num">{x.own == null ? "never reaches it" : time(x.own, { sig: 4 })}</td>
                    <td className="mf-num">{time(x.last, { sig: 4 })}</td>
                    <td className="mf-num">{x.readings ?? "—"}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </ScrollCard>
        </>
      }
      side={
        <>
          <ScrollCard title="Every parameter" className="deg-params">
            <table className="table table-compact">
              <thead><tr><th>Parameter</th><th className="mf-num">Estimate</th></tr></thead>
              <tbody>
                <tr className="deg-part"><th colSpan={2}>Life: {r.life_model?.distribution || "—"}</th></tr>
                {lifeParams(r).map((p) => (
                  <tr key={p.name}><td>{p.label}</td><td className="mf-num">{formatNumber((r.life_model.params.find((q) => q.name === p.name) || {}).value, { sig: 4 })}</td></tr>
                ))}
                <tr className="deg-part"><th colSpan={2}>Path: {r.path_model?.name || "—"}{formula ? ` (y = ${formula})` : ""}, the population's mean</th></tr>
                {pathParams(r).map((p) => (
                  <tr key={p.name}><td>{p.name}</td><td className="mf-num">{formatNumber(p.value, { sig: 4 })}</td></tr>
                ))}
                {sigma != null && (
                  <tr><td>Scatter of the readings (σ{mUnit ? `,${mUnit}` : ""})</td><td className="mf-num">{formatNumber(sigma, { sig: 4 })}</td></tr>
                )}
              </tbody>
            </table>
          </ScrollCard>
          <Panel mode="inline" compact className="mf-flex-none" title="How it was fitted">
            <p className="text-muted sm mf-pad">
              A {String(r.path_model?.name || "fitted").toLowerCase()} path ({chosen}) for each item, run on to the
              threshold of {thresholdText(r)}. The {r.life_model?.distribution || "life"} model is fitted to the crossing
              times; the population of paths by {POPULATION_METHODS[r.population_method] || r.population_method || "moments"}.
            </p>
          </Panel>
        </>
      }
    />
  );
}

// ---- The view -------------------------------------------------------------------

// The band at the page's confidence: seeded from the saved curves, fetched
// at another level for a saved model. Shared by the Paths panel, the
// Calculator and Model characteristics.
function useBand(results, modelId) {
  const saved = results?.life_model?.curves || null;
  const [curves, setCurves] = useState(saved);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);
  useEffect(() => { setCurves(saved); setError(null); }, [results]); // eslint-disable-line react-hooks/exhaustive-deps
  const level = bandLevel(curves);
  // A model saved before the life bounds' own 90% one-sided curve: ask the model for it once.
  useEffect(() => {
    if (!modelId || !saved || saved.life_lower) return;
    degradationReliability(modelId, level / 100).then((c) => { if (c?.x && c.life_lower) setCurves(c); }).catch(() => {});
  }, [modelId, saved]); // eslint-disable-line react-hooks/exhaustive-deps
  const set = async (pctLevel) => {
    if (!modelId) return;
    const conf = pctLevel / 100;
    if (!(conf > 0 && conf < 1)) return;
    setBusy(true);
    setError(null);
    try {
      const c = await degradationReliability(modelId, conf);
      if (c && c.x) setCurves(c);
      else setError("No confidence band for this model.");
    } catch (err) {
      setError(err.message || "Couldn't work out the confidence band.");
    } finally {
      setBusy(false);
    }
  };
  return { curves, level, set, busy, error, can: !!modelId };
}

// A wear process (gamma or Wiener) has no per-item paths: its own view.
export default function DegradationResultView(props) {
  if (props.results?.model_type === "process") {
    return <WearProcessView results={props.results} name={props.name} datasetId={props.datasetId}
                            tab={props.tab} onTab={props.onTab} />;
  }
  return <PathModelView {...props} />;
}

function PathModelView({ results, modelId = null, name = null, datasetId = null,
                         tab: wanted = undefined, onTab = null }) {
  const r = results || {};
  const tabs = degradationTabs(r, { modelId });
  const [own, setOwn] = useState(() => resolveDegradationTab(tabs, wanted));
  const tab = resolveDegradationTab(tabs, wanted !== undefined && onTab ? wanted : own);
  const setTab = (id) => { setOwn(id); onTab?.(id); };
  const has = (id) => tabs.some((t) => t.id === id);
  const band = useBand(r, modelId);
  // The Calculator's inputs live here, so they survive switching tabs.
  const [relPct, setRelPct] = useState(90);
  const [time, setTime] = useState("");
  const rel = Math.min(Math.max(relPct / 100, 1e-6), 1 - 1e-6);
  const design = band.curves
    ? { life: timeAtReliability(band.curves, rel), relPct, lifeLevel: lifeBoundLevel(band.curves), unit: r.unit }
    : null;
  const toCalc = has("calc") ? () => setTab("calc") : null;

  let body = null;
  if (tab === "paths") {
    body = <PathsTab r={r} name={name} design={design} onDiag={has("diag") ? () => setTab("diag") : null} onCalc={toCalc}
                     onData={() => setTab("data")} />;
  } else if (tab === "calc") {
    body = (
      <CalculatorTab r={r} name={name} curves={band.curves} band={band}
                     relPct={relPct} setRelPct={setRelPct} time={time} setTime={setTime} />
    );
  } else if (tab === "chars") {
    body = <CharsTab r={r} curves={band.curves} band={band} onCalc={toCalc} />;
  } else if (tab === "diag") {
    body = <DiagTab r={r} name={name} modelId={modelId} />;
  } else if (tab === "data") {
    body = <DataTab r={r} name={name} datasetId={datasetId} />;
  }
  return <ModelTabs tabs={tabs} value={tab} onChange={setTab}>{body}</ModelTabs>;
}
