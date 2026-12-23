// A fleet forecast's spares answer (#31, #297): the replacement part's lead time
import Fold from "./ui/Fold.jsx";
// and service level (saved with the fleet, in its periods) give how many to hold,
// when to reorder and the chance the stock in hand runs out, read off the
// forecast's own distribution.
import { Link } from "react-router-dom";
import { formatNumber } from "../format.js";
import { LEVEL_TEXT } from "../levels.js";
import { money } from "../maintenanceForecast.js";
import { costLabel, prefixCurrency, workspaceCurrency } from "../money.js";
import Card, { CardHeader } from "./ui/Card.jsx";
import ResultSummary from "./ui/ResultSummary.jsx";
import SparesWhatIf from "./SparesWhatIf.jsx";
import { SERVICE_LEVELS, fleetSparesCsv, holdText, leadTimeHint, levelText, overText, riskText, risingText, saveText, demandText, yearText } from "../sparesPlan.js";
import { Checkbox, Select, TextInput } from "./ui/Controls.jsx";
import Field from "./ui/Field.jsx";
import QuantityInput from "./ui/QuantityInput.jsx";
import { laterStart } from "../fleetUsage.js";
import { workspaceToday } from "../workspaceDate.js";
import { formatDate } from "../dates.js";

const blank = (v) => v === null || v === undefined || v === "";
const fileName = (name) => `${String(name).replace(/[^\w\- ]+/g, "").trim() || "fleet"} — spares plan.csv`;

