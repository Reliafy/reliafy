import { unitInText } from "./unitText.js";
import Field from "./ui/Field.jsx";
import { TextInput } from "./ui/Controls.jsx";

// The time unit of a Strategy tool's model: shown, not asked for, when the
// model has one (a saved model brings its unit); a field only when it hasn't
// (parameters typed in), so results always carry the model's unit. The field
// starts empty and is required: no default, since a model fitted in days read
// as hours gives an answer 24 times too short.
export default function StrategyUnit({ model, unit, onUnit }) {
  if (model?.unit) {
    return (
      <div className="calc-t">
        <span>Unit</span>
        <span className="strategy-unit-fixed" title="The model's time unit" style={{ color: "var(--text)", fontSize: "var(--fs-14)", padding: "0.45rem 0" }}>{unitInText(model.unit)} (the model's)</span>
      </div>
    );
  }
  return (
    <Field label="Unit of the model's times">
      <TextInput placeholder="e.g. days" required aria-required="true" value={unit}
                 onChange={(e) => onUnit(e.target.value)} />
    </Field>
  );
}
