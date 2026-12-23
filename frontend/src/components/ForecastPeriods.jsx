// A fleet forecast month by month (week by week, …): each period's expected failures with its likely
// range, and the running total a monthly accrual needs. Folded under the chart, on the forecast's page
// and its shared copy (docs/design-system/components/ForecastPeriods.md). ``open``: open to begin with (a
// shared page or report, which prints what's open), up to the length a chart draws period by period.
import { ResultDetails } from "./ui/ResultSummary.jsx";
import ScrollCue from "./ui/ScrollCue.jsx";
import { formatCount, formatExpected, formatRange } from "../format.js";
import { rangeLevelText } from "../levels.js";
import { formatDate } from "../dates.js";
import { periodBounds } from "../fleetPeriods.js";
import { MOST_BARS, periodRows } from "../fleetStrategy.js";
import usePhone from "../usePhone.js";

export default function ForecastPeriods({ forecast, returns = false, open = false }) {
  const phone = usePhone();
  const rows = periodRows(forecast);
  if (rows.length < 2) return null;
  const word = String(forecast.period_label || "periods").replace(/s$/i, "");
  const ranged = rows.some((r) => r.range);
  const what = returns ? "returns" : "failures";
  const level = rangeLevelText(forecast.interval_level);
  // A phone has no room for "23 Dec 2026 – 22 Jan 2027" (six lines a row) or for a fourth column: a period
  // by its first day, and its range under its count.
  const byFirstDay = phone && rows.some((r) => r.dates?.includes(" – "));
  const when = (r) => {
    if (!r.dates) return `${word[0].toUpperCase()}${word.slice(1)} ${r.period}`;
    return byFirstDay ? formatDate(periodBounds(forecast.start_date, forecast.period_label, r.period)[0]).replaceAll(" ", "\u00a0") : r.dates;
  };
  const range = (r) => (r.range ? formatRange(r.range[0], r.range[1]) : "—");
  return (
    <ResultDetails summary={`${word[0].toUpperCase()}${word.slice(1)} by ${word}`} open={open && rows.length <= MOST_BARS}>
      <ScrollCue className="table-scroll">
        <table className="table table-compact" data-testid="fleet-periods">
          <thead>
            <tr>
              <th>{word[0].toUpperCase() + word.slice(1)}{byFirstDay && " from"}</th>
              {phone && ranged ? <th className="num">{what[0].toUpperCase() + what.slice(1)}<span className="th-unit">and {level} range</span></th>
                : <th className="num">Expected {what}</th>}
              {ranged && !phone && <th className="num">Likely range ({level} two-sided)</th>}
              <th className="num">Running {phone ? <><br />total</> : "total"}</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((r) => (
              <tr key={r.period}>
                <td>{when(r)}</td>
                <td className="num">{formatExpected(r.expected)}{ranged && phone && <span className="text-muted sm cell-range">{range(r)}</span>}</td>
                {ranged && !phone && <td className="num">{range(r)}</td>}
                <td className="num">{r.total >= 100 ? formatCount(Math.round(r.total)) : formatExpected(r.total)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </ScrollCue>
    </ResultDetails>
  );
}
