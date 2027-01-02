// One field of the spares question (how many to hold): the lead time, the service level, the stock in hand and
// the rest. A fleet forecast's spares card asks them in its own card, the quick Spares forecast among its
// inputs; both keep them in one settings object ({lead_time, service_level, review, per_failure, stock, unit_cost,
// repairable, turnaround}, sparesPlan.js), so the words, units and defaults are the same.
import { formatNumber } from "../format.js";
import { costLabel, workspaceCurrency } from "../money.js";
import { LENGTH_UNITS, SERVICE_LEVELS, lengthUnit, levelText } from "../sparesPlan.js";
import { Checkbox, Select, TextInput } from "./ui/Controls.jsx";
import Field from "./ui/Field.jsx";
import QuantityInput from "./ui/QuantityInput.jsx";

const blank = (v) => v === null || v === undefined || v === "";
const LENGTHS = { lead_time: "Lead time", review: "Review every", turnaround: "Repair turnaround" };
const COUNTS = { per_failure: "Parts per failure", stock: "In stock now" };

//   name         the setting the field fills
//   spares       the settings; `onChange` gets them whole
//   periodLabel  the forecast's periods, which a length of time is typed in unless `ownUnits`
//   ownUnits     each length of time has a unit of its own beside the number (days, weeks, months)
//   optional     marks the label; `help` goes under it
// Any other prop goes to the input (`placeholder`, `chars`).
export default function SparesField({ name, spares: sp, onChange, periodLabel = "periods", ownUnits = false, readOnly = false,
                                      className, optional = false, help = null, id, error = null, ...input }) {
  const set = (key, value) => onChange({ ...sp, [key]: value === "" ? null : value });
  if (name === "repairable") {
    return (
      <Checkbox checked={!!sp.repairable} disabled={readOnly} onChange={(e) => set("repairable", e.target.checked || null)}
                label="Repairable: failed ones are repaired and come back" />
    );
  }
  const frame = { className, optional, help, id, error };
  if (name === "service_level") {
    return (
      <Field label="Service level" {...frame}>
        <Select value={sp.service_level ?? ""} disabled={readOnly}
                onChange={(e) => set("service_level", e.target.value === "" ? "" : Number(e.target.value))}>
          <option value="">95% (default)</option>
          {SERVICE_LEVELS.map((l) => <option key={l} value={l}>{levelText(l)}</option>)}
        </Select>
      </Field>
    );
  }
  const shown = <span>{blank(sp[name]) ? "—" : formatNumber(sp[name], { sig: 6 })}</span>;
  if (LENGTHS[name] && ownUnits) {
    const unit = lengthUnit(sp, name);
    return (
      <Field label={LENGTHS[name]} {...frame}>
        <QuantityInput label={LENGTHS[name]} min="0" units={LENGTH_UNITS} unit={unit} value={sp[name] ?? ""} {...input}
                       onChange={(v) => onChange({ ...sp, [name]: v === "" ? null : v, [`${name}_unit`]: unit })}
                       onUnitChange={(u) => onChange({ ...sp, [`${name}_unit`]: u })} />
      </Field>
    );
  }
  const label = LENGTHS[name] ? `${LENGTHS[name]} (${periodLabel})` : COUNTS[name] || costLabel("Cost each", workspaceCurrency());
  const suffix = LENGTHS[name] ? periodLabel : COUNTS[name] ? "parts" : null;
  return (
    <Field label={label} {...frame}>
      {readOnly ? shown : suffix ? (
        <QuantityInput label={label} suffix={suffix} min="0" value={sp[name] ?? ""} onChange={(v) => set(name, v)} {...input} />
      ) : (
        <TextInput type="number" inputMode="decimal" min="0" step="any" value={sp[name] ?? ""} onChange={(e) => set(name, e.target.value)} {...input} />
      )}
    </Field>
  );
}
