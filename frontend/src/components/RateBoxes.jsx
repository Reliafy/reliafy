import Field from "./ui/Field.jsx";
import { TextInput } from "./ui/Controls.jsx";
import { workspaceCurrency } from "../money.js";

// The trades a task's labour uses with no rate yet: a box each, saved with the task (the Maintenance
// tab's task panel, and the RCM tab's).
export default function RateBoxes({ trades, rates, onRates, disabled }) {
  if (!trades.length) return null;
  return (
    <div className="mt-rates stack" role="group" aria-label="Trade rates">
      <p className="field-help">No rate yet for {trades.join(", ")}: an hourly rate prices that trade on every task.</p>
      {trades.map((t) => (
        <Field key={t} label={`${t} (${workspaceCurrency()} an hour)`} className="mt-rate">
          <TextInput type="number" min="0" step="any" inputMode="decimal" value={rates[t] ?? ""} disabled={disabled}
                     aria-label={`Hourly rate for ${t}`} onChange={(e) => onRates({ ...rates, [t]: e.target.value })} />
        </Field>
      ))}
    </div>
  );
}
