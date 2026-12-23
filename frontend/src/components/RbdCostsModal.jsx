import { useState } from "react";
import FormModal from "./ui/FormModal.jsx";
import { unitInText } from "./unitText.js";
import { costLabel, workspaceCurrency } from "../money.js";
import { InlineError } from "./ui/Callout.jsx";
import Field from "./ui/Field.jsx";
import { TextInput } from "./ui/Controls.jsx";
import { hoursPerUnit } from "./rbdModelText.js";
import { formatNumber } from "../format.js";
import { contractFieldsMissing, costsFromForm, isBlank, nonNegative } from "../rbdCostsForm.js";

// Diagram-level costs of a repairable RBD (#99): what an hour (unit) of system
// downtime costs — lost production — and how long the system is owned, for the
// total cost of ownership, and the discount rate (% a year) that makes that
// total a present value (#219). Stored as graph.costs = {downtime_rate,
// horizon, discount_rate, downtime_threshold, contract}; all optional. Block costs are set on each
// block. The downtime threshold and the availability contract (gap 4.6) are priced on the
// Calculator's simulation: the chance a window has more downtime than the threshold, and the chance
// a contract period meets its target with the expected penalty (rbdCostsForm.js checks them).
// A discount rate is % a year, so the diagram's unit must be a calendar one.
const CALENDAR = /^(s|secs?|seconds?|mins?|minutes?|h|hrs?|hours?|d|days?|wks?|weeks?|mo|mths?|months?|y|yrs?|years?)$/i;

