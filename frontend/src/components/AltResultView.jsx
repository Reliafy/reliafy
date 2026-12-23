import { useState } from "react";
import Plot from "./Plot.jsx";
import { COLORWAY, GRID, SURFACE, lineDash, percentTicks, seriesSymbol } from "../plotTheme.js";
import AltCalculator, { initAltCalc } from "./AltCalculator.jsx";
import NoMaximumNotice from "./NoMaximumNotice.jsx";
import { ModelTabs } from "./model/ModelFrame.jsx";
import { PlotCard, PlotPanel } from "./model/ModelLayouts.jsx";
import Panel from "./Panel.jsx";
import AltLifeStress from "./alt/AltLifeStress.jsx";
import AltDiagnostics from "./alt/AltDiagnostics.jsx";
import AltData from "./alt/AltData.jsx";
import { altTabs, defaultUse, levelKey, resolveAltTab, seriesLabel, shapeParam, stressAtUseFor } from "../altFrame.js";
import { formatNumber } from "../format.js";
import "./alt/AltFrame.css";
import Callout from "./ui/Callout.jsx";

// A fitted accelerated life model in the model frame's tabs:
//   Life-stress       life against stress, to the use stress (two charts for
//                     two stresses), with the life there, the shape and the
//                     acceleration factor against each tested level
//   Probability plot  each tested level on probability paper
//   Calculator        the model at a use stress (a saved model only)
//   Diagnostics       can I trust it: the shape, the life model, the other
//                     life models, the distance to the use stress
//   Data              each level, how it was fitted, every parameter
// The page around it gives the header (ModelFrame). The use stress is one
// for the whole page: Life-stress, the Calculator and Diagnostics share it.
// ``tab`` / ``onTab``: the open tab (a page keeps it in its address).
// ``onUseStress``: told the use stress (in the model's units) once the user
// enters one, so the page's "Plan the next test" carries it. ``onUseTyped``:
// told it as typed (the user's units), so the page can keep it with the model.
// ``initialUse``: the use stress to open at (the wizard's Model step, or the
// one kept with the saved model), as typed.
export default function AltResultView({ results, modelId = null, name = null, datasetId = null,
                                        tab: wanted = undefined, onTab = null, onUseStress = null,
                                        initialUse = null, onUseTyped = null, onPick = null }) {
  const r = results || {};
  const tabs = altTabs(r, { saved: !!modelId });
  const [own, setOwn] = useState(() => resolveAltTab(tabs, wanted));
  const tab = resolveAltTab(tabs, wanted !== undefined && onTab ? wanted : own);
  const setTab = (id) => { setOwn(id); onTab?.(id); };

  // The use stress (as typed), and whether it is still the default.
  const startUse = () => (initialUse ? initialUse.map(String) : defaultUse(r).map(String));
  const [use, setUseRaw] = useState(startUse);
  // A use stress the user gave (on the Model step or kept with the model) isn't the default.
  const [edited, setEdited] = useState(!!initialUse);
  const setUse = (next) => {
    setUseRaw(next); setEdited(true);
    onUseStress?.(stressAtUseFor(r, next));
    onUseTyped?.(next);
  };
  const [calc, setCalc] = useState(() => initAltCalc(r));
  const [prev, setPrev] = useState(r);
  if (r !== prev) {
    // Another fit in place (the wizard): start again from its defaults.
    setPrev(r);
    setUseRaw(startUse());
    setEdited(!!initialUse);
    setCalc(initAltCalc(r));
  }

  let body = null;
  if (tab === "life") {
    body = <AltLifeStress results={r} modelId={modelId} name={name} use={use} onUse={setUse} edited={edited} />;
  } else if (tab === "prob") {
    body = <ProbabilityTab results={r} name={name} />;
  } else if (tab === "calc") {
    body = <AltCalculator modelId={modelId} results={r} use={use} onUse={setUse} state={calc} setState={setCalc} />;
  } else if (tab === "diag") {
    body = <AltDiagnostics results={r} modelId={modelId} name={name} use={edited ? stressAtUseFor(r, use) : null}
                           onPick={onPick} />;
  } else if (tab === "data") {
    body = <AltData results={r} datasetId={datasetId} />;
  }

  const ranked = (r.selection?.candidates?.length || 0) > 1;
  const notices = [
    ranked && tab !== "diag" && (
      <Callout tone="info" role={null} className="m-0" key="best">
        Chosen by Best fit: <b>{r.life_model} · {r.distribution}</b> scored lowest of {r.selection.candidates.length}.{" "}
        <button type="button" className="link" onClick={() => setTab("diag")}>See the ranking</button>
      </Callout>
    ),
    ...[...(r.unit_warnings || []), ...(r.fit_warnings || [])].map((w) => <Callout tone="warning" role={null} className="m-0" key={w}>{w}</Callout>),
    r.no_finite_maximum && <NoMaximumNotice key="nfm" notice={r.no_finite_maximum} style={{ margin: 0 }} />,
  ].filter(Boolean);
  return (
    <ModelTabs
      tabs={tabs}
      value={tab}
      onChange={setTab}
      before={notices.length > 0 && <div className="mf-before alt-notices stack gap-1-5">{notices}</div>}
    >
      {body}
    </ModelTabs>
  );
}

