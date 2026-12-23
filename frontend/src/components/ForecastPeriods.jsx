// A fleet forecast month by month (week by week, …): each period's expected failures with its likely
// range, and the running total a monthly accrual needs. Folded under the chart, on the forecast's page
// and its shared copy (docs/design-system/components/ForecastPeriods.md).
import { ResultDetails } from "./ui/ResultSummary.jsx";
import ScrollCue from "./ui/ScrollCue.jsx";
import { formatCount, formatExpected, formatRange } from "../format.js";
import { rangeLevelText } from "../levels.js";
import { periodRows } from "../fleetStrategy.js";

export default function ForecastPeriods({ forecast, returns = false }) {
  const rows = periodRows(forecast);
  if (rows.length < 2) return null;
  const word = String(forecast.period_label || "periods").replace(/s$/i, "");
  const ranged = rows.some((r) => r.range);
  const what = returns ? "returns" : "failures";
  return (
    <ResultDetails summary={`${word[0].toUpperCase()}${word.slice(1)} by ${word}`}>
      <ScrollCue className="table-scroll">
        <table className="table table-compact" data-testid="fleet-periods">
          <thead>
            <tr>
              <th>{word[0].toUpperCase() + word.slice(1)}</th>
              <th className="num">Expected {what}</th>
              {ranged && <th className="num">Likely range ({rangeLevelText(forecast.interval_level)} two-sided)</th>}
              <th className="num">Running total</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((r) => (
              <tr key={r.period}>
                <td>{r.dates || `${word[0].toUpperCase()}${word.slice(1)} ${r.period}`}</td>
                <td className="num">{formatExpected(r.expected)}</td>
                {ranged && <td className="num">{r.range ? formatRange(r.range[0], r.range[1]) : "—"}</td>}
                <td className="num">{r.total >= 100 ? formatCount(Math.round(r.total)) : formatExpected(r.total)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </ScrollCue>
    </ResultDetails>
  );
}
