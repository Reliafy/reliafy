// A fleet forecast's spares answer (#31, #297): the replacement part's lead time
// and service level (saved with the fleet, in its periods) give how many to hold,
// when to reorder and the chance the stock in hand runs out, read off the
// forecast's own distribution.
import { Link } from "react-router-dom";
import { csvFileName } from "../csv.js";
import { LEVEL_TEXT } from "../levels.js";
import Card, { CardHeader } from "./ui/Card.jsx";
import Fold from "./ui/Fold.jsx";
import SparesAnswer from "./SparesAnswer.jsx";
import SparesField from "./SparesField.jsx";
import SparesRiskChart from "./SparesRiskChart.jsx";
import SparesWhatIf from "./SparesWhatIf.jsx";
import { fleetSparesCsv, leadTimeHint, overText, saveText } from "../sparesPlan.js";
import { workspaceToday } from "../workspaceDate.js";

const fileName = (name) => csvFileName(name || "Fleet", "spares plan");

// A fleet's spares question and answer: the replacement part's lead time and
// service level (saved with the fleet, in its periods) → how many to hold.
// `runWord`: what updates the answer ("Save & forecast" on a saved fleet). `first`: nothing is worked out yet,
// the fields filled in with the items.
export default function FleetSparesCard({ fleet, settings, forecast, readOnly, dirty, onChange, runWord = "Save & forecast", first = false }) {
  const sp = settings.spares || {};
  const label = String(settings.period_label || "periods");
  const answer = !dirty ? forecast.spares : null;
  const field = { spares: sp, onChange, periodLabel: label, readOnly, className: "fleet-fld-spares" };
  const leadHint = leadTimeHint(sp.lead_time, label);
  const ok = answer?.status === "ok";
  return (
    <Card className="mt-4" data-testid="fleet-spares">
      <CardHeader title="Spares: how many to hold"
                  subtitle={sp.repairable
                    ? "For a part that's repaired: the pool that covers the repair turnaround at your service level, from this forecast's own distribution."
                    : "For the replacement part: the stock that covers the lead time at your service level, from this forecast's own distribution."} />
      {/* First: it decides whether a lead time or a repair turnaround is asked for. */}
      <SparesField name="repairable" {...field} />
      <div className="cluster gap-3 items-end mt-2 mb-4">
        {sp.repairable ? <SparesField name="turnaround" {...field} placeholder={first ? "" : "required"} chars={9} />
          : <SparesField name="lead_time" {...field} placeholder={first ? "" : "required"} chars={9} />}
        <SparesField name="service_level" {...field} />
        {!sp.repairable && <SparesField name="review" {...field} placeholder="0" />}
        <SparesField name="per_failure" {...field} placeholder="1" />
        <SparesField name="stock" {...field} />
        <SparesField name="unit_cost" {...field} />
      </div>
      {!readOnly && leadHint && !sp.repairable && <p className="text-muted mt-0 mb-3" data-testid="fleet-spares-lead-hint">Lead time: {leadHint}.</p>}
      {dirty && runWord && <p className="text-muted">{first ? `Optional: set ${sp.repairable ? "how long a repair takes" : "the lead time"} and it's worked out with the forecast, on ${runWord}.` : `${runWord} to update the answer.`}</p>}
      {!dirty && !answer && (
        <p className="text-muted">Set {sp.repairable ? "how long a repair takes" : "the replacement part’s lead time"}, then {runWord}.</p>
      )}
      {answer && !ok && <p className="text-muted">{answer.summary || answer.reason}</p>}
      {ok && <SparesOut forecast={forecast} name={fleet.name} />}
      {/* There before an answer too: which tool to use is asked first. */}
      <Fold className="mt-2" title="When to use this">
        <p className="text-muted fleet-spares-use mt-0 mb-0" data-testid="fleet-spares-when-to-use">
          Use this for a fleet of individual items with known ages and a life model, with a lead time. For a stream of
          replacements counted as one process, such as a fleet&apos;s replacements against fleet hours, open
          a <Link to="/models/recurrent">repairable model</Link>&apos;s Calculator and enter a start under
          Over a window: it gives the stock to hold for that window.
        </p>
      </Fold>
    </Card>
  );
}

// The answer, under a saved fleet's own fields or on the quick Spares forecast's card: the figures, the chance of
// running out at each stock, any other stock typed in, and how it's worked out, folded. `overall` false: the whole
// forecast's demand is on a card of its own.
export function SparesOut({ forecast, name, overall = true }) {
  const answer = forecast.spares;
  const label = String(forecast.period_label || "periods");
  return (
    <>
      <SparesAnswer forecast={forecast} overall={overall}>
        <SparesRiskChart answer={answer} />
        <SparesWhatIf curve={answer.risk_curve} over={overText(answer.repairable, answer.review)} initial={answer.hold} idPrefix="fleet" />
        {answer.year?.buy == null && answer.year?.order_now == null && !answer.repairable
          && <p className="text-muted">Enter what’s in stock now to see what to order and buy.</p>}
      </SparesAnswer>
      <Fold title="How it’s worked out">
        <YearRule year={answer.year} fitToo={!!forecast.fit_uncertainty} pool={!!answer.repairable} />
        <p className="text-muted sm mt-1 mb-0">{answer.basis} {answer.waiting?.note ? `${answer.waiting.note} ` : ""}{answer.repairable ? "One site, counting every unit sent for repair as coming back, so none scrapped." : ""}</p>
      </Fold>
      <div className="mt-2">
        <button type="button" className="secondary" onClick={() => saveText(fleetSparesCsv(answer, { fleet: name, periodLabel: label, today: workspaceToday() }),
          fileName(name))}>Export spares plan (CSV)</button>
      </div>
    </>
  );
}

// The rule the figures for the whole forecast follow. A repair pool has none: it isn't bought by the year.
function YearRule({ year, fitToo, pool }) {
  if (!year) return null;
  const chance = "That range is chance only, taking the model as right; the forecast’s likely range at the top adds the fit’s uncertainty.";
  if (pool) return fitToo ? <p className="text-muted">{chance}</p> : null;
  return (
    <p className="text-muted">{year.rule} The high case uses the top of the demand’s {LEVEL_TEXT} two-sided range, and never less than the expected.
      {fitToo && ` ${chance}`}</p>
  );
}
