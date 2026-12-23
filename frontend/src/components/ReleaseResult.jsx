import Plot from "./Plot.jsx";
import { fitLine, optimumMarker, referenceShape } from "../plotTheme.js";
import { unitInText } from "./unitText.js";
import ResultSummary, { ResultDetails } from "./ui/ResultSummary.jsx";
import ColumnTip from "./ui/ColumnTip.jsx";
import { formatNumber, formatRange, formatWithUnit } from "../format.js";
import { formatCost, workspaceCurrency } from "../money.js";
import { releaseStats, releaseTable } from "../releaseResult.js";
import { otherReleases } from "../otherGrowth.js";

const BINDING = { cost: "the least expected cost", reliability: "the reliability target", life: "the end of use" };
const oneOf = (ut) => (ut ? ut.replace(/s$/, "") : "unit of time");

// The best release time's cost curve: the least cost marked, and where the testing so far ends.
export function ReleasePlot({ result, unit = "", name = null, height = null }) {
  const c = result.curve;
  const cur = workspaceCurrency();
  const u = unit ? ` (${unit})` : "";
  // Its label on the side away from the "Tested so far" line, which it crossed when the two were close.
  const left = result.data_end > result.time && result.time > 0.3 * Math.max(...c.t);
  const shapes = [referenceShape({ x: result.time, line: { dash: "dot" } })];
  if (result.data_end != null) shapes.push(referenceShape({ x: result.data_end }));
  return (
    <Plot {...(height ? {} : { fill: true })} download={`${name || "Repairable model"} — release cost`}
          csv={{ rows: () => [[`Testing time at release${u}`, `Expected total cost (${cur})`], ...c.t.map((t, i) => [t, c.cost[i]])] }}
          data={[
            fitLine({ x: c.t, y: c.cost, name: "Expected total cost" }),
            optimumMarker({ x: [result.time], y: [result.cost], name: "Release", text: [`${result.reached ? "Least cost" : "Release"} ${formatNumber(result.time)}`],
                            textposition: left ? "top left" : "top right" }),
          ]}
          layout={{
            ...(height ? { height } : {}),
            xaxis: { title: { text: `Testing time at release${u}` } },
            yaxis: { title: { text: `Expected total cost (${cur})` }, rangemode: "tozero" },
            shapes,
            annotations: result.data_end == null ? [] : [{
              x: result.data_end, xref: "x", y: 0, yref: "paper", yanchor: "bottom", xanchor: "right", showarrow: false,
              text: "Tested so far",
            }],
          }} />
  );
}

// Its figures: when to release, then releasing now against releasing at the least cost, then the details.
export function ReleaseFigures({ result, unit = "", actions = null }) {
  const ut = unit ? unitInText(String(unit).toLowerCase()) : "";
  const cur = workspaceCurrency();
  const money = (v) => (v == null ? "—" : formatCost(v, cur, { sig: 4 }));
  const range = result.ci
    ? `${formatRange(result.ci[0], result.ci[1])}${ut ? ` ${ut}` : ""}`
    : null;
  const table = releaseTable(result);
  const others = otherReleases(result);
  const cell = { time: (v) => formatWithUnit(v, ut), money, count: (v) => formatNumber(v),
    rate: (v) => (v == null ? "—" : `${formatNumber(v)} per ${oneOf(ut)}`) };
  return (
    <>
      <ResultSummary stats={releaseStats(result, { ut, money, range })} actions={actions} />
      {table && (
        <div className="maint-scroll">
          <table className="table table-compact table-numbers">
            <thead>
              <tr>
                <th><span className="sr-only">Figure</span></th>
                {table.heads.map((h) => <th key={h}>{h}</th>)}
              </tr>
            </thead>
            <tbody>
              {table.rows.map((row) => (
                <tr key={row.label}>
                  <th scope="row">{row.label}</th>
                  {row.values.map((v, i) => <td key={table.heads[i]}>{cell[row.as](v)}</td>)}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {others.length > 0 && (
        <div className="maint-scroll">
          <table className="table table-compact table-numbers">
            <thead>
              <tr><th>Other growth models <ColumnTip about="Other growth models">Fitted to the same data. AIC against this model&rsquo;s: lower fits better.</ColumnTip></th><th>AIC</th><th>Release at</th><th>Expected cost</th></tr>
            </thead>
            <tbody>
              {others.map((o) => (
                <tr key={o.id}><td>{o.name}</td><td>{o.aic}</td><td>{o.time == null ? "none" : cell.time(o.time)}</td><td>{money(o.cost)}</td></tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      <ResultDetails
        rows={[
          { label: "Set by", value: BINDING[result.binding] || result.binding },
          result.reached && { label: "Within 1% of the least cost", value: `${formatWithUnit(result.band[0], ut)} to ${formatWithUnit(result.band[1], ut)}` },
          result.binding !== "cost" && { label: "Cheapest time, without the target", value: formatWithUnit(result.cost_time, ut) },
          result.binding !== "cost" && { label: "Least cost, without the target", value: money(result.least_cost) },
          result.reliability_time != null && { label: "Reliability target met at", value: formatWithUnit(result.reliability_time, ut) },
          result.rate_at_release != null && { label: "Failure rate at release", value: `${formatNumber(result.rate_at_release)} per ${oneOf(ut)}` },
        ].filter(Boolean)}
      >
        <p className="text-muted sm mt-1 mb-0">{result.method}</p>
        <ul className="text-muted sm mb-0">
          {(result.assumptions || []).map((a) => <li key={a}>{a}</li>)}
        </ul>
      </ResultDetails>
    </>
  );
}

// A saved release time, on its own page, a shared page or in a report: the figures over the curve.
export default function ReleaseResult({ result, name = null }) {
  if (!result?.curve) return null;
  return (
    <div className="stack gap-3">
      <ReleaseFigures result={result} unit={result.unit} />
      <ReleasePlot result={result} unit={result.unit ? String(result.unit).toLowerCase() : ""} name={name} height={340} />
    </div>
  );
}
