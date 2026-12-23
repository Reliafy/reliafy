import Plot from "./Plot.jsx";
import { ACCENT, DATA_INK, INK, MUTED } from "../plotTheme.js";

// A constant rate with a prior: the prior's rate, the data's own and the two together on one scale, each with its 90%
// interval (constantRate.js ratesTogether). A flat hazard line for each said nothing of how sure either is.
export default function PriorRateChart({ rates, download }) {
  const { label, rows } = rates;
  const colours = rows.map((r, i) => (i === rows.length - 1 ? ACCENT : r.name === "The data alone" ? INK : MUTED));
  return (
    <Plot download={download} data={[{
      type: "scatter", mode: "markers+text", x: rows.map((r) => r.value), y: rows.map((r) => r.name), cliponaxis: false,
      marker: { color: colours, size: 11, symbol: "circle" },
      error_x: { type: "data", symmetric: false, color: DATA_INK, thickness: 1.5, width: 6,
        array: rows.map((r) => r.upper - r.value), arrayminus: rows.map((r) => r.value - r.lower) },
      text: rows.map((r) => r.text), textposition: "top center",
      hovertemplate: "%{y}: %{text}<extra></extra>",
    }]} layout={{
      height: 90 + 60 * rows.length, showlegend: false, margin: { l: 10, r: 20, t: 10, b: 44 },
      xaxis: { title: { text: `${label}, with 90% intervals` }, range: [0, 1.08 * Math.max(...rows.map((r) => r.upper))] },
      yaxis: { type: "category", automargin: true, range: [rows.length - 0.5, -0.8], showgrid: false, ticks: "" },
    }} />
  );
}
