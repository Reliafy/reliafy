import Plot from "./Plot.jsx";
import Panel from "./Panel.jsx";
import ScrollCue from "./ui/ScrollCue.jsx";
import ColumnTip from "./ui/ColumnTip.jsx";
import { ACCENT, BAND_FILL, MUTED, bandPair, dataPoints, fitLine, legendBg, referenceShape, withAlpha } from "../plotTheme.js";
import { formatDecimals, formatNumber, formatPercentDecimals } from "../format.js";
import { ciPct } from "../levels.js";
import { csvFileName } from "../csv.js";
import { blockAxis, trialsCsvRows, trialsModels, trialsRows } from "../trialsResults.js";

// Success or failure trials, block by block (a version of the design, a lot): the reliability seen in each, the
// growth model's with its range, and both carried on over the next blocks the size of the last one.
const share = (v) => formatPercentDecimals(v, { decimals: 1 });
const NAMED = 12; // past this many blocks the axis names every few

export function TrialsPlot({ r, name }) {
  const rows = trialsRows(r);
  const n = rows.filter((b) => !b.ahead).length;
  const x = rows.map((_, i) => i + 1);
  const level = ciPct(r);
  const ranged = rows.every((b) => b.ci);
  const others = trialsModels(r).filter((m) => !m.own && m.fitted.length);
  const own = r.model?.name?.replace(/ \(NHPP\)$/, "") || "Fitted";
  const hover = (what) => rows.map((b) => `${b.name}: ${what(b)}`);
  const traces = [
    ...(ranged ? bandPair(x, rows.map((b) => b.ci[0]), rows.map((b) => b.ci[1]), { name: `${level} range`, fillcolor: BAND_FILL }) : []),
    // The other models: thin and grey, one name between them; the table under the chart has each one's figures.
    ...others.map((m, k) => fitLine({ x, y: m.fitted, name: "The other models", legendgroup: "others", showlegend: k === 0,
      hovertemplate: `${m.name} %{y:.1%}<extra></extra>`, line: { color: withAlpha(MUTED, 0.55), width: 1.25, dash: "dot" } })),
    fitLine({ x: x.slice(0, n), y: rows.slice(0, n).map((b) => b.fitted), name: own, mode: "lines+markers", marker: { color: ACCENT, size: 5 },
      text: hover((b) => `${share(b.fitted)} fitted`), hovertemplate: "%{text}<extra></extra>" }),
    fitLine({ x: x.slice(n - 1), y: rows.slice(n - 1).map((b) => b.fitted), name: "If the trend carries on", mode: "lines+markers",
      marker: { color: ACCENT, size: 5 }, line: { color: ACCENT, dash: "dash" }, showlegend: false,
      text: hover((b) => `${share(b.fitted)} if the trend carries on`).slice(n - 1), hovertemplate: "%{text}<extra></extra>" }),
    dataPoints({ x: x.slice(0, n), y: rows.slice(0, n).map((b) => b.observed), name: "Seen in the trials", marker: { size: 9 },
      text: hover((b) => `${formatNumber(b.trials - b.failures)} of ${formatNumber(b.trials)} worked, ${share(b.observed)}`), hovertemplate: "%{text}<extra></extra>" }),
  ];
  const every = Math.max(1, Math.ceil(rows.length / NAMED));
  const lowest = Math.min(...rows.flatMap((b) => [b.fitted, b.observed ?? 1, b.ci?.[0] ?? 1]), ...others.flatMap((m) => m.fitted));
  const title = name || "Success or failure trials";
  const axis = blockAxis(rows);
  return (
    <Plot fill data={traces} download={`${title} — reliability by block`}
          csv={{ rows: () => trialsCsvRows(r), filename: csvFileName(title, "reliability by block") }}
          layout={{
            margin: { t: 8, r: 12, b: 44 },
            legend: { orientation: "v", x: 0.985, xanchor: "right", y: 0.03, yanchor: "bottom", bgcolor: legendBg() },
            xaxis: { title: { text: axis.title }, range: [0.5, rows.length + 0.5], zeroline: false,
              tickvals: x.filter((v) => (v - 1) % every === 0), ticktext: axis.ticks.filter((_, i) => i % every === 0) },
            yaxis: { title: { text: "Reliability, each trial" }, tickformat: ".0%", range: [Math.max(0, Math.floor(lowest * 10) / 10 - 0.05), 1.02] },
            shapes: [referenceShape({ x: n + 0.5 })],
            annotations: [{ x: n + 0.5, y: 1, yref: "paper", yanchor: "top", xanchor: "right", xshift: -4, text: "End of the data", showarrow: false }],
          }} />
  );
}

