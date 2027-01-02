// A competing-risks fit's "Life by mode" tab: each failure mode's own Weibull (the other modes' failures
// counted as still running), and the B10 if one mode were eliminated, charted against the life as now.
// Also the Data tab's table of each mode's parameters. The figures are the server's (competing_risks.py).
import { causeColor } from "./CompetingRisksPlot.jsx";
import Plot from "./Plot.jsx";
import Panel from "./Panel.jsx";
import { boundText } from "./panel.js";
import { unitInText } from "./unitText.js";
import { PlotCard, PlotPanel } from "./model/ModelLayouts.jsx";
import Swatch from "./ui/Swatch.jsx";
import { ANY_MODE, eliminatedRows, livesCsv, timeToChance } from "../competingRisks.js";
import { csvFileName } from "../csv.js";
import { formatNumber } from "../format.js";
import { levelPct } from "../levels.js";
import { paramLabel } from "../paramLabels.js";
import { DATA_INK, referenceShape } from "../plotTheme.js";

const cap = (s) => (s ? s.charAt(0).toUpperCase() + s.slice(1) : s);
const at = (v, unit) => `${formatNumber(v)}${unit ? ` ${unit}` : ""}`;
const unitOf = (result) => (result.unit ? unitInText(result.unit) : "");
const lowerBound = (r, unit) => (r.lower != null ? boundText({ lo: at(r.lower, unit), level: r.confidence ?? 0.9, side: "lower" }) : null);
const colorOf = (result, cause) => causeColor((result.causes || []).findIndex((k) => k.name === cause));

// B10 as a dot for the life now and with each mode gone, the longest first; the bar goes down to its
// 90% one-sided lower bound.
function EliminatedChart({ result, name }) {
  const unit = unitOf(result);
  const rows = eliminatedRows(result);
  const has = (r) => r.lower != null;
  const now = rows.find((r) => !r.cause);
  const trace = {
    type: "scatter", mode: "markers",
    x: rows.map((r) => r.b_life), y: rows.map((r) => r.label),
    marker: { color: rows.map((r) => (r.cause ? colorOf(result, r.cause) : DATA_INK)), size: 10, symbol: "square" },
    error_x: {
      type: "data", symmetric: false, color: DATA_INK, thickness: 1.5, width: 6,
      array: rows.map(() => 0), arrayminus: rows.map((r) => (has(r) ? r.b_life - r.lower : 0)),
    },
    customdata: rows.map((r) => (has(r) ? `at least ${at(r.lower, unit)}, ${levelPct(r.confidence ?? 0.9)} one-sided` : "no bound")),
    hovertemplate: `%{y}: B10 %{x:,.4~g}${unit ? ` ${unit}` : ""} (%{customdata})<extra></extra>`,
  };
  return (
    <Plot fill data={[trace]} download={`${name || "Failure modes"} — B10 with each mode eliminated`}
          csv={{ rows: () => livesCsv(result), filename: csvFileName(name || "Failure modes", "life by mode") }}
          layout={{
            showlegend: false, margin: { t: 8, r: 16, b: 46, l: 12 },
            // The life now, down the whole chart: how far each dot is past it is what fixing the mode gives.
            shapes: now ? [referenceShape({ x: now.b_life, line: { dash: "dot" } })] : [],
            xaxis: { title: { text: `B10${unit ? ` (${unit})` : ""}` }, rangemode: "tozero", nticks: 6 },
            yaxis: { type: "category", autorange: "reversed", automargin: true, showgrid: false, ticks: "" },
          }} />
  );
}

// Each mode's own Weibull: its B10 with the bound, its scale and shape under the name.
function OwnLivesCard({ result }) {
  const unit = unitOf(result);
  const rows = result.own_lives || [];
  const level = levelPct(rows.find((r) => r.confidence)?.confidence ?? 0.9);
  return (
    <Panel mode="inline" compact className="cr-modes" title="Each mode on its own"
           sub={`B10 as if it were the only mode, with its ${level} one-sided lower bound`}
           facts={rows.map((r) => ({
             key: r.cause,
             label: <>
               <Swatch color={colorOf(result, r.cause)} className="cr-name">{cap(r.cause)}</Swatch>
               <span className="cr-mode-sub text-muted xs">{formatNumber(r.failures)} failure{r.failures === 1 ? "" : "s"}</span>
               {(r.params || []).map((p) => (
                 <span className="cr-mode-sub text-muted xs" key={p.name}>
                   {paramLabel("weibull", p.name)} {p.name === "alpha" ? at(p.value, unit) : formatNumber(p.value)}
                   {p.ci?.[0] != null ? ` (${formatNumber(p.ci[0])} to ${formatNumber(p.ci[1])}, ${levelPct(0.9)} two-sided)` : ""}
                 </span>
               ))}
               {r.reason && <span className="cr-mode-sub text-muted xs">{r.reason}</span>}
             </>,
             value: r.b_life != null ? at(r.b_life, unit) : "—",
             bound: lowerBound(r, unit),
           }))}>
      <p className="text-muted sm mf-pad">
        A Weibull fitted to the mode&apos;s own failures, with the other modes&apos; failures counted as still running
        at the time they failed: the life if it were the only mode.
      </p>
    </Panel>
  );
}

// Life if one mode were eliminated (training out installation errors, say): a Weibull fitted to the
// other modes' failures, with that mode's failures counted as still running.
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
    <Panel mode="inline" compact className="cr-modes" title="If a mode were eliminated"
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
               bound: lowerBound(now, unit),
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
               bound: lowerBound(r, unit),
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

export function LivesTab({ result, name }) {
  return (
    <PlotPanel
      plot={(
        <PlotCard title="B10 now, and if one mode were eliminated">
          <EliminatedChart result={result} name={name} />
        </PlotCard>
      )}
      side={(
        <>
          <EliminatedCard result={result} />
          <OwnLivesCard result={result} />
        </>
      )}
      sideClassName="cr-side cr-side-wide"
    />
  );
}

// The Data tab: each mode's scale and shape with their 90% two-sided intervals.
export function OwnParamsCard({ result }) {
  const unit = unitOf(result);
  const rows = (result.own_lives || []).flatMap((r) => (r.params || []).map((p) => ({ ...p, cause: r.cause })));
  const missing = (result.own_lives || []).filter((r) => r.reason);
  return (
    <Panel mode="inline" compact className="mf-flex-none" title="Each mode's own Weibull"
           sub="the other modes' failures counted as still running">
      <div className="cr-table-wrap">
        <table className="table table-compact table-numbers">
          <thead><tr><th>Mode</th><th className="lbl">Parameter</th><th>Value</th><th>{levelPct(0.9)} interval (two-sided)</th></tr></thead>
          <tbody>
            {rows.map((p) => (
              <tr key={`${p.cause}|${p.name}`}>
                <td>{cap(p.cause)}</td>
                <td className="lbl">{paramLabel("weibull", p.name, unit)}</td>
                <td>{formatNumber(p.value)}</td>
                <td>{p.ci?.[0] != null ? `${formatNumber(p.ci[0])}–${formatNumber(p.ci[1])}` : "—"}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {missing.map((r) => <p className="text-muted sm mf-pad" key={r.cause}>{cap(r.cause)}: {r.reason}</p>)}
      <p className="text-muted sm mf-pad">The curves themselves assume no distribution.</p>
    </Panel>
  );
}
