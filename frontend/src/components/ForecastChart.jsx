// A fleet forecast's chart: the expected failures in each period as bars, with each one's likely range where
// it's given. A long horizon is drawn by year (fleetStrategy.js, chartBars): 120 months can't be told apart,
// and they stay in the table under the chart (ForecastPeriods). On the forecast's page and its shared copy
// (docs/design-system/components/ForecastChart.md).
import Plot from "./Plot.jsx";
import { ACCENT, INK, REFERENCE } from "../plotTheme.js";
import { chartBars } from "../fleetStrategy.js";
import { rangeLevelText } from "../levels.js";

export default function ForecastChart({ forecast, returns = false, ranges = false, height = 260 }) {
  const { byYear, word, values, x, xaxis, ranges: own } = chartBars(forecast);
  const bands = ranges ? own : null;
  const simulated = forecast.method === "renewals" && (byYear ? forecast.yearly_method : forecast.per_period_method) !== "exact";
  return (
    <>
      <Plot
        data={[{
          type: "bar",
          x,
          y: values,
          marker: { color: ACCENT },
          ...(bands ? {
            error_y: {
              type: "data",
              symmetric: false,
              array: values.map((v, i) => Math.max(0, (bands[i]?.[1] ?? v) - v)),
              arrayminus: values.map((v, i) => Math.max(0, v - (bands[i]?.[0] ?? v))),
              // Past two years of months they run into each other (a black wall on a phone): no caps, and lighter.
              color: values.length > 24 ? REFERENCE : INK,
              thickness: 1,
              width: values.length > 24 ? 0 : 3,
            },
            customdata: bands,
            hovertemplate: "%{y:.2f} expected (likely %{customdata[0]}–%{customdata[1]})<extra></extra>",
          } : { hovertemplate: "%{y:.2f} expected<extra></extra>" }),
        }]}
        layout={{
          height,
          bargap: 0.35,
          // Whole periods, at most about a dozen labels.
          xaxis,
          yaxis: { title: { text: `Expected ${returns ? "returns" : "failures"} a ${word}` }, rangemode: "tozero" },
        }}
      />
      {(bands || byYear) && (
        <p className="text-muted sm mt-1 mb-0">
          {bands && <>Whiskers: each {word}’s likely range ({rangeLevelText(forecast.interval_level)}){simulated ? ", simulated" : ""}.</>}
          {byYear && ` Drawn by year; each ${String(forecast.period_label || "period").replace(/s$/i, "")} is in the table below.`}
        </p>
      )}
    </>
  );
}
