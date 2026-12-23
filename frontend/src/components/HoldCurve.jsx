import Plot from "./Plot.jsx";
import { ACCENT, INK, optimumMarker, referenceShape } from "../plotTheme.js";
import { enoughText, holdCurve } from "../forecastLines.js";
import { levelText } from "../sparesPlan.js";

// The chance of not running out, for each number held: what one more or one fewer buys, beside the
// Spares forecast's figures for one part (the stock it says to hold is the marked point).
export default function HoldCurve({ part, level, length }) {
  const { x, y, hold, enough } = holdCurve(part?.cdf, level);
  if (x.length < 2) return null;
  return (
    <figure className="m-0">
      <div className="ds-section-h mt-3">Chance of enough, by how many you hold</div>
      <Plot
        label={`The chance of enough over ${length} for each number held: ${hold} held gives ${enoughText(enough, level)}`}
        download="Chance of enough by stock held"
        data={[
          { type: "scatter", mode: x.length <= 40 ? "lines+markers" : "lines", x, y, line: { color: ACCENT, width: 2 }, marker: { color: ACCENT, size: 6 },
            customdata: x.map((k, i) => `${k} held: ${enoughText(y[i], level)} chance of enough`), hovertemplate: "%{customdata}<extra></extra>" },
          optimumMarker({ x: [hold], y: [enough], text: [`Hold ${hold}: ${enoughText(enough, level)}`], textposition: "bottom right", textfont: { color: INK, size: 12 }, hoverinfo: "skip" }),
        ]}
        layout={{
          height: 220, showlegend: false, margin: { l: 44, r: 16, t: 8, b: 40 },
          shapes: [referenceShape({ y: level })],
          annotations: [{ xref: "paper", x: 0, xanchor: "left", y: level, yanchor: "bottom", text: `${levelText(level)} service level`, showarrow: false, font: { color: INK, size: 12 } }],
          xaxis: { title: { text: "Held" }, tickformat: ",d", nticks: 8 }, yaxis: { tickformat: ".0%", range: [0, 1.08], nticks: 6 },
        }}
      />
    </figure>
  );
}
