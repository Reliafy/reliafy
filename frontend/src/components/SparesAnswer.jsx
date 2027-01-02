// A fleet forecast's spares answer, read-only: how many to hold (or the repair pool), when to
// reorder, the use it covers, the demand over the forecast and the hold period by period. Used by
// the forecast's own page (FleetSparesCard) and its shared copy, so both say the same
// (docs/design-system/components/SparesAnswer.md).
import { useState } from "react";
import Fold from "./ui/Fold.jsx";
import ResultSummary from "./ui/ResultSummary.jsx";
import ScrollCue from "./ui/ScrollCue.jsx";
import { formatNumber } from "../format.js";
import { periodLabels } from "../fleetPeriods.js";
import { laterStart } from "../fleetUsage.js";
import { workspaceToday } from "../workspaceDate.js";
import { formatDate } from "../dates.js";
import { demandText, holdCostText, holdText, levelText, overText, reorderText, riskText, risingText, stockSteps, yearParts } from "../sparesPlan.js";

export default function SparesAnswer({ forecast, children = null, overall = true }) {
  const [every, setEvery] = useState(false); // the table by period: every one, or only those the stock changes
  const answer = forecast.spares;
  if (answer?.status !== "ok") return null;
  const label = String(forecast.period_label || "periods");
  const word = label.replace(/s$/i, "");
  const over = overText(answer.repairable, answer.review);
  const starts = periodLabels(workspaceToday(), label, answer.per_period.length);
  const fromToday = laterStart(forecast.start_date, workspaceToday());
  const oneForOne = !answer.review && answer.hold > 0 && answer.reorder_at >= answer.hold;
  const now = [
    { label: answer.repairable ? "Pool" : "Hold", value: holdText(answer),
      hint: [answer.service_level != null ? `${levelText(answer.service_level)} service level` : null,
        risingText(answer, label), holdCostText(answer)].filter(Boolean).join(" · ") || undefined },
    answer.stock != null && {
      label: `Runs out with ${formatNumber(answer.stock)}`, value: riskText(answer.risk_at_stock),
      hint: answer.to_order > 0 ? `order ${formatNumber(answer.to_order)}` : undefined,
    },
    { label: "Expected use", value: demandText(answer.expected_demand), hint: `over ${over}` },
    // A repair pool isn't reordered: each failed one goes for repair as it comes out.
    !answer.repairable && { label: "Reorder at", value: reorderText(answer.hold, answer.reorder_at, answer.review),
      hint: oneForOne ? "order one each time one is used" : undefined },
  ].filter(Boolean);
  // The whole forecast's figures share the row while there's room for them (four tiles), so none stands alone.
  const year = yearStats(overall ? answer.year : null, { fitToo: !!forecast.fit_uncertainty, pool: !!answer.repairable, fromToday });
  const together = !year.length || now.length + year.length <= 4;
  // The periods the stock changes, every one a press away (a few are all shown).
  const steps = stockSteps(answer.per_period);
  const short = answer.per_period.length > 6 && steps.length < answer.per_period.length;
  const rows = short && !every ? steps : answer.per_period;
  return (
    <>
      <ResultSummary stats={together ? [...now, ...year] : now} />
      {fromToday && (
        <p className="text-muted sm" data-testid="fleet-spares-from-today">
          Counted from today, not from the start date ({formatDate(forecast.start_date)}): the stock to hold now.
        </p>
      )}
      {!together && <ResultSummary stats={year} />}
      {children}
      <Fold className="spares-by-period-fold" title={`${answer.repairable ? "Pool" : "Stock to hold"} by ${word}`}>
        {short && (
          <p className="text-muted sm mt-0 mb-2">
            {every ? `Every ${word}.` : `The ${label} it changes: each holds until the next.`}{" "}
            <button type="button" className="link" onClick={() => setEvery((v) => !v)}>{every ? "Only where it changes" : `Show every ${word}`}</button>
          </p>
        )}
        <ScrollCue className="table-scroll"><table className="table table-compact table-numbers">
          <thead><tr><th>{word[0].toUpperCase() + word.slice(1)}{fromToday ? " from today" : ""}</th>{starts && <th>Starting</th>}<th>Expected use over {over}</th><th>{answer.repairable ? "Pool" : "Hold"}</th>{!answer.repairable && <th>Reorder at</th>}</tr></thead>
          <tbody>
            {rows.map((p) => (
              <tr key={p.period}><td>{p.period}</td>{starts && <td>{starts[p.period - 1]}</td>}<td className="num">{demandText(p.expected_demand)}</td>
                <td className="num">{formatNumber(p.hold)}</td>{!answer.repairable && <td className="num">{reorderText(p.hold, p.reorder_at, answer.review)}</td>}</tr>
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