// A fleet's spares question and answer: the replacement part's lead time and
// service level (saved with the fleet, in its periods) → how many to hold.
// `runWord`: what updates the answer (null: it follows the inputs as you type, the quick tool; "Save & forecast" on a saved fleet; "Forecast" on the quick,
// unsaved forecast tool).
export default function FleetSparesCard({ fleet, settings, forecast, readOnly, dirty, onChange, runWord = "Save & forecast" }) {
  const sp = settings.spares || {};
  const label = String(settings.period_label || "periods");
  const answer = !dirty ? forecast.spares : null;
  const set = (key, value) => onChange({ ...sp, [key]: value === "" ? null : value });
  // A number with a unit (a time in periods, a count of parts) is a QuantityInput; a cost carries its currency in the label.
  const field = (key, text, extra = {}, suffix = null) => (
    <Field label={text} className="fleet-fld-spares">
      {readOnly ? <span>{blank(sp[key]) ? "—" : formatNumber(sp[key], { sig: 6 })}</span> : suffix ? (
        <QuantityInput label={text} suffix={suffix} min="0" value={sp[key] ?? ""} onChange={(v) => set(key, v)} {...extra} />
      ) : (
        <TextInput type="number" inputMode="decimal" min="0" step="any" value={sp[key] ?? ""}
                   onChange={(e) => set(key, e.target.value)} {...extra} />
      )}
    </Field>
  );
  const leadHint = leadTimeHint(sp.lead_time, label);
  const ok = answer?.status === "ok";
  const over = overText(answer?.repairable, answer?.review);
  const fromToday = !!forecast && laterStart(forecast.start_date, workspaceToday());
  return (
    <Card className="mt-4" data-testid="fleet-spares">
      <CardHeader title="Spares: how many to hold"
                  subtitle="For the replacement part: the stock that covers the lead time at your service level, from this forecast's own distribution." />
      <p className="text-muted fleet-spares-use" data-testid="fleet-spares-when-to-use" style={{ margin: "0 0 0.6rem" }}>
        Use this for a fleet of individual items with known ages and a life model, with a lead time. For a stream of
        replacements counted as one process, such as a fleet's replacements against fleet hours, open
        a <Link to="/models/recurrent">repairable model</Link>&apos;s Calculator and enter a start under
        Over a window: it gives the stock to hold for that window.
      </p>
      <div className="row" style={{ gap: "0.8rem", alignItems: "flex-end", flexWrap: "wrap", marginTop: 0 }}>
        {field("lead_time", `Lead time (${label})`, { placeholder: "required", chars: 9 }, label)}
        <Field label="Service level" className="fleet-fld-spares">
          <Select value={sp.service_level ?? ""} disabled={readOnly}
                  onChange={(e) => set("service_level", e.target.value === "" ? "" : Number(e.target.value))}>
            <option value="">95% (default)</option>
            {SERVICE_LEVELS.map((l) => <option key={l} value={l}>{levelText(l)}</option>)}
          </Select>
        </Field>
        {field("review", `Review every (${label})`, { placeholder: "0" }, label)}
        {field("per_failure", "Parts per failure", { placeholder: "1" }, "parts")}
        {field("stock", "In stock now", {}, "parts")}
        {field("unit_cost", costLabel("Cost each", workspaceCurrency()))}
      </div>
      {!readOnly && leadHint && <p className="text-muted" data-testid="fleet-spares-lead-hint" style={{ margin: "0.4rem 0 0" }}>Lead time: {leadHint}.</p>}
      <div className="row" style={{ gap: "0.8rem", alignItems: "flex-end", flexWrap: "wrap" }}>
        <Checkbox checked={!!sp.repairable} disabled={readOnly}
                  onChange={(e) => set("repairable", e.target.checked || null)}
                  label="Repairable: failed ones are repaired and come back" />
        {sp.repairable && field("turnaround", `Repair turnaround (${label})`, {}, label)}
      </div>
      {dirty && runWord && <p className="text-muted">{runWord} to update the answer.</p>}
      {!dirty && !answer && (
        <p className="text-muted">Set the replacement part’s lead time{runWord ? <>, then {runWord}</> : ": the answer follows"}.</p>
      )}
      {answer && !ok && <p className="text-muted">{answer.summary || answer.reason}</p>}
      {ok && (
        <>
          <ResultSummary
            stats={[
              { label: answer.repairable ? "Pool" : "Hold", value: holdText(answer),
                hint: [answer.service_level != null ? `${levelText(answer.service_level)} service level` : null,
                  risingText(answer, label), answer.hold_cost != null ? prefixCurrency(money(answer.hold_cost)) : null]
                  .filter(Boolean).join(" · ") || undefined },
              { label: "Reorder at",
                value: answer.reorder_at == null ? "repair each"
                  : !answer.review && answer.hold > 0 && answer.reorder_at >= answer.hold ? "one for one"
                    : formatNumber(answer.reorder_at) },
              { label: "Expected use", value: demandText(answer.expected_demand), hint: `over ${over}` },
              answer.stock != null && {
                label: `Runs out with ${formatNumber(answer.stock)}`, value: riskText(answer.risk_at_stock),
                hint: answer.to_order > 0 ? `order ${formatNumber(answer.to_order)}` : undefined,
              },
            ]}
          />
          {fromToday && (
            <p className="text-muted sm" data-testid="fleet-spares-from-today">
              Counted from today, not from the start date ({formatDate(forecast.start_date)}): the stock to hold now.
            </p>
          )}
          {answer.year && <YearAnswer year={answer.year} fromToday={fromToday} />}
          <SparesWhatIf curve={answer.risk_curve} over={over} initial={answer.hold} idPrefix="fleet" />
          <Fold className="spares-by-period-fold" title={`Stock to hold by ${label.replace(/s$/i, "")}`}>
            <div className="table-scroll"><table className="table table-compact table-numbers">
              <thead><tr><th>{label[0].toUpperCase() + label.slice(1).replace(/s$/i, "")}{fromToday ? " from today" : ""}</th><th>Expected use over {over}</th><th>Hold</th><th>Reorder at</th></tr></thead>
              <tbody>
                {answer.per_period.map((p) => (
                  <tr key={p.period}><td>{p.period}</td><td className="num">{demandText(p.expected_demand)}</td>
                    <td className="num">{formatNumber(p.hold)}</td><td className="num">{p.reorder_at == null ? "—" : formatNumber(p.reorder_at)}</td></tr>
                ))}
              </tbody>
            </table></div>
          </Fold>
          <div className="mt-2">
            <button className="secondary" onClick={() => saveText(fleetSparesCsv(answer, { fleet: fleet.name, periodLabel: label }),
              fileName(fleet.name))}>Export spares plan (CSV)</button>
          </div>
          <p className="text-muted sm mt-1 mb-0">{answer.basis} {answer.repairable ? "One site: every unit sent for repair comes back." : ""}</p>
        </>
      )}
    </Card>
  );
}

// The answer for the whole forecast (spares for the year): the demand, what to
// order now and what to buy over it, with the rule it follows. Prices stay in
// your own budget: this gives the quantities.
function YearAnswer({ year, fromToday }) {
  const rows = [
    [fromToday ? "Needed" : "Needed over the forecast", yearText(year, { fromToday })],
    year.order_now != null && ["Order now", formatNumber(year.order_now)],
    year.buy != null && [fromToday ? "Buy over the same time" : "Buy over the forecast", `${formatNumber(year.buy)} (high case ${formatNumber(year.buy_high_case)})`],
  ].filter(Boolean);
  return (
    <div className="table-scroll" data-testid="fleet-spares-year">
      <table className="table table-compact">
        <tbody>
          {rows.map(([k, v]) => <tr key={k}><th scope="row">{k}</th><td>{v}</td></tr>)}
        </tbody>
      </table>
      {year.buy == null && year.order_now == null && <p className="text-muted">Enter what’s in stock now to see what to order and buy.</p>}
      <p className="text-muted">{year.rule} The high case uses the top of the demand’s {LEVEL_TEXT} two-sided range, and never less than the expected.</p>
    </div>
  );
}
