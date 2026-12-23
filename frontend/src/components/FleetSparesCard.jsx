// A fleet forecast's spares answer (#31, #297): the replacement part's lead time
// and service level (saved with the fleet, in its periods) give how many to hold,
// when to reorder and the chance the stock in hand runs out, read off the
// forecast's own distribution.
import { Link } from "react-router-dom";
import { formatNumber } from "../format.js";
import { LEVEL_TEXT } from "../levels.js";
import { costLabel, workspaceCurrency } from "../money.js";
import Card, { CardHeader } from "./ui/Card.jsx";
import SparesAnswer from "./SparesAnswer.jsx";
import SparesWhatIf from "./SparesWhatIf.jsx";
import { LENGTH_UNITS, SERVICE_LEVELS, fleetSparesCsv, leadTimeHint, lengthUnit, levelText, overText, saveText } from "../sparesPlan.js";
import { Checkbox, Select, TextInput } from "./ui/Controls.jsx";
import Field from "./ui/Field.jsx";
import QuantityInput from "./ui/QuantityInput.jsx";
import Fold from "./ui/Fold.jsx";
import { workspaceToday } from "../workspaceDate.js";

const blank = (v) => v === null || v === undefined || v === "";
const fileName = (name) => `${String(name).replace(/[^\w\- ]+/g, "").trim() || "fleet"} — spares plan.csv`;

// A fleet's spares question and answer: the replacement part's lead time and
// service level (saved with the fleet, in its periods) → how many to hold.
// `runWord`: what updates the answer (null: it follows the inputs as you type, the quick tool; "Save & forecast" on a saved fleet; "Forecast" on the quick,
// unsaved forecast tool). `ownUnits`: each length of time is typed in a unit of its own (the quick tool), not
// in the forecast's periods. `first`: nothing is worked out yet, the fields filled in with the items.
export default function FleetSparesCard({ fleet, settings, forecast, readOnly, dirty, onChange, runWord = "Save & forecast", ownUnits = false, first = false }) {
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
  // A length of time: in its own unit beside the number, or in the fleet's periods.
  const length = (key, text, extra = {}) => {
    if (!ownUnits) return field(key, `${text} (${label})`, extra, label);
    const unit = lengthUnit(sp, key);
    return (
      <Field label={text} className="fleet-fld-spares">
        <QuantityInput label={text} min="0" units={LENGTH_UNITS} unit={unit} value={sp[key] ?? ""} {...extra}
                       onChange={(v) => onChange({ ...sp, [key]: v === "" ? null : v, [`${key}_unit`]: unit })}
                       onUnitChange={(u) => onChange({ ...sp, [`${key}_unit`]: u })} />
      </Field>
    );
  };
  const leadHint = ownUnits ? "" : leadTimeHint(sp.lead_time, label);
  const ok = answer?.status === "ok";
  const over = overText(answer?.repairable, answer?.review);
  return (
    <Card className="mt-4" data-testid="fleet-spares">
      <CardHeader title="Spares: how many to hold"
                  subtitle={sp.repairable
                    ? "For a part that's repaired: the pool that covers the repair turnaround at your service level, from this forecast's own distribution."
                    : "For the replacement part: the stock that covers the lead time at your service level, from this forecast's own distribution."} />
      {/* First: it decides whether a lead time or a repair turnaround is asked for. */}
      <Checkbox checked={!!sp.repairable} disabled={readOnly}
                onChange={(e) => set("repairable", e.target.checked || null)}
                label="Repairable: failed ones are repaired and come back" />
      <div className="row mb-4 mt-2" style={{ gap: "0.8rem", alignItems: "flex-end", flexWrap: "wrap" }}>
        {sp.repairable ? length("turnaround", "Repair turnaround", { placeholder: first ? "" : "required", chars: 9 })
          : length("lead_time", "Lead time", { placeholder: first ? "" : "required", chars: 9 })}
        <Field label="Service level" className="fleet-fld-spares">
          <Select value={sp.service_level ?? ""} disabled={readOnly}
                  onChange={(e) => set("service_level", e.target.value === "" ? "" : Number(e.target.value))}>
            <option value="">95% (default)</option>
            {SERVICE_LEVELS.map((l) => <option key={l} value={l}>{levelText(l)}</option>)}
          </Select>
        </Field>
        {!sp.repairable && length("review", "Review every", { placeholder: "0" })}
        {field("per_failure", "Parts per failure", { placeholder: "1" }, "parts")}
        {field("stock", "In stock now", {}, "parts")}
        {field("unit_cost", costLabel("Cost each", workspaceCurrency()))}
      </div>
      {!readOnly && leadHint && !sp.repairable && <p className="text-muted mt-0 mb-3" data-testid="fleet-spares-lead-hint">Lead time: {leadHint}.</p>}
      {dirty && runWord && <p className="text-muted">{first ? `Optional: set ${sp.repairable ? "how long a repair takes" : "the lead time"} and it's worked out with the forecast, on ${runWord}.` : `${runWord} to update the answer.`}</p>}
      {!dirty && !answer && (
        <p className="text-muted">Set {sp.repairable ? "how long a repair takes" : "the replacement part’s lead time"}{runWord ? <>, then {runWord}</> : ": the answer follows"}.</p>
      )}
      {answer && !ok && <p className="text-muted">{answer.summary || answer.reason}</p>}
      {ok && (
        <>
          <SparesAnswer forecast={forecast}>
            {answer.year && !answer.repairable && answer.year.buy == null && answer.year.order_now == null && (
              <p className="text-muted">Enter what’s in stock now to see what to order and buy.</p>
            )}
            <SparesWhatIf curve={answer.risk_curve} over={over} initial={answer.hold} idPrefix="fleet" />
          </SparesAnswer>
          <div className="mt-2">
            <button className="secondary" onClick={() => saveText(fleetSparesCsv(answer, { fleet: fleet.name, periodLabel: label, today: workspaceToday() }),
              fileName(fleet.name))}>Export spares plan (CSV)</button>
          </div>
          <p className="text-muted sm mt-1 mb-0">{answer.basis} {answer.repairable ? "One site: every unit sent for repair comes back." : ""}</p>
        </>
      )}
      {/* There before an answer too: which tool to use is asked first. */}
      <Fold className="mt-2" title={ok ? "When to use this, and how it's worked out" : "When to use this"}>
        <p className="text-muted fleet-spares-use mt-0" data-testid="fleet-spares-when-to-use">
          Use this for a fleet of individual items with known ages and a life model, with a lead time. For a stream of
          replacements counted as one process, such as a fleet&apos;s replacements against fleet hours, open
          a <Link to="/models/recurrent">repairable model</Link>&apos;s Calculator and enter a start under
          Over a window: it gives the stock to hold for that window.
        </p>
        {ok && <YearRule year={answer.year} fitToo={!!forecast.fit_uncertainty} pool={!!answer.repairable} />}
      </Fold>
    </Card>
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
