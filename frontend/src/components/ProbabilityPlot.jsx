import Plot from "./Plot.jsx";
import { DATA_INK, GRID, band, dataPoints, fitLine, probabilityHoverText as hoverText, legendBg, percentTicks } from "../plotTheme.js";
import { levelPct } from "../levels.js";
import { valueAxisTitle } from "../lifeData.js";
import { formatCount, formatDecimals, formatWithUnit } from "../format.js";
import { pointsName } from "../fitMethods.js";

// Renders a probability plot from the backend payload. The backend has already
// linearised both axes with the distribution's own probability-paper
// transforms, so here we draw on plain linear axes and just position the
// supplied tick values/labels.
// ``bandName`` / ``lineName``: the legend's words (a Bayesian update's band is
// a credible one, its line the updated model).
// A tick label of digits gets its thousands separator ("1200" → "1,200"),
// like every other number on the page.
const thousands = (label) => (/^-?\d{4,}(\.\d+)?$/.test(String(label).trim())
  ? formatDecimals(Number(label), { max: 6 }) : label);

// Hover in the axes' units (plotTheme.probabilityHoverText), or none.
// ``columns``: the same as numbers, for the chart's table and its CSV (chartNumbers.js).
const hover = (text, name, columns = null) => (text
  ? { text, hovertemplate: `%{text}<extra>${name}</extra>`, ...(columns ? { meta: { columns } } : {}) }
  : { hoverinfo: "skip" });
const failedColumns = (t, F, unit, name) => [
  { name: valueAxisTitle(unit), cells: t }, { name, sub: "fraction failed", cells: F, tickformat: ".1%" }];

// The units still running have an age but no fraction failed, so they stand along the foot of the plot,
// as the open triangles the Lifetimes chart draws them with. Null on a model saved before its plot had them.
export function runningPoints(running, y_range, unit) {
  if (!running?.x?.length) return null;
  const foot = y_range[0] + 0.02 * (y_range[1] - y_range[0]);
  return dataPoints({
    x: running.x, y: running.x.map(() => foot), name: `Still running (${formatCount(running.total)})`, cliponaxis: false,
    marker: { symbol: "triangle-up-open", size: 8, color: DATA_INK, line: { color: DATA_INK, width: 1.5 } },
    ...hover(running.t.map((t, i) => `${formatWithUnit(t, unit, { sig: 4 })} · ${formatCount(running.n[i])} still running`), "Still running",
             [{ name: valueAxisTitle(unit), cells: running.t }, { name: "Still running", sub: "units", cells: running.n }]),
  });
}

export default function ProbabilityPlot({ plot, unit, download = null, fill = false, bandName = null, lineName = "Fit", caption = undefined }) {
  // The band's level as the fit gives it (90% two-sided; 95% on a plot saved before the rule).
  bandName = bandName || `${levelPct(plot?.bounds?.level ?? 0.95)} CI`;
  const { scatter, line, bounds, x_range, y_range, x_ticks, y_ticks } = plot;
  const xTitle = valueAxisTitle(unit);
  // Where the points sit, in the key: median ranks and Nelson-Aalen put the same failures at different heights.
  const points = pointsName(plot);

  const running = runningPoints(plot.running, y_range, unit);

  const traces = [
    // Confidence bounds, when the fit produced a covariance matrix. A mixture
    // fit doesn't, so it draws without a band rather than not at all.
    ...(bounds ? [band({
      x: [...bounds.x, ...[...bounds.x].reverse()],
      y: [...bounds.upper, ...[...bounds.lower].reverse()],
      name: bandName,
    })] : []),
    fitLine({ x: line.x, y: line.y, name: lineName, ...hover(line.x.length === line.t?.length ? hoverText(line.t, line.F, unit) : null, lineName, failedColumns(line.t, line.F, unit, lineName)) }),
    dataPoints({ x: scatter.x, y: scatter.y, name: points ? `Data (${points})` : "Data",
                 ...hover(scatter.x.length === plot.empirical?.x?.length ? hoverText(plot.empirical.x, plot.empirical.F, unit) : null, "Data",
                            failedColumns(plot.empirical?.x, plot.empirical?.F, unit, points ? `Data (${points})` : "Data")) }),
    ...(running ? [running] : []),
  ];

  const layout = {
    height: 500,
    // Right: room for half of a label like "20,000" on a mark by the edge, or it's left out.
    margin: { t: 8, r: 24, b: 44 },
    // The legend sits inside the plot, top left: on probability paper the
    // points run from bottom left to top right, so that corner is empty.
    legend: {
      orientation: "v",
      x: 0.015,
      xanchor: "left",
      y: 0.985,
      yanchor: "top",
      bgcolor: legendBg(),
    },
    xaxis: {
      title: { text: xTitle },
      type: "linear",
      range: x_range,
      tickvals: x_ticks.vals,
      ticktext: (x_ticks.labels || []).map(thousands),
      // Probability paper: both grids carry meaning.
      showgrid: true,
      gridcolor: GRID,
    },
    yaxis: {
      title: { text: "Unreliability, F(t)" },
      range: y_range,
      tickvals: y_ticks.vals,
      ticktext: percentTicks(y_ticks.labels),
    },
  };

  return <Plot data={traces} layout={layout} download={download} caption={caption} fill={fill} />;
}
