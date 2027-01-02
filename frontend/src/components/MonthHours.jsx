import Plot from "./Plot.jsx";
import { ACCENT } from "../plotTheme.js";
import { formatCount } from "../format.js";
import { periodLabel } from "../positionForecast.js";

// The hours a plan gives in each month, as bars (OperatingPlanPane.jsx): what the two-week strip can't
// show, such as a campaign's month beside the ordinary ones. `months`: [{start, hours}], the first one
// possibly starting part way through its month. The years are in the title under the months.
export default function MonthHours({ months }) {
  if (!months?.length || !months.some((m) => m.hours > 0)) return null;
  const named = months.map((m) => periodLabel({ start: m.start }, "month"));
  const x = months.map((_, k) => k);
  return (
    <Plot label="Hours each month" download="Hours each month"
          data={[{ type: "bar", x, y: months.map((m) => m.hours), marker: { color: ACCENT }, text: months.map((m) => formatCount(m.hours)),
            textposition: "outside", cliponaxis: false, hovertemplate: "%{customdata}<extra></extra>",
            customdata: months.map((m, k) => `${periodLabel({ start: m.start }, "month", k === 0)}: ${formatCount(m.hours)} h`) }]}
          layout={{ height: 190, bargap: 0.3, showlegend: false, uniformtext: { mode: "hide", minsize: 9 },
            xaxis: { tickmode: "array", tickvals: x, ticktext: named.map((n) => n.split(" ")[0]),
              title: { text: `${named[0]} to ${named[named.length - 1]}` } },
            // Room over the tallest bar for its number, so none sits on the top gridline.
            yaxis: { title: { text: "Hours" }, range: [0, 1.15 * Math.max(...months.map((m) => m.hours))], nticks: 4 } }} />
  );
}
