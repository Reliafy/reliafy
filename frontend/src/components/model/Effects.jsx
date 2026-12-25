// The Effects tab (regressions, covariates that change over time, condition
// and life): what changes the life. A chart of each covariate's ratio with
// its 90% interval (a "forest" chart, with a reference line at 1), each effect
// as a labelled figure, and a panel with the baseline the ratios multiply.
import { Link } from "react-router-dom";
import cx from "../../cx.js";
import Plot from "../Plot.jsx";
import CiNote from "../CiNote.jsx";
import { paramView } from "../LifeSummary.jsx";
import { PlotCard, PlotPanel, ScrollCard } from "./ModelLayouts.jsx";
import Panel from "../Panel.jsx";
import { GroupCurvesCard, hasGroupCurves } from "./GroupCurves.jsx";
import { ACCENT, DATA_INK, logTicks, referenceShape } from "../../plotTheme.js";
import { formatBound, formatCount, formatNumber, formatPercent } from "../../format.js";
import { SHARED_SHAPE_NOTE, bothWaysRows, chartRow, dataWords, effectText, forestRows } from "../../modelFrame.js";
import { fmtP } from "../RegressionChecks.jsx";
import { LEVEL_TEXT, ciLevelOf, ciPct } from "../../levels.js";
import { unitInText } from "../unitText.js";

const sentence = (s) => (s ? s[0].toUpperCase() + s.slice(1) : s);

// What the ratio multiplies, on the axis: below 1 a shorter life for a time
// ratio, a lower failure rate for a hazard ratio.
const AXIS_TITLE = {
  "time ratio": "Time ratio: the life ×",
  "odds ratio of ever failing": "Odds ratio of ever failing ×",
  "odds ratio": "Odds ratio: the odds of having failed ×",
  "hazard ratio": "Hazard ratio: the failure rate ×",
};

export function ForestChart({ rows, ratioLabel, name, download }) {
  const additive = rows.some((r) => r.additive);
  const shown = rows.map(chartRow).filter((r) => (additive ? r.value != null : r.ratio != null && r.ratio > 0));
  if (!shown.length) return <p className="text-muted">No covariate effects to chart.</p>;
  const across = shown.some((r) => r.across);
  const label = (r) => (r.across ? r.label : r.unit ? `${r.label || r.name} (per ${r.unit})` : r.label || r.name);
  const point = (r) => (additive ? r.value : r.ratio);
  const hasCi = (r) => r.lo != null && r.hi != null && (additive || (r.lo > 0 && r.hi > 0));
  const trace = {
    type: "scatter", mode: "markers",
    x: shown.map(point),
    y: shown.map(label),
    marker: { color: ACCENT, size: 10, symbol: "square" },
    error_x: {
      type: "data", symmetric: false, color: DATA_INK, thickness: 1.5, width: 6,
      array: shown.map((r) => (hasCi(r) ? r.hi - point(r) : 0)),
      arrayminus: shown.map((r) => (hasCi(r) ? point(r) - r.lo : 0)),
    },
    customdata: shown.map((r) => (hasCi(r) ? `${formatNumber(r.lo)} to ${formatNumber(r.hi)}` : "no interval")),
    hovertemplate: `%{y}: %{x:.3~g} (${rows[0]?.level || LEVEL_TEXT} %{customdata})<extra></extra>`,
    name: additive ? "Coefficient" : sentence(ratioLabel || "ratio"),
  };
  const values = shown.flatMap((r) => [point(r), r.lo, r.hi]).filter((v) => v != null && (additive || v > 0));
  const lo = additive ? 0 : Math.min(1, ...values);
  const hi = additive ? 0 : Math.max(1, ...values);
  const span = additive ? 0 : Math.log10(hi) - Math.log10(lo);
  const pad = Math.max(0.08, span * 0.12);
  // Labelled in full (0.4, not Plotly's "4" between decades).
  const ticks = additive ? null : logTicks(10 ** (Math.log10(lo) - pad), 10 ** (Math.log10(hi) + pad));
  const layout = {
    showlegend: false,
    margin: { t: 10, r: 16, b: 46, l: 12 },
    xaxis: additive
      ? { title: { text: "Coefficient (0 = no effect)" }, zeroline: false }
      : {
          type: "log",
          title: { text: `${AXIS_TITLE[ratioLabel] || sentence(ratioLabel || "ratio")} (1 = no effect)` },
          range: [Math.log10(lo) - pad, Math.log10(hi) + pad],
          ...(ticks ? { tickmode: "array", tickvals: ticks.tickvals, ticktext: ticks.ticktext } : {}),
        },
    yaxis: { type: "category", autorange: "reversed", automargin: true, showgrid: false, ticks: "" },
    shapes: [referenceShape(additive ? { x: 0, line: { dash: "dot" } } : { x: 1, line: { dash: "dot" } })],
  };
  return (
    <>
      <Plot fill data={[trace]} layout={layout} download={download || `${name || "Model"} — effects`} />
      {across && (
        <p className="text-muted sm mf-pad">
          Each number is drawn across its data's range, lowest to highest value, so the effects share one scale.
          The ratio per +1 is listed below.
        </p>
      )}
    </>
  );
}

