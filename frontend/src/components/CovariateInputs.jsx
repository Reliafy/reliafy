import Field from "./ui/Field.jsx";
import { Checkbox, Select, TextInput } from "./ui/Controls.jsx";
import { ROLES, TEMPERATURE_UNITS, defaultText, groupInputs, joinTemperature, limitProblem, limitText, neededInputs,
  splitTemperature } from "../covariate.js";
import "./CovariateCalculator.css";

// A covariate model's inputs, grouped Design / Use / Environment: the one input component for
// every library record's covariates (a pipe's length, the clock and running hours, the demands a
// year, a handbook part's environment and quality, NSWC-11's conditions, a component's demands and
// hours), accelerated life and proportional-hazards models, wherever they're set (a record's or
// component's Try it, Use as a model…, a prior in the Fit dialog, a prediction line's Conditions…,
// fixing them at a position, an RBD block). An input another one's value makes unnecessary
// (``needed_if``: running hours when the clock is the record's own; ``needed_when``: a winding's
// temperature rise while its insulation class isn't known) isn't shown.
// Each shows its unit, its default (and where that comes from) and its limits; a value past a
// limit says which, and the page, as it's typed. Options add what a place needs:
//
//   inputs, values {key: text}, onChange(values), idPrefix
//   fix      {fixed: {key: true}, onFix(key, on)}: a "Fix at this position" tick on each
//   onRole   (key, role): what each one is, for a model that doesn't say (ALT, PH)
//   sources  {key: {from, words}}: where a value came from when it isn't typed here (an RBD block)
//   conditions [{name, role, unit, value}] with map {key: name} and onMap(key, name): take the
//            diagram's value of another name
//   readOnly true: shown, not changed
//   extra    (input) => what goes under an input's field (a mission phase: the blocks it feeds and
//            their own values)
//   bare     the inputs alone, not grouped under Design / Use / Environment (one block's override)

export default function CovariateInputs({
  inputs = [], values = {}, onChange, idPrefix = "cov", fix = null, onRole = null, sources = null, conditions = null,
  map = {}, onMap = null, readOnly = false, extra = null, bare = false,
}) {
  const set = (key, v) => onChange?.({ ...values, [key]: v });
  const shown = neededInputs(inputs, values);
  const groups = bare ? [{ role: "all", label: "", what: "", inputs: shown }] : groupInputs(shown);
  return (
    <div className={"cov-inputs" + (bare ? " cov-bare" : "")}>
      {groups.map((g) => (
        <fieldset key={g.role} className="cov-group">
          {!bare && <legend className="cov-legend">{g.label}</legend>}
          {g.what && <p className="cov-what">{g.what}</p>}
          <div className="cov-grid">
            {g.inputs.map((i) => {
              const id = `${idPrefix}-${i.key.replace(/[^A-Za-z0-9_-]/g, "-")}`;
              const raw = values[i.key] ?? "";
              const fixedHere = fix ? !!fix.fixed?.[i.key] : true;
              const prob = limitProblem(i, raw);
              const from = sources?.[i.key];
              const help = [
                prob?.severity === "warn" ? prob.text : null,
                String(raw).trim() === "" && from ? `Using ${from.value != null ? `${from.value} from ` : ""}${from.words}` : null,
                i.default == null ? (String(raw).trim() === "" && !from ? "Needed: no default" : "") : defaultText(i),
                limitText(i),
              ].filter(Boolean).join(" · ");
              const label = `${i.label}${i.symbol ? ` (${i.symbol})` : ""}${i.group ? ` · ${i.group}` : ""}`;
              const off = readOnly || (fix && !fixedHere);
              return (
                <div key={i.key} className={"cov-cell" + (fix && !fixedHere ? " is-open" : "")}>
                  <Field id={id} label={label} help={help} error={prob?.severity === "refuse" && !off ? prob.text : null}
                         className={"cov-field" + (prob?.severity === "warn" ? " cov-warn" : "")}>
                    {i.kind === "choice" ? (
                      <Select value={raw === "" ? (i.default ?? "") : raw} disabled={off} onChange={(e) => set(i.key, e.target.value)}>
                        {i.default == null && <option value="">Choose…</option>}
                        {(i.choices || []).map((c) => <option key={c.code} value={c.code}>{c.label}</option>)}
                      </Select>
                    ) : i.temperature ? (
                      <TemperatureInput input={i} value={raw} disabled={off} onChange={(v) => set(i.key, v)}
                                        placeholder={from?.value != null ? String(from.value) : i.default != null ? String(i.default) : "Needed"} />
                    ) : (
                      <span className="cov-num">
                        <TextInput inputMode="decimal" value={raw} disabled={off}
                                   placeholder={from?.value != null ? String(from.value) : i.default != null ? String(i.default) : "Needed"}
                                   onChange={(e) => set(i.key, e.target.value)} />
                        {i.unit ? <span className="cov-unit">{i.unit}</span> : null}
                      </span>
                    )}
                  </Field>
                  {(fix || onRole || (onMap && conditions?.length)) && (
                    <div className="cov-extra">
                      {fix && (
                        <Checkbox className="cov-fix" checked={fixedHere} disabled={readOnly}
                                  aria-label={`Fix ${i.label} at this position`}
                                  onChange={(e) => fix.onFix(i.key, e.target.checked)}
                                  label="Fix at this position" />
                      )}
                      {onRole && (
                        <Select className="cov-role" aria-label={`What ${i.label} is`} value={i.role} disabled={readOnly}
                                onChange={(e) => onRole(i.key, e.target.value)}>
                          {ROLES.map((r) => <option key={r.role} value={r.role}>{r.label}</option>)}
                        </Select>
                      )}
                      {onMap && conditions?.length > 0 && (
                        <Select className="cov-map" aria-label={`Diagram value for ${i.label}`} value={map[i.key] || ""}
                                disabled={readOnly} onChange={(e) => onMap(i.key, e.target.value)}>
                          <option value="">Diagram value: matched by name</option>
                          {conditions.map((c) => <option key={c.name} value={c.name}>Diagram: {c.name}{c.unit ? ` (${c.unit})` : ""}</option>)}
                        </Select>
                      )}
                    </div>
                  )}
                  {extra?.(i)}
                </div>
              );
            })}
          </div>
        </fieldset>
      ))}
    </div>
  );
}


// A temperature an accelerated life model was fitted on in kelvin: the number, and its unit beside it
// (°C, K or °F; a new value starts in the unit the model's data were typed in). Stored as text: a number
// alone is kelvin; "40 °C" carries its unit, and the server converts it.
export function TemperatureInput({ input, value, onChange, disabled = false, placeholder = "", label = null }) {
  const { num, unit } = splitTemperature(value, input.entered_unit || "K");
  return (
    <span className="cov-num">
      <TextInput inputMode="decimal" value={num} disabled={disabled} placeholder={placeholder}
                 aria-label={label || undefined} onChange={(e) => onChange(joinTemperature(e.target.value, unit))} />
      <Select className="cov-temp-unit" aria-label={`Unit of ${input.label || input.name || "the temperature"}`}
              value={unit} disabled={disabled} onChange={(e) => onChange(joinTemperature(num, e.target.value))}>
        {(input.units || TEMPERATURE_UNITS).map((u) => <option key={u} value={u}>{u}</option>)}
      </Select>
    </span>
  );
}
