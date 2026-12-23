import Plot from "./Plot.jsx";
import { ACCENT, BAND_FILL, INK, bandPair, fitLine, legendBg, optimumMarker, referenceShape } from "../plotTheme.js";
import { formatWithUnit } from "../format.js";
import { levelPct } from "../levels.js";
import { csvFileName } from "../csv.js";
import { chartTop, targetCsvRows, targetText, targetValue, targetWords } from "../mtbfTarget.js";

// The MTBF against test time (a growth curve): the model's line and range, the target it is after and where it gets
// there, where the data or the plan ends, and another model's line beside it. On success or failure trials the
// figure is the reliability of a trial. ``res``: what recurrentMtbfTarget answers, or a plan's own (growthPlan.js).
export default function MtbfPlot({ res, unit = "", name = "This model", other = null, otherName = null, height = null }) {
  const w = targetWords(unit);
  const c = res.curve;
  const y = (list) => (list || []).map((m) => targetValue(unit, m));
  const { reach, end } = res;
  const reached = reach?.at != null;
  const traces = [
    ...(c.lower ? bandPair(c.t, y(c.lower), y(c.upper), { name: `${levelPct(res.level)} range`, fillcolor: BAND_FILL }) : []),
    other && fitLine({ x: other.curve.t, y: y(other.curve.mtbf), name: otherName || "The other model", line: { color: INK, dash: "dash", width: 1.5 } }),
    fitLine({ x: c.t, y: y(c.mtbf), name, line: { color: ACCENT, width: 2 } }),
    reached && optimumMarker({ x: [reach.at], y: [targetValue(unit, reach.target)], name: "Target", showlegend: false,
      text: [`${targetText(unit, reach.target, { sig: 6 })} at ${formatWithUnit(reach.at, w.unit)}`],
      textposition: reach.at > 0.55 * c.t[c.t.length - 1] ? "top left" : "top right" }),
  ].filter(Boolean);
  const shapes = [
    reach && referenceShape({ y: targetValue(unit, reach.target), line: { dash: "dot" } }),
    end != null && referenceShape({ x: end }),
  ].filter(Boolean);
  // Its label on the side with room: near the axis it would sit over the scale's figures.
  const endLeft = end != null && end < 0.3 * c.t[c.t.length - 1];
  const values = c.mtbf.map((m) => targetValue(unit, m)).filter(Number.isFinite);
  return (
    <Plot {...(height ? {} : { fill: true })} data={traces} download={`${name} — ${w.figure} against ${w.trials ? "trials" : "time"}`}
          csv={{ rows: () => targetCsvRows(res, unit, { name, other, otherName }), filename: csvFileName(name, w.short) }}
          layout={{
            ...(height ? { height } : {}),
            showlegend: true,
            legend: { orientation: "v", x: 0.985, xanchor: "right", y: 0.03, yanchor: "bottom", bgcolor: legendBg() },
            xaxis: { title: { text: w.axis }, rangemode: "tozero" },
            yaxis: { title: { text: w.trials ? w.figure : `MTBF${w.unit ? ` (${w.unit})` : ""}` },
              ...(w.trials ? { tickformat: ".0%" } : {}),
              range: [w.trials ? Math.max(0, Math.floor(Math.min(...values) * 10) / 10) : 0, chartTop(res, unit, other)] },
            shapes,
            annotations: end == null ? [] : [{ x: end, y: 1, yref: "paper", yanchor: "top", xanchor: endLeft ? "left" : "right", xshift: endLeft ? 4 : -4, showarrow: false,
              text: res.fitted ? "End of the data" : "End of the plan" }],
          }} />
  );
}
