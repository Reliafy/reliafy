import Plot from "./Plot.jsx";
import { COLORWAY, MUTED, INK, withAlpha } from "../plotTheme.js";
import { bandsIn, pfdRange, pfdText, pfdTicks } from "../rbdOwnership.js";

// Two safety functions on one PFD scale, over the SIL bands: each one's PFDavg as a dot, with a line on to its peak
// just before a test. The figures are the table's under it.
export default function RbdPfdCompare({ designs }) {
  const rows = [["A", designs.a.safety], ["B", designs.b.safety]].filter(([, s]) => s?.pfd_avg > 0);
  const range = rows.length === 2 && pfdRange(rows.flatMap(([, s]) => [s.pfd_avg, s.peak_pfd?.value]), Math.min(...rows.map(([, s]) => s.pfd_avg)), null);
  if (!range) return null;
  const bands = bandsIn(range);
  const ticks = pfdTicks(range);
  const data = rows.map(([tag, s], i) => ({
    type: "scatter", mode: "lines+markers+text", x: [s.pfd_avg, s.peak_pfd?.value ?? null], y: [tag, tag],
    line: { color: COLORWAY[i], width: 2 }, cliponaxis: false,
    marker: { color: COLORWAY[i], opacity: 1, size: [12, 14], symbol: ["circle", "line-ns-open"], line: { width: [0, 2] } },
    text: [pfdText(s.pfd_avg), ""], textposition: "top center",
    customdata: [`PFDavg ${pfdText(s.pfd_avg)}`, `Peak ${pfdText(s.peak_pfd?.value)}`],
    hovertemplate: "%{y}: %{customdata}<extra></extra>",
  }));
  return (
    <Plot download="Safety functions compared" data={data} layout={{
      height: 190, showlegend: false, margin: { l: 28, r: 12, t: 24, b: 44 },
      xaxis: { title: { text: "PFD: average (dot) to peak (bar)" }, type: "log", range, tickvals: ticks, ticktext: ticks.map(pfdText), showgrid: false },
      yaxis: { type: "category", range: [1.6, -0.7], showgrid: false, ticks: "" },
      shapes: bands.map((n) => ({ type: "rect", yref: "paper", y0: 0, y1: 1, x0: 10 ** -(n + 1), x1: 10 ** -n,
        fillcolor: withAlpha(INK, n % 2 ? 0.07 : 0.035), line: { width: 0 }, layer: "below" })),
      annotations: bands.map((n) => ({ yref: "paper", y: 1, yanchor: "bottom", x: Math.min(range[1], -n) - (Math.min(range[1], -n) - Math.max(range[0], -(n + 1))) / 2,
        showarrow: false, text: `SIL ${n}`, font: { size: 12, color: MUTED } })),
    }} />
  );
}