// Each effect as a labelled figure, with the p-value where the fit gives one.
function EffectWords({ rows, ratioLabel }) {
  const items = rows.map((r) => ({ key: r.name, text: effectText(r, ratioLabel), p: r.p }));
  if (!items.length) return <p className="text-muted sm mf-pad">This model has no covariates.</p>;
  return (
    <ul className="mf-effects-words">
      {items.map((it) => (
        <li key={it.key}>
          {it.text}
          {it.p != null && <span className="text-muted sm"> · p {it.p < 0.001 ? "" : "= "}{fmtP(it.p)}</span>}
        </li>
      ))}
    </ul>
  );
}

// Whether the Data tab has a standard error to show for the coefficients.
const hasStandardErrors = (result) =>
  (result.coef_table || []).some((r) => r.se != null) || (result.coefficients || []).some((c) => c.se != null);

// Where the only covariate splits the data into groups: are they really
// different? The log-rank test on the data, and each group's median life.
export function GroupTest({ test, unit, datasetId = null }) {
  if (!test) return null;
  const u = unitInText(unit);
  return (
    <Panel mode="inline" compact className="mf-flex-none" title="Log-rank test by group"
           facts={[
             { key: "logrank", label: "Log-rank test",
               value: <>χ² {formatNumber(test.statistic, { sig: 3 })}, {test.dof} d.f., p {test.p_value < 0.001 ? "" : "= "}{fmtP(test.p_value)}</> },
             ...(test.groups || []).map((g) => ({
               key: `g-${g.group}`, label: `${test.column} ${g.group}`,
               value: `median ${g.median != null ? `${formatNumber(g.median)}${u ? ` ${u}` : ""}` : "not reached"}`,
               bound: `${g.failures} of ${g.units} failed`,
             })),
           ]}>
      {datasetId && (
        <p className="sm mf-pad">
          <Link to={`/data/${datasetId}?compare=${encodeURIComponent(test.column)}&run=1`}>
            See each group's share failed by an age, and a Weibull of its own
          </Link>
        </p>
      )}
      {test.method && <p className="text-muted sm mf-pad">{test.method}</p>}
    </Panel>
  );
}

const baseOf = (result) => ({
  ...result, distribution_id: String(result.distribution_id || "").replace(/_(ph|aft|po|ah|frailty)$/, ""),
});

// The panel beside the chart: the baseline the ratios multiply, the data,
// a frailty model's spread between groups.
function EffectsPanel({ result, split, datasetId }) {
  const params = result.params || [];
  const base = baseOf(result);
  const data = result.tvc
    ? `${formatCount(result.tvc.items)} items over ${formatCount(result.tvc.rows)} rows`
      + (result.tvc.failures != null ? `, ${formatCount(result.tvc.failures)} failures` : "")
    : dataWords(result, split);
  const f = result.frailty;
  return (
    <>
      <GroupTest test={result.group_test} unit={result.unit} datasetId={datasetId} />
      <Panel mode="inline" compact title={params.length ? "Baseline (every covariate at 0)" : "Model"}
             facts={[
               ...params.map((p) => {
                 const v = paramView(base, p);
                 return { key: p.name, label: v.label, value: v.value, bound: formatBound(null, { lower: p.ci?.[0], upper: p.ci?.[1] }, { level: ciLevelOf(result) }) || null };
               }),
               !params.length && { key: "baseline", label: "Baseline", value: "none (semi-parametric)" },
               data && { key: "data", label: "Data", value: data },
             ]} />
      {result.cure?.cured_at_defaults != null && (
        <Panel mode="inline" compact title="Share that never fails"
               facts={[
                 { key: "cured", label: "At the covariate defaults", value: formatPercent(result.cure.cured_at_defaults) },
                 result.cure.susceptible_at_defaults != null && {
                   key: "susceptible", label: "Share that can ever fail", value: formatPercent(result.cure.susceptible_at_defaults),
                   bound: result.cure.susceptible_ci
                     ? formatBound(null, { lower: result.cure.susceptible_ci[0], upper: result.cure.susceptible_ci[1] },
                       { level: result.cure.susceptible_ci_level ?? 0.9, fmt: (v) => formatPercent(v) }) || null
                     : null,
                 },
                 ...(result.cure.covariates || []).map((c) => ({ key: `cov-${c.name}`, label: c.name, value: formatNumber(c.value) })),
               ]} />
      )}
      {f && (
        <Panel mode="inline" compact title="Group effect"
               facts={[
                 { key: "by", label: "Grouped by", value: `${f.group_column} · ${f.n_groups} groups` },
                 { key: "theta", label: <span title="How much the groups' hidden multipliers vary">Spread θ</span>, value: formatNumber(f.theta),
                   bound: f.theta_ci ? formatBound(null, { lower: f.theta_ci[0], upper: f.theta_ci[1] }, { level: f.theta_ci_level ?? 0.95 }) || null : null },
               ]}>
        </Panel>
      )}
      {result.se_note && <p className="life-method text-muted xs">{result.se_note}</p>}
      <CiNote params={params} note={result.ci_note} level={ciPct(result)} />
      <p className="life-method text-muted xs">
        {hasStandardErrors(result)
          ? "Every coefficient, with its standard error and p-value, is in the Data tab."
          : "Every coefficient, with its interval, is in the Data tab."}
      </p>
      {params.length > 1 && !result.tvc && <p className="life-method text-muted xs">{SHARED_SHAPE_NOTE}</p>}
    </>
  );
}

