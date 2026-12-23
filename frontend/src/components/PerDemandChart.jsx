import Plot from "./Plot.jsx";
import { formatChanceSig, formatCount } from "../format.js";
import { ACCENT, DATA_INK, INK } from "../plotTheme.js";

// The chance per check or demand with its interval, on one scale, and each batch's own share under it: how wide the
// interval is (one finding in 46 checks runs from under 0.1% to over 11%) shows at a glance, which four numbers didn't.
//   d      result.per_demand; level  the interval's level as text ("95%")
export default function PerDemandChart({ d, level, name = "" }) {
  if (!d.ci || d.ci.some((v) => v == null)) return null;
  const [lo, hi] = d.ci.map(Number);
  const p = Number(d.p) || 0;
  const batches = (d.batches || []).length > 1 ? d.batches : [];
  const all = batches.length ? "All" : `${formatCount(Number(d.failures))} in ${formatCount(Number(d.demands))}`;
  const data = [{
    type: "scatter", mode: "markers", cliponaxis: false,
    x: [p, ...batches.map((b) => b.p)], y: [all, ...batches.map((b, i) => b.label || `Batch ${i + 1}`)],
    marker: { color: [ACCENT, ...batches.map(() => INK)], size: [11, ...batches.map(() => 8)], symbol: ["square", ...batches.map(() => "circle")] },
    error_x: { type: "data", symmetric: false, color: DATA_INK, thickness: 1.5, width: 6,
      array: [hi - p, ...batches.map(() => 0)], arrayminus: [p - lo, ...batches.map(() => 0)] },
    text: [`${formatChanceSig(p)} (${formatChanceSig(lo)} to ${formatChanceSig(hi)}, ${level} two-sided)`,
      ...batches.map((b) => `${formatChanceSig(b.p)} (${formatCount(Number(b.failures))} in ${formatCount(Number(b.demands))})`)],
    hovertemplate: "%{y}: %{text}<extra></extra>",
  }];
  const layout = {
    height: 120 + 26 * batches.length, showlegend: false, margin: { l: 10, r: 20, t: 10, b: 44 },
    xaxis: { title: { text: `Chance of a failure or finding per check or demand, ${level} interval` }, tickformat: ".3~%", rangemode: "tozero",
      range: [0, 1.06 * Math.max(hi, ...batches.map((b) => Number(b.p) || 0))] },
    yaxis: { type: "category", automargin: true, autorange: "reversed", showgrid: false, ticks: "" },
  };
  return <Plot data={data} layout={layout} download={`${name || "Chance per check"} — interval`} />;
}
