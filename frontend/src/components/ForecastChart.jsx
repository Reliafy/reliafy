// A fleet forecast's chart: the expected failures in each period as bars, with each one's likely range where
// it's given, and beside them the planned replacements where items are replaced at an age. A long horizon is
// drawn by year (fleetStrategy.js, chartBars): 120 months can't be told apart, and they stay in the table under
// the chart (ForecastPeriods). On the forecast's page and its shared copy
// (docs/design-system/components/ForecastChart.md).
import Plot from "./Plot.jsx";
import { ACCENT, CATEGORY, INK, REFERENCE } from "../plotTheme.js";
import { chartBars, countAxisRange } from "../fleetStrategy.js";
import { formatExpected, formatRange } from "../format.js";
import { rangeLevelText } from "../levels.js";

export default function ForecastChart({ forecast, returns = false, ranges = false, height = 260 }) {
  const { byYear, word, values, planned, x, xaxis, ranges: own } = chartBars(forecast);
  const bands = ranges ? own : null;
  const simulated = forecast.method === "renewals" && (byYear ? forecast.yearly_method : forecast.per_period_method) !== "exact";
  const what = planned ? "Failures and planned replacements" : returns ? "Expected returns" : "Expected failures";
  return (
    <>
      <Plot
        download={`${what} by ${word}`}
        data={[{
          type: "bar",
          name: returns ? "Returns" : "Failures",
          x,
          y: values,
          marker: { color: ACCENT },
          ...(bands ? {
            error_y: {
              type: "data",
              symmetric: false,
              // From the range's low end to its high one, wherever the bar's top is: a mean of 0.04 with a
              // range of 0 has its whisker at 0, as the table says, not from 0 up to the bar.
              array: values.map((v, i) => (bands[i]?.[1] ?? v) - v),
              arrayminus: values.map((v, i) => v - (bands[i]?.[0] ?? v)),
              // Past two years of months they run into each other (a black wall on a phone): no caps, and lighter.
              color: values.length > 24 ? REFERENCE : INK,
              thickness: 1,
              width: values.length > 24 ? 0 : 3,
            },
          } : {}),
          // As the table writes them: a tiny count is "< 0.0001", not "0.00".
          customdata: values.map((v, i) => `${formatExpected(v)} expected${bands?.[i] ? ` (likely ${formatRange(bands[i][0], bands[i][1], formatExpected)})` : ""}`),
          hovertemplate: "%{customdata}<extra></extra>",
        }, ...(planned ? [{
          type: "bar", name: "Planned replacements", x, y: planned, marker: { color: CATEGORY.teal },
          customdata: planned.map((v) => `${formatExpected(v)} planned`),
          hovertemplate: "%{customdata}<extra></extra>",
        }] : [])]}
        layout={{
          height,
          bargap: planned ? 0.2 : 0.35,
          ...(planned ? { barmode: "group", showlegend: true } : {}),
          // Whole periods, at most about a dozen labels.
          xaxis,
          yaxis: { title: { text: `Expected ${planned ? "number" : returns ? "returns" : "failures"} a ${word}` }, rangemode: "tozero",
                   ...countAxisRange([...values, ...(planned || [])], bands) },
        }}
      />
      {(bands || byYear) && (
        <p className="text-muted sm mt-1 mb-0">
          {bands && <>Whiskers: each {word}’s likely range{planned ? " of failures" : ""} ({rangeLevelText(forecast.interval_level)}){simulated ? ", simulated" : ""}.</>}
          {byYear && " Drawn by year."}
          {/* The table is folded, so it isn't on paper. */}
          {byYear && <span className="screen-only"> Each {String(forecast.period_label || "period").replace(/s$/i, "")} is in the table below.</span>}
        </p>
      )}
    </>
  );
}
