// A finished demonstration test read back: the reliability (or MTBF) it shows at the confidence, the best
// estimate, and with a target the confidence in it, then what it shows at every other confidence. Used by the
// live tool, a saved analysis and the public link, through DemoTestResult.
import Plot from "./Plot.jsx";
import ResultSummary, { ResultDetails } from "./ui/ResultSummary.jsx";
import { CardHeader } from "./ui/Card.jsx";
import { formatNumber, formatPercentDecimals, formatWithUnit, roundSigToward } from "../format.js";
import { unitInText } from "./unitText.js";
import { fitLine, optimumMarker, referenceShape } from "../plotTheme.js";
import { bLabel } from "../requirement.js";
import { finishedTiles, moreNeeded, shownText, targetText } from "../finishedTest.js";

// The table's rows: a few round confidences and the one asked for (the chart draws them all).
const TABLE = [0.5, 0.6, 0.7, 0.8, 0.9, 0.95, 0.99];

export default function FinishedTestResult({ result, actions = null }) {
  const unit = result.unit ? unitInText(result.unit) : "";
  const mtbf = result.method === "mtbf";
  const levels = result.levels || { confidence: [], shown: [] };
  const target = mtbf ? result.mtbf : result.reliability;
  const y = (v) => (mtbf ? v : v * 100);
  const shown = mtbf ? result.demonstrated_mtbf : result.demonstrated_reliability;
  const what = mtbf ? `MTBF shown${unit ? ` (${unit})` : ""}` : "Reliability shown (%)";
  const traces = [
    fitLine({
      name: what, showlegend: false, x: levels.confidence.map((c) => c * 100), y: levels.shown.map(y),
      hovertemplate: `At %{x:.4~g}% confidence: %{y:,.4~g}<extra></extra>`,
    }),
    optimumMarker({
      name: "At your confidence", x: [result.confidence * 100], y: [y(shown)], marker: { size: 12 }, textposition: "bottom left",
      hovertemplate: `At %{x:.4~g}% confidence: %{y:,.4~g}<extra></extra>`,
    }),
  ];
  const layout = {
    height: 320,
    showlegend: false,
    xaxis: { title: { text: "Confidence (%)" } },
    yaxis: { title: { text: what } },
    shapes: target != null ? [referenceShape({ y: y(target) })] : [],
    annotations: target != null
      ? [{ text: "Target", x: 1, xref: "paper", xanchor: "right", y: y(target), yanchor: "bottom", showarrow: false }] : [],
  };
  const more = moreNeeded(result);
  const over = result.mission_time != null ? ` over ${formatWithUnit(result.mission_time, unit)}` : "";
  const rows = [
    !mtbf && { label: "Units tested", value: formatNumber(result.units, { sig: 7 }) },
    result.test_time_per_unit != null && { label: "Time each", value: formatWithUnit(result.test_time_per_unit, unit) },
    mtbf && { label: "Total test time", value: formatWithUnit(result.total_test_time, unit, { sig: 7 }) },
    { label: "Failures", value: String(result.failures) },
    !mtbf && result.test_multiple !== 1 && { label: "Weibull shape β, assumed", value: formatNumber(result.shape) },
    result.b_life != null && { label: "Requirement", value: `${bLabel(result.b_life)} ≥ ${formatWithUnit(result.mission_time, unit)}` },
  ].filter(Boolean);
  return (
    <>
      <ResultSummary stats={finishedTiles(result)}>
        {target != null ? `Target: ${targetText(result)}${mtbf ? "" : over}.` : !mtbf && over ? `Reliability${over}.` : null}
        {more && <> {more.label}: <b>{more.value}</b>.</>}
      </ResultSummary>
      {actions && <div className="rs-actions">{actions}</div>}
      <Plot data={traces} layout={layout} download={`Finished test — ${mtbf ? "MTBF" : "reliability"} shown at each confidence`} />
      <ResultDetails rows={rows}>
        <CardHeader level={3} spaced title="At other confidences" />
        <div className="demo-table-wrap mt-4">
          <table className="table table-numbers">
            <thead><tr><th>Confidence (one-sided)</th><th>{mtbf ? "MTBF shown" : "Reliability shown"}</th></tr></thead>
            <tbody>
              {levels.confidence.map((c, i) => (TABLE.includes(c) || c === result.confidence) && (
                <tr key={c} className={c === result.confidence ? "is-selected" : undefined}>
                  <td>{formatPercentDecimals(c, { decimals: 4, trim: true })}</td>
                  <td>{mtbf ? `≥ ${formatWithUnit(roundSigToward(levels.shown[i], 3, "down"), unit)}` : shownText(levels.shown[i])}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <CardHeader level={3} spaced title="Assumptions" />
        <ul className="demo-assumptions text-muted">
          {(result.assumptions || []).map((a) => <li key={a}>{a}</li>)}
        </ul>
      </ResultDetails>
    </>
  );
}