// Every block's figures, then the next ones.
export function TrialsTable({ r }) {
  const rows = trialsRows(r);
  if (!rows.length) return null;
  const first = rows.findIndex((b) => b.ahead);
  return (
    <Panel mode="inline" compact className="mf-flex-none rec-trials-blocks" title="Reliability by block">
      <ScrollCue>
        <table className="table table-numbers table-compact">
          <thead>
            <tr>
              <th>Block</th><th>Failed</th><th>Seen</th><th>Fitted</th>
              <th>{ciPct(r)} range</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((b, i) => [
              i === first && (
                <tr key="ahead"><th colSpan={5} scope="colgroup" className="text-muted">Next blocks of {formatNumber(rows[first].trials)}, if the trend carries on</th></tr>
              ),
              <tr key={b.block}>
                <td>{b.name}</td>
                <td>{b.ahead ? "—" : `${formatNumber(b.failures)} of ${formatNumber(b.trials)}`}</td>
                <td>{b.ahead ? "—" : share(b.observed)}</td>
                <td><b>{share(b.fitted)}</b></td>
                <td>{b.ci ? `${share(b.ci[0])}–${share(b.ci[1])}` : "—"}</td>
              </tr>,
            ])}
          </tbody>
        </table>
      </ScrollCue>
      <p className="text-muted xs mf-pad">
        Fitted: 1 less the failures the model expects in the block, over its trials. The range is two-sided, on that: the middle
        of 2,000 draws of the fit’s parameters.
      </p>
    </Panel>
  );
}

// The growth models on the same trials side by side: two an AIC point apart can carry on very differently.
export function TrialsModels({ r }) {
  const rows = trialsModels(r);
  if (!rows.length) return null;
  const blocks = trialsRows(r);
  const from = blocks.filter((b) => !b.ahead).length - 1;
  const axis = blockAxis(blocks);
  return (
    <Panel mode="inline" compact className="mf-flex-none rec-trials-models" title="Growth models on this data"
           sub={`reliability in each block from the last, ${blocks[from].name}`}>
      <ScrollCue>
        <table className="table table-numbers table-compact">
          <thead>
            <tr>
              <th>Model</th>
              <th>AIC <ColumnTip about="AIC">How well each fits, for its number of parameters: lower fits better. Models under 2 apart fit about equally well, so the data can’t choose between them.</ColumnTip></th>
              {blocks.slice(from).map((b, k) => <th key={b.block} aria-label={b.name}>{axis.ticks[from + k]}</th>)}
            </tr>
          </thead>
          <tbody>
            {rows.map((m) => (
              <tr key={m.id} className={m.own ? "is-selected" : undefined}>
                <td>{m.id === "hpp" ? "Constant rate" : m.name}{m.own && <span className="text-muted xs"> · this model</span>}</td>
                <td>{m.aic == null ? "—" : formatDecimals(m.aic, { min: 1, max: 1 })}</td>
                {m.reason ? <td colSpan={blocks.length - from} className="text-muted xs">{m.reason}</td>
                  : m.fitted.slice(from).map((v, k) => <td key={k}>{share(v)}</td>)}
              </tr>
            ))}
          </tbody>
        </table>
      </ScrollCue>
      <p className="text-muted xs mf-pad">
        None of these models has a limit below 100%: where failures come slower, each carries on towards it.
      </p>
    </Panel>
  );
}
