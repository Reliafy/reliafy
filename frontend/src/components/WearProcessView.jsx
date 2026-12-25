import { useState } from "react";
import { Link } from "react-router-dom";
import Plot from "./Plot.jsx";
import { COLORWAY, DATA_INK, bandPair, dataPoints, fitLine, referenceShape, lineDash, seriesSymbol } from "../plotTheme.js";
import { unitInText } from "./unitText.js";
import { formatBound, formatCount, formatNumber, formatPlain } from "../format.js";
import { LEVEL, levelPct } from "../levels.js";
import { wearBlockRows } from "../paramLabels.js";
import { ModelTabs } from "./model/ModelFrame.jsx";
import { PlotCard, PlotPanel, ScrollCard, TablePanel } from "./model/ModelLayouts.jsx";
import Panel from "./Panel.jsx";
import { leftOutWords, processBLife, processLabel, thresholdText } from "../degradationFrame.js";

// A wear process saved on the Degradation page (gamma: wear only grows; Wiener: it can dip), in
// the model frame's tabs:
//   Wear          each item's readings, the mean wear line and the limit, beside the two
//                 parameters with their 90% two-sided intervals and the mean wear rate
//   Time to limit when items first reach the limit: reliability with its 90% two-sided band,
//                 B50, B10 and B1 (B10 and B1 with 90% one-sided lower bounds) and the mean life
//   Data          what it was fitted to, the fit statistics and the RBD wear block it is
// Its results come from backend/wear_process.py.

const TABS = [
  { id: "wear", label: "Wear" },
  { id: "life", label: "Time to limit" },
  { id: "data", label: "Data" },
];
const ALIASES = { paths: "wear", chars: "life", calc: "life", diag: "data" };

const SYMBOL = { alpha: "α", beta: "β", mu: "μ", sigma: "σ" };
const itemColour = (n) => (i) => (n <= COLORWAY.length ? COLORWAY[i] : DATA_INK);
const pctLevel = (level) => levelPct(level || LEVEL);
// A small rate in full to 4 significant figures ("0.0007884"), never in e-notation.
const rateText = (v) => formatPlain(v, { sig: 4 });

function resolve(wanted) {
  const w = String(wanted || "").toLowerCase();
  const id = ALIASES[w] || w;
  return TABS.some((t) => t.id === id) ? id : "wear";
}

// The two parameters, each with its two-sided range, and the mean wear rate: the Panel's key facts.
function paramFacts(r) {
  const mUnit = r.measurement_unit ? ` ${r.measurement_unit}` : "";
  const per = r.unit ? ` per ${unitInText(r.unit).replace(/s$/, "")}` : "";
  return [
    ...(r.params || []).map((p) => ({
      key: p.name, label: `${p.words} (${SYMBOL[p.name] || p.name})`, value: formatNumber(p.value, { sig: 4 }),
      bound: p.ci ? formatBound(null, { lower: p.ci[0], upper: p.ci[1] }, { level: p.level || LEVEL }) || null : null,
      title: p.words,
    })),
    { key: "rate", label: "Mean wear rate", value: `${rateText(r.mean_rate)}${mUnit}${per}` },
  ];
}

function WearTab({ r, name }) {
  const units = r.units || [];
  const colour = itemColour(units.length);
  const named = units.length <= COLORWAY.length; // few enough to tell apart: named in the legend
  const data = units.map((u, i) => dataPoints({
    x: u.scatter.x, y: u.scatter.y, name: u.id, mode: "lines+markers",
    line: { color: colour(i), width: 1, dash: named ? lineDash(i) : "solid" },
    marker: { color: colour(i), size: named ? 7 : 5, symbol: named ? seriesSymbol(i) : "circle" },
    hovertemplate: `${u.id}<br>%{x}, %{y}<extra></extra>`,
  }));
  if (r.mean_path) data.push(fitLine({ x: r.mean_path.x, y: r.mean_path.y, name: "Mean wear" }));
  const tUnit = r.unit ? ` (${unitInText(r.unit)})` : "";
  const layout = {
    showlegend: named,
    ...(named ? {} : { margin: { t: 16 } }),
    xaxis: { title: { text: `Time${tUnit}` } },
    yaxis: { title: { text: r.measurement_unit ? `Reading (${r.measurement_unit})` : "Reading" } },
    shapes: [referenceShape({ y: r.threshold })],
    annotations: [{ xref: "paper", x: 1, y: r.threshold, xanchor: "right", yanchor: "bottom",
                    text: `Limit ${formatNumber(r.threshold)}${r.measurement_unit ? ` ${r.measurement_unit}` : ""}`,
                    showarrow: false }],
  };
  return (
    <PlotPanel
      plot={<PlotCard><Plot fill data={data} layout={layout} download={`${name || "Model"} — wear`} /></PlotCard>}
      side={(
        <Panel mode="inline" compact className="mf-flex-none" title={processLabel(r)} facts={paramFacts(r)}>
          <p className="text-muted sm mf-pad">
            {r.process === "wiener"
              ? "The wear drifts up at a steady average rate with random ups and downs."
              : "The wear only grows, in random steps that add up over time."}{" "}
            Every item shares these two numbers, read off the {formatCount(r.n_increments)} steps between
            readings of {formatCount(r.n_units)} items.
          </p>
          <p className="text-muted sm mf-pad">
            Use it in a block diagram: a wear block’s <b>From a saved model</b> takes it, and follows it if it is
            refitted.
          </p>
        </Panel>
      )}
    />
  );
}