// Each tested level on the distribution's probability paper: its failures
// (points) and the model's line for it. Parallel lines: one shape.
function ProbabilityTab({ results, name }) {
  const r = results;
  const prob = r.probability_plot || {};
  const traces = [];
  // The legend in the user's units ("Temperature (°C)" over "114"), not kelvin.
  const full = (prob.series || []).map((raw) => seriesLabel(raw, r.stresses));
  const key = levelKey(full);
  (prob.series || []).forEach((raw, i) => {
    const s = { ...raw, label: key.labels[i] };
    const color = COLORWAY[i % COLORWAY.length];
    if (s.line) {
      traces.push({
        x: s.line.x, y: s.line.y, mode: "lines", type: "scatter",
        line: { color, width: 2, dash: lineDash(i) }, name: s.label, legendgroup: `p${i}`, hoverinfo: "skip",
      });
    }
    if (s.scatter) {
      traces.push({
        x: s.scatter.x, y: s.scatter.y, mode: "markers", type: "scatter",
        marker: { color, size: 7, symbol: seriesSymbol(i), line: { color: SURFACE, width: 0.5 } },
        name: s.label, legendgroup: `p${i}`, showlegend: !s.line,
        hovertemplate: `${full[i]}<extra></extra>`,
      });
    }
  });
  const layout = {
    margin: { r: 12, b: 44, l: 58 },
    xaxis: {
      title: { text: r.unit ? `Time (${r.unit})` : "Time" },
      tickvals: prob.x_ticks?.vals, ticktext: prob.x_ticks?.labels,
      showgrid: true, gridcolor: GRID,
    },
    yaxis: {
      title: { text: "Unreliability, F(t)" },
      tickvals: prob.y_ticks?.vals, ticktext: percentTicks(prob.y_ticks?.labels),
    },
    showlegend: true,
    ...(key.title ? { legend: { title: { text: key.title, side: "top" } } } : {}),
  };
  const shape = shapeParam(r);
  return (
    <PlotPanel
      plot={<PlotCard><Plot fill data={traces} layout={layout} download={`${name || "Model"} — probability plot`} /></PlotCard>}
      side={(
        <Panel mode="inline" compact className="mf-flex-none" title="Reading it"
               facts={[shape && { key: "shape", label: shape.label, value: formatNumber(shape.value) }]}>
          <p className="text-muted sm mf-pad">
            Each line is a tested level on {prob.distribution || r.distribution} paper: the points are its failures,
            the line the model's fit for it.
          </p>
          <p className="text-muted sm mf-pad">
            <b>Parallel lines</b> mean one shape at every stress. <b>Points along their line</b> mean the
            distribution fits. Diagnostics tests both.
          </p>
        </Panel>
      )}
    />
  );
}
