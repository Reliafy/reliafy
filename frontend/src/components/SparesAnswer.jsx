// A fleet forecast's spares answer, read-only: how many to hold (or the repair pool), when to
// reorder, the use it covers, the demand over the forecast and the hold period by period. Used by
// the forecast's own page (FleetSparesCard) and its shared copy, so both say the same
// (docs/design-system/components/SparesAnswer.md).
import Fold from "./ui/Fold.jsx";
import ResultSummary from "./ui/ResultSummary.jsx";
import ScrollCue from "./ui/ScrollCue.jsx";
import { formatNumber } from "../format.js";
import { periodLabels } from "../fleetPeriods.js";
import { laterStart } from "../fleetUsage.js";
import { workspaceToday } from "../workspaceDate.js";
import { formatDate } from "../dates.js";
import { demandText, holdCostText, holdText, levelText, overText, riskText, risingText, yearParts } from "../sparesPlan.js";

export default function SparesAnswer({ forecast, children = null }) {
  const answer = forecast.spares;
  if (answer?.status !== "ok") return null;
  const label = String(forecast.period_label || "periods");
  const word = label.replace(/s$/i, "");
  const over = overText(answer.repairable, answer.review);
  const starts = periodLabels(workspaceToday(), label, answer.per_period.length);
  const fromToday = laterStart(forecast.start_date, workspaceToday());
  const now = [
    { label: answer.repairable ? "Pool" : "Hold", value: holdText(answer),
      hint: [answer.service_level != null ? `${levelText(answer.service_level)} service level` : null,
        risingText(answer, label)].filter(Boolean).join(" · ") || undefined },
    answer.unit_cost != null && { label: answer.repairable ? "Cost of the pool" : "Cost of the hold", value: holdCostText(answer) },
    // A repair pool isn't reordered: each failed one goes for repair as it comes out.
    !answer.repairable && { label: "Reorder at",
      value: !answer.review && answer.hold > 0 && answer.reorder_at >= answer.hold ? "one for one" : formatNumber(answer.reorder_at) },
    answer.stock != null && {
      label: `Runs out with ${formatNumber(answer.stock)}`, value: riskText(answer.risk_at_stock),
      hint: answer.to_order > 0 ? `order ${formatNumber(answer.to_order)}` : undefined,
    },
  ].filter(Boolean);
  // The whole forecast's figures share the row while there's room for them (four tiles), so none stands alone.
  const year = yearStats(answer.year, { fitToo: !!forecast.fit_uncertainty, pool: !!answer.repairable, fromToday });
  const together = now.length + year.length <= 4;
  return (
    <>
      <ResultSummary stats={together ? [...now, ...year] : now}>
        {`Expected use over ${over}: ${demandText(answer.expected_demand)}.`}
      </ResultSummary>
      {fromToday && (
        <p className="text-muted sm" data-testid="fleet-spares-from-today">
          Counted from today, not from the start date ({formatDate(forecast.start_date)}): the stock to hold now.
        </p>
      )}
      {!together && <ResultSummary stats={year} />}
      {children}
      <Fold className="spares-by-period-fold" title={`${answer.repairable ? "Pool" : "Stock to hold"} by ${word}`}>
        <ScrollCue className="table-scroll"><table className="table table-compact table-numbers">
          <thead><tr><th>{word[0].toUpperCase() + word.slice(1)}{fromToday ? " from today" : ""}</th>{starts && <th>Starting</th>}<th>Expected use over {over}</th><th>{answer.repairable ? "Pool" : "Hold"}</th>{!answer.repairable && <th>Reorder at</th>}</tr></thead>
          <tbody>
            {answer.per_period.map((p, i) => (
              <tr key={p.period}><td>{p.period}</td>{starts && <td>{starts[i]}</td>}<td className="num">{demandText(p.expected_demand)}</td>
                <td className="num">{formatNumber(p.hold)}</td>{!answer.repairable && <td className="num">{p.reorder_at == null ? "—" : formatNumber(p.reorder_at)}</td>}</tr>
            ))}
          </tbody>
        </table></ScrollCue>
      </Fold>
    </>
  );
}

// The figures for the whole forecast (spares for the year): the demand, what to
// order now and to buy over it. Prices stay in your own budget: this gives the quantities. A repair
// pool isn't bought by the year: its demand is the parts that come out and go for repair.
function yearStats(year, { fitToo, pool, fromToday }) {
  if (!year) return [];
  const needed = yearParts(year, { chanceOnly: fitToo, fromToday });
  return [
    { label: `${pool ? "Sent for repair" : "Needed"}${fromToday ? "" : " over the forecast"}`, value: needed.value, hint: needed.detail },
    year.order_now != null && { label: "Order now", value: formatNumber(year.order_now) },
    year.buy != null && { label: fromToday ? "Buy over the same time" : "Buy over the forecast", value: formatNumber(year.buy), hint: `high case ${formatNumber(year.buy_high_case)}` },
  ].filter(Boolean);
}