function LifeTab({ r, name }) {
  const life = r.life || {};
  const c = life.curves || {};
  const data = [];
  if (c.lower && c.upper) data.push(...bandPair(c.x, c.lower, c.upper, { name: "Confidence band" }));
  data.push(fitLine({ x: c.x, y: c.sf, name: "Reliability" }));
  const tUnit = r.unit ? ` (${unitInText(r.unit)})` : "";
  const layout = {
    showlegend: false,
    margin: { t: 16 },
    xaxis: { title: { text: `Time${tUnit}` } },
    yaxis: { title: { text: "Reliability (not yet at the limit)" }, range: [0, 1.02] },
  };
  const u = r.unit ? ` ${unitInText(r.unit)}` : "";
  const b10 = processBLife(r, 0.1);
  return (
    <PlotPanel
      plot={<PlotCard><Plot fill data={data} layout={layout} download={`${name || "Model"} — time to limit`} /></PlotCard>}
      side={(
        <Panel mode="inline" compact className="mf-flex-none" title={`Time to reach ${thresholdText(r)}`}>
          {b10?.value != null && (
            <p className="text-muted sm mf-pad">
              10% of items reach the limit by <b>{formatNumber(b10.value)}{u}</b>
              {b10.lower != null && <> (we’re {pctLevel(b10.level)} sure it’s at least {formatNumber(b10.lower)}{u})</>}.
            </p>
          )}
          <table className="table table-compact">
            <thead><tr><th>Life</th><th className="mf-num">Estimate{u ? ` (${u.trim()})` : ""}</th><th className="mf-num">Lower bound</th></tr></thead>
            <tbody>
              {(life.b_lives || []).map((b) => (
                <tr key={b.p}>
                  <td>B{formatNumber(b.p * 100)}</td>
                  <td className="mf-num">{formatNumber(b.value)}</td>
                  <td className="mf-num">{b.lower != null ? formatNumber(b.lower) : "—"}</td>
                </tr>
              ))}
              {life.mean != null && <tr><td>Mean life</td><td className="mf-num">{formatNumber(life.mean)}</td><td className="mf-num">—</td></tr>}
            </tbody>
          </table>
          <p className="text-muted sm mf-pad">
            B10 is when 10% have reached the limit. Lower bounds are {pctLevel(b10?.level)} one-sided: the life we’re
            that sure is at least as long. The band on the curve is {pctLevel(c.level)} two-sided.
          </p>
        </Panel>
      )}
    />
  );
}

function DataTab({ r, datasetId }) {
  const block = r.wear_block || {};
  const rows = [
    ["Items", formatCount(r.n_units)],
    ["Readings", formatCount(r.n_measurements)],
    ...(r.left_out?.length ? [["Readings left out", `${formatCount(r.left_out.length)}: ${leftOutWords(r)}`]] : []),
    ["Steps between readings", formatCount(r.n_increments)],
    ["Limit", thresholdText(r)],
    ["A new part’s reading", r.y0_given ? `${formatNumber(r.y0)}${r.measurement_unit ? ` ${r.measurement_unit}` : ""}, at time 0`
      : `estimated: ${formatNumber(r.y0)}${r.measurement_unit ? ` ${r.measurement_unit}` : ""}`],
    ...(r.falling ? [["Direction", "falls to the limit: fitted as wear lost"]] : []),
    ...(r.gof || []).map((g) => [g.label, formatNumber(g.value, { sig: 6 })]),
  ];
  return (
    <TablePanel
      main={
        <ScrollCard title="What it was fitted to">
          <table className="table table-compact table-numbers">
            <tbody>{rows.map(([k, v]) => <tr key={k}><td>{k}</td><td className="mf-num">{v}</td></tr>)}</tbody>
          </table>
          {datasetId && <p className="text-muted sm mt-2 mf-pad"><Link to={`/data/${datasetId}`}>Open the readings</Link></p>}
        </ScrollCard>
      }
      side={
        <ScrollCard title="As a block diagram’s wear block">
          <table className="table table-compact table-numbers">
            <tbody>
              {wearBlockRows(block, (v) => formatNumber(v, { sig: 6 })).map(({ key, label, value }) => (
                <tr key={key}><td>{label}</td><td className="mf-num">{value}</td></tr>
              ))}
            </tbody>
          </table>
        </ScrollCard>
      }
    />
  );
}

export default function WearProcessView({ results, name = null, datasetId = null, tab: wanted = undefined, onTab = null }) {
  const r = results || {};
  const [own, setOwn] = useState(() => resolve(wanted));
  const tab = resolve(wanted !== undefined && onTab ? wanted : own);
  const setTab = (id) => { setOwn(id); onTab?.(id); };
  let body = null;
  if (tab === "wear") body = <WearTab r={r} name={name} />;
  else if (tab === "life") body = <LifeTab r={r} name={name} />;
  else body = <DataTab r={r} datasetId={datasetId} />;
  return <ModelTabs tabs={TABS} value={tab} onChange={setTab}>{body}</ModelTabs>;
}
