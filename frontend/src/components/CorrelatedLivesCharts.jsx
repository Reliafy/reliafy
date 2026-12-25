// The charts of a correlated-lives model, one at a time under a switch: every life surviving to
// the same time, every life failed by the same time, and each unit's lives against each other with
// where the fitted model puts them. Each has the same thing beside it if the lives were unrelated,
// dashed. The numbers come with the fit (backend/correlated_lives.py): nothing is worked out here.
import { useState } from "react";
import Plot from "./Plot.jsx";
import { PlotCard } from "./model/ModelLayouts.jsx";
import SegmentedControl from "./ui/SegmentedControl.jsx";
import Select from "./Select.jsx";
import { jointViews, pairPoints, pct3 } from "../correlatedLives.js";
import { bandPair, dataPoints, deepMerge, fitLine, optimumMarker, referenceLine, referenceShape } from "../plotTheme.js";
import { LEVEL_TEXT } from "../levels.js";
import { formatCount, formatPercent } from "../format.js";
import { unitInText } from "./unitText.js";

const LEGEND = { orientation: "h", y: 1.12 };

// ``answer``: the calculator's. Its point is marked when every life was asked at the same time, which is
// what the curve is of.
function JointCurve({ result, fails, answer }) {
  const c = result.curve;
  const t = answer?.at?.every((v) => v === answer.at[0]) ? answer.at[0] : null;
  const chance = fails ? answer?.all_fail : answer?.reliability;
  const [mid, edge, apart] = fails
    ? [c.all_fail, c.all_fail_upper, c.all_fail_independent] : [c.joint, c.lower, c.independent];
  const traces = [
    ...(fails
      ? bandPair(c.x, mid, edge, { name: `${LEVEL_TEXT} one-sided upper bound` })
      : bandPair(c.x, edge, mid, { name: `${LEVEL_TEXT} one-sided lower bound` })),
    fitLine({ x: c.x, y: mid, name: fails ? "Every life has failed by t" : "Every life survives to t" }),
    referenceLine({ x: c.x, y: apart, name: "If the lives were unrelated" }),
    ...(t > 0 && chance != null ? [optimumMarker({ x: [t], y: [chance], name: pct3(chance),
      textposition: fails ? "top left" : "top right", hovertemplate: "%{x:,}: %{y:.3f}<extra></extra>" })] : []),
  ];
  return (
    <Plot fill data={traces} download={`${result.distribution} — ${fails ? "every life failed" : "every life surviving"}`}
          layout={{ xaxis: { title: { text: `t, every life (${unitInText(result.unit || "") || "time"})` }, rangemode: "tozero" },
                    yaxis: { title: { text: "Probability" }, range: [0, 1.02] },
                    legend: LEGEND, margin: { t: 16, r: 8 } }} />
  );
}

function PairsChart({ result, across, up, answer }) {
  const lives = result.lives || [];
  const u = unitInText(result.unit || "");
  const { failed, running } = pairPoints(result.pairs, across, up);
  const axis = (k) => ({ title: { text: `${lives[k]?.column || `Life ${k + 1}`}${u ? ` (${u})` : ""}` }, rangemode: "tozero" });
  const hover = "%{x:,} · %{y:,}<extra></extra>";
  const share = (r) => formatPercent(r.share);
  const traces = [
    ...(result.pairs.regions || []).filter((r) => r.related).map((r) =>
      fitLine({ x: r.x, y: r.y, name: `${share(r)} of units, by the model`, hoverinfo: "skip",
                line: { width: r.share > 0.6 ? 1.25 : 2.25 } })),
    ...(result.pairs.regions || []).filter((r) => !r.related && r.share > 0.6).map((r) =>
      referenceLine({ x: r.x, y: r.y, name: `${share(r)} if the lives were unrelated` })),
    dataPoints({ x: failed.x, y: failed.y, name: "Units, every life failed", hovertemplate: hover, marker: { size: 5 } }),
    ...(running.x.length ? [deepMerge(dataPoints({ x: running.x, y: running.y, name: "A life still running", hovertemplate: hover }),
      { marker: { size: 6, symbol: "circle-open" } })] : []),
  ];
  return (
    <Plot fill data={traces} download={`${result.distribution} — each unit's lives`}
          layout={{ xaxis: axis(across), yaxis: axis(up), legend: LEGEND, margin: { t: 16, r: 8 },
                    // The times asked: failed by both are the units below and to the left.
                    shapes: answer?.at?.[across] > 0 && answer.at[up] > 0
                      ? [referenceShape({ x: answer.at[across] }), referenceShape({ y: answer.at[up] })] : [] }} />
  );
}

export default function CorrelatedLivesCharts({ result, answer = null }) {
  const views = jointViews(result);
  const [wanted, setWanted] = useState("survive");
  const [axes, setAxes] = useState([0, 1]);
  const view = views.some((v) => v.value === wanted) ? wanted : views[0]?.value;
  const lives = result.lives || [];
  if (!view) return <PlotCard title="Every life surviving to the same time"><p className="text-muted">No curve for this model.</p></PlotCard>;
  const p = result.pairs;
  const part = view === "pairs" && p.drawn < p.rows ? ` (${formatCount(p.drawn)} of ${formatCount(p.rows)} drawn)` : "";
  const pick = (which) => (
    <Select ariaLabel={which ? "The life up the chart" : "The life across the chart"} value={String(axes[which])}
            onChange={(v) => setAxes(which ? [axes[0], Number(v)] : [Number(v), axes[1]])}
            options={lives.map((l, k) => ({ value: String(k), label: l.column, disabled: k === axes[1 - which] }))} />
  );
  return (
    <PlotCard
      title={views.find((v) => v.value === view).title + part}
      controls={<>
        {views.length > 1 && <SegmentedControl size="sm" label="Chart" value={view} onChange={setWanted} options={views} />}
        {view === "pairs" && lives.length > 2 && <>{pick(0)}{pick(1)}</>}
      </>}
    >
      {view === "pairs" ? <PairsChart result={result} across={axes[0]} up={axes[1]} answer={answer} />
        : <JointCurve key={view} result={result} fails={view === "fail"} answer={answer} />}
    </PlotCard>
  );
}