// ``only="contract"``: opened from the Calculator to check a guaranteed availability: the contract's
// fields alone, the other costs kept as they are. ``capacities``: the blocks have them, so the target is
// counted on output as well as on hours, and the window says so.
export default function RbdCostsModal({ initial, unit, onClose, onSubmit, only = null, capacities = false }) {
  const [rate, setRate] = useState(initial?.downtime_rate ?? "");
  const [horizon, setHorizon] = useState(initial?.horizon ?? "");
  const [discount, setDiscount] = useState(initial?.discount_rate ?? "");
  const [threshold, setThreshold] = useState(initial?.downtime_threshold ?? "");
  const [contract, setContract] = useState(() => ({ ...(initial?.contract || {}) }));
  const setTerm = (k) => (e) => setContract((c) => ({ ...c, [k]: e.target.value }));
  const u = unit ? unit.replace(/s$/, "") : "time unit";
  const rateOk = isBlank(rate) || (Number.isFinite(Number(rate)) && Number(rate) >= 0);
  const horizonOk = isBlank(horizon) || (Number.isFinite(Number(horizon)) && Number(horizon) > 0);
  const discountOk = isBlank(discount) || (Number.isFinite(Number(discount)) && Number(discount) >= 0 && Number(discount) <= 100);
  const discounted = !isBlank(discount) && Number(discount) > 0;
  const calendarOk = !discounted || CALENDAR.test(String(unit || "").trim());
  const thresholdOk = nonNegative(threshold);
  const contractMissing = contractFieldsMissing(contract);
  const valid = rateOk && horizonOk && discountOk && calendarOk && thresholdOk && !contractMissing;

  // A 30-day month in the diagram's unit, for the period's help ("e.g. 720 for a 30-day month").
  const hpu = hoursPerUnit(unit);
  const month = hpu ? formatNumber(720 / hpu, { sig: 4 }) : null;
  const target = only === "contract";

  const submit = () => onSubmit(costsFromForm({ rate, horizon, discount, threshold, contract }));

  return (
    <FormModal title={!target ? "Diagram costs" : capacities ? "Guaranteed output or availability" : "Guaranteed availability"} submitLabel={target ? "Set target" : "Set costs"} canSubmit={valid}
               missing={valid ? null : `Fix the ${target ? "figures" : "costs"} listed above to set them.`}
               note={target ? "Then run the simulation, which counts the periods." : "Block costs: double-click a block."}
               onClose={onClose} onSubmit={submit}>
      {!target && <>
      <p className="text-muted mt-0">
        Price the system's downtime to weigh repairs, maintenance and spare units against the
        production they save. Costs are in {workspaceCurrency()} (set under Settings › Currency); with a discount rate the total
        cost of ownership is a present value.
      </p>
      <div className="param-fields">
        <Field label={costLabel("System downtime cost", workspaceCurrency())} title="Charged for every unit of time the whole system is down (lost production)." help={`per ${u} the system is down`} size="compact">
          <TextInput type="number" inputMode="decimal" step="any" min="0" value={rate} placeholder="—" onChange={(e) => setRate(e.target.value)} />
        </Field>
        <Field label="Ownership horizon" title="How long the system is owned: the total cost of ownership is purchase prices + running cost over this long. Blank uses the simulated window." help={`${unit || "time"} · e.g. 87600 h = 10 years`} size="compact">
          <TextInput type="number" inputMode="decimal" step="any" min="0" value={horizon} placeholder="—" onChange={(e) => setHorizon(e.target.value)} />
        </Field>
        <Field label="Discount rate" title="Makes the total cost of ownership a present value: purchases at the start, running costs discounted continuously over the horizon. Converted to the diagram's time unit. Blank or 0: undiscounted." help="% a year · e.g. 7" size="compact">
          <TextInput type="number" inputMode="decimal" step="any" min="0" max="100" value={discount} placeholder="—" onChange={(e) => setDiscount(e.target.value)} />
        </Field>
        <Field label="Downtime threshold" title="The Calculator's simulation gives the chance a window has more system downtime than this." help={`${unit || "time"} per window · e.g. 24`} size="compact">
          <TextInput type="number" inputMode="decimal" step="any" min="0" value={threshold} placeholder="—" onChange={(e) => setThreshold(e.target.value)} />
        </Field>
      </div>
      <div className="ds-section-h mt-3">Availability contract</div>
      </>}
      <p className="text-muted sm mt-0">
        A target {capacities ? "" : "availability "}over each period (a contract month, say), with an optional penalty for every
        percentage point short. The Calculator's simulation gives the chance a period meets it and the chance it
        falls below, and the expected penalty when there is one. All optional.
      </p>
      <p className="text-muted sm mt-0">
        {capacities
          ? "The blocks have capacities, so the target is counted twice: by output, the share of the demand (or of the full output) a period delivers, and by hours, where any output counts as up. The penalty and bonus go by hours."
          : "The target is the share of the hours the system is up."}
      </p>
      <div className="param-fields">
        <Field label={capacities ? "Target output or availability" : "Target availability"} help={capacities ? "% of the output, and of the hours · e.g. 95" : "% of the hours up · e.g. 95"} size="compact">
          <TextInput type="number" inputMode="decimal" step="any" min="0" max="100" value={contract.target ?? ""} placeholder="—" onChange={setTerm("target")} />
        </Field>
        <Field label={costLabel("Penalty per point short", workspaceCurrency())} help="optional: per percentage point, per period" size="compact">
          <TextInput type="number" inputMode="decimal" step="any" min="0" value={contract.penalty_per_point ?? ""} placeholder="—" onChange={setTerm("penalty_per_point")} />
        </Field>
        <Field label={costLabel("Bonus per point over", workspaceCurrency())} help="optional" size="compact">
          <TextInput type="number" inputMode="decimal" step="any" min="0" value={contract.bonus_per_point ?? ""} placeholder="—" onChange={setTerm("bonus_per_point")} />
        </Field>
        <Field label={costLabel("Cap per period", workspaceCurrency())} help="optional: the most one period can charge or pay" size="compact">
          <TextInput type="number" inputMode="decimal" step="any" min="0" value={contract.cap ?? ""} placeholder="—" onChange={setTerm("cap")} />
        </Field>
        <Field label="Contract period" help={`${unit || "time"}${month ? ` · e.g. ${month} for a 30-day month` : ""} · blank: the Calculator's window`} size="compact">
          <TextInput type="number" inputMode="decimal" step="any" min="0" value={contract.period ?? ""} placeholder="—" onChange={setTerm("period")} />
        </Field>
      </div>
      {!valid && (
        <InlineError as="ul">
          {!rateOk && <li>The downtime cost must be a non-negative number.</li>}
          {!horizonOk && <li>The horizon must be a positive number.</li>}
          {!discountOk && <li>The discount rate must be a percentage a year, from 0 to 100.</li>}
          {!thresholdOk && <li>The downtime threshold must be a non-negative number.</li>}
          {contractMissing && <li>{contractMissing}</li>}
          {discountOk && !calendarOk && (
            <li>A discount rate is a percentage a year, so it needs the diagram in a calendar time unit
              (hours, days, weeks, months or years){unit ? `, not ${unitInText(unit)}` : ""}.</li>
          )}
        </InlineError>
      )}
    </FormModal>
  );
}