// A cure regression: each covariate acts on two parts, each with its own ratio, so each part
// gets its own chart and its own list (the chance of ever failing; the life of the units that can).
const CURE_PARTS = [
  ["incidence", "Chance of ever failing"],
  ["life", "Life of the units that can fail"],
];

function CureEffects({ result, name, split, datasetId }) {
  const rows = forestRows(result);
  const labels = result.ratio_labels || {};
  const parts = CURE_PARTS.map(([id, title]) => [id, title, rows.filter((r) => r.part === id)]).filter(([, , r]) => r.length);
  return (
    <PlotPanel
      plot={
        <>
          {parts.map(([id, title, partRows]) => (
            <PlotCard key={id} title={`${title}: each covariate's ${labels[id]}, with its ${ciPct(result)} interval`}>
              <ForestChart rows={partRows} ratioLabel={labels[id]} name={`${name || result.distribution} — ${title.toLowerCase()}`} />
            </PlotCard>
          ))}
        </>
      }
      below={
        <ScrollCard title="Each effect" className="mf-effects-card">
          {parts.map(([id, title, partRows]) => (
            <div key={id}>
              <p className="text-muted sm mf-pad">{title}</p>
              <EffectWords rows={partRows} ratioLabel={labels[id]} />
            </div>
          ))}
        </ScrollCard>
      }
      side={<EffectsPanel result={result} split={split} datasetId={datasetId} />}
    />
  );
}

export default function Effects({ result, name, split, datasetId = null, modelId = null }) {
  if (result.cure) return <CureEffects result={result} name={name} split={split} datasetId={datasetId} />;
  const rows = bothWaysRows(forestRows(result));
  // One category: its groups' curves first, and the few ratios in the height they need.
  const curves = hasGroupCurves(result, modelId);
  const inWords = (
    <ScrollCard title="Each effect" className="mf-effects-card">
      <EffectWords rows={rows} ratioLabel={result.ratio_label} />
    </ScrollCard>
  );
  return (
    <PlotPanel
      plot={
        <>
          {curves && <GroupCurvesCard result={result} name={name} modelId={modelId} />}
          <PlotCard className={curves ? cx("mf-forest", rows.length > 3 && "mf-forest-tall") : undefined}
                    title={result.ratio_label ? `Each covariate's ${result.ratio_label}, with its ${ciPct(result)} interval` : `Each covariate's effect, with its ${ciPct(result)} interval`}>
            <ForestChart rows={rows} ratioLabel={result.ratio_label} name={name || result.distribution} />
          </PlotCard>
        </>
      }
      below={curves ? null : inWords}
      side={<><EffectsPanel result={result} split={split} datasetId={datasetId} />{curves && inWords}</>}
    />
  );
}

// Condition and life: its hazard ratios (the reading, and each covariate at
// the same reading), charted and in words.
export function JointEffects({ results, name }) {
  const rows = forestRows(results);
  return (
    <PlotPanel
      plot={
        <PlotCard title={`What changes the risk: each hazard ratio, with its ${ciPct(results)} interval`}>
          <ForestChart rows={rows} ratioLabel="hazard ratio" name={name} />
        </PlotCard>
      }
      below={
        <ScrollCard title="Each effect" className="mf-effects-card">
          {rows.length ? (
            <ul className="mf-effects-words">{rows.map((r) => <li key={r.name}>{effectText(r, "hazard ratio")}</li>)}</ul>
          ) : <p className="text-muted sm mf-pad">No risk coefficients.</p>}
        </ScrollCard>
      }
      side={
        <>
          <Panel mode="inline" compact title="The risk part"
                 facts={[
                   { key: "reading", label: "Reading", value: `${results.marker || "reading"}${results.marker_unit ? ` (${results.marker_unit})` : ""}` },
                   { key: "covariates", label: "Covariates", value: (results.hazard_covariates || results.covariates || []).join(", ") || "none" },
                   { key: "baseline", label: "Baseline", value: "Weibull" },
                 ]} />
          <p className="life-method text-muted xs">
            The reading's ratio is per unit of the reading; a covariate's is at the same reading. Every parameter is
            in the Data tab.
          </p>
        </>
      }
    />
  );
}
