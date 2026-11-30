import { useState } from "react";
import { Link } from "react-router-dom";
import Plot from "./Plot.jsx";
import { COLORWAY, DATA_INK, bandPair, dataPoints, fitLine, referenceShape } from "../plotTheme.js";
import { unitInText } from "./unitText.js";
import { formatNumber } from "../format.js";
import { ModelTabs } from "./model/ModelFrame.jsx";
import { PlotCard, PlotPanel, ScrollCard } from "./model/ModelLayouts.jsx";
import { processBLife, processLabel, thresholdText } from "../degradationFrame.js";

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
const pctLevel = (level) => `${Math.round((level || 0.9) * 100)}%`;
// A small rate in full to 4 significant figures ("0.0007884"), never in e-notation.
const rateText = (v) => (Number.isFinite(Number(v))
  ? Number(Number(v).toPrecision(4)).toLocaleString("en-GB", { maximumSignificantDigits: 4 }) : "—");

function resolve(wanted) {
  const w = String(wanted || "").toLowerCase();
  const id = ALIASES[w] || w;
  return TABS.some((t) => t.id === id) ? id : "wear";
}

function ParamRows({ r }) {
  const mUnit = r.measurement_unit ? ` ${r.measurement_unit}` : "";
  const per = r.unit ? ` per ${unitInText(r.unit).replace(/s$/, "")}` : "";
  return (
    <>
      {(r.params || []).map((p) => (
        <div className="gofr" key={p.name} title={p.words}>
          <span className="gk">{p.words} ({SYMBOL[p.name] || p.name})</span>
          <span className="gv">
            {formatNumber(p.value, { sig: 4 })}
            {p.ci && <span className="gof-sub"> {formatNumber(p.ci[0], { sig: 3 })}–{formatNumber(p.ci[1], { sig: 3 })}</span>}
          </span>
        </div>
      ))}
      <div className="gofr">
        <span className="gk">Mean wear rate</span>
        <span className="gv">{rateText(r.mean_rate)}{mUnit}{per}</span>
      </div>
    </>
  );
}

function WearTab({ r, name }) {
  const units = r.units || [];
  const colour = itemColour(units.length);
  const data = units.map((u, i) => dataPoints({
    x: u.scatter.x, y: u.scatter.y, name: u.id, mode: "lines+markers",
    line: { color: colour(i), width: 1 }, marker: { color: colour(i), size: 5 },
    hovertemplate: `${u.id}<br>%{x}, %{y}<extra></extra>`,
  }));
  if (r.mean_path) data.push(fitLine({ x: r.mean_path.x, y: r.mean_path.y, name: "Mean wear" }));
  const tUnit = r.unit ? ` (${unitInText(r.unit)})` : "";
  const layout = {
    showlegend: false,
    margin: { t: 16 },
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
        <section className="gof-card mf-flex-none" aria-labelledby="wp-params-h">
          <div className="gofh life-card-head"><h3 className="mf-card-title" id="wp-params-h">{processLabel(r)}</h3></div>
          <p className="mf-note">
            {r.process === "wiener"
              ? "The wear drifts up at a steady average rate with random ups and downs."
              : "The wear only grows, in random steps that add up over time."}{" "}
            Every item shares these two numbers, read off the {formatNumber(r.n_increments)} steps between
            readings of {formatNumber(r.n_units)} items.
          </p>
          <ParamRows r={r} />
          <p className="mf-note">Ranges are {pctLevel(r.params?.[0]?.level)} two-sided.</p>
          <p className="mf-note">
            Use it in a block diagram: a wear block’s <b>From a saved model</b> takes it, and follows it if it is
            refitted.
          </p>
        </section>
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
        <section className="gof-card mf-flex-none" aria-labelledby="wp-life-h">
          <div className="gofh life-card-head"><h3 className="mf-card-title" id="wp-life-h">Time to reach {thresholdText(r)}</h3></div>
          {b10?.value != null && (
            <p className="mf-note">
              10% of items reach the limit by <b>{formatNumber(b10.value)}{u}</b>
              {b10.lower != null && <> (we’re {pctLevel(b10.level)} sure it’s at least {formatNumber(b10.lower)}{u})</>}.
            </p>
          )}
          <table className="mini-table">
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
          <p className="mf-note">
            B10 is when 10% have reached the limit. Lower bounds are {pctLevel(b10?.level)} one-sided: the life we’re
            that sure is at least as long. The band on the curve is {pctLevel(c.level)} two-sided.
          </p>
        </section>
      )}
    />
  );
}

function DataTab({ r, datasetId }) {
  const block = r.wear_block || {};
  const rows = [
    ["Items", formatNumber(r.n_units)],
    ["Readings", formatNumber(r.n_measurements)],
    ["Steps between readings", formatNumber(r.n_increments)],
    ["Limit", thresholdText(r)],
    ["A new part’s reading", r.y0_given ? `${formatNumber(r.y0)}${r.measurement_unit ? ` ${r.measurement_unit}` : ""}, at time 0`
      : `estimated: ${formatNumber(r.y0)}${r.measurement_unit ? ` ${r.measurement_unit}` : ""}`],
    ...(r.falling ? [["Direction", "falls to the limit: fitted as wear lost"]] : []),
    ...(r.gof || []).map((g) => [g.label, formatNumber(g.value, { sig: 6 })]),
  ];
  return (
    <ScrollCard title="What it was fitted to">
      <table className="mini-table">
        <tbody>{rows.map(([k, v]) => <tr key={k}><td>{k}</td><td className="mf-num">{v}</td></tr>)}</tbody>
      </table>
      <h3 className="mf-card-title mt-3">As a block diagram’s wear block</h3>
      <table className="mini-table">
        <tbody>
          {Object.entries(block).filter(([k]) => k !== "kind").map(([k, v]) => (
            <tr key={k}><td>{k}</td><td className="mf-num">{typeof v === "number" ? formatNumber(v, { sig: 6 }) : String(v)}</td></tr>
          ))}
        </tbody>
      </table>
      {datasetId && <p className="mf-note mt-2"><Link to={`/data/${datasetId}`}>Open the readings</Link></p>}
    </ScrollCard>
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
