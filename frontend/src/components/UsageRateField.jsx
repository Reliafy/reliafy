import { useState } from "react";
import Field from "./ui/Field.jsx";
import { TextInput } from "./ui/Controls.jsx";
import { formatNumber } from "../format.js";
import { rateWords, usageRate } from "../unitConvert.js";

// A block's usage rate (#904): how many of its model's units (cycles, landings, starts) it uses
// per unit of the diagram's time, so its life is put on the diagram's clock (30 cycles per hour:
// 3,000 cycles is 100 hours). Shown in the block dialog when the model counts in another kind of
// unit from the diagram's. Typed as a number above 0; until it is one, the block carries no rate
// and the diagram isn't worked out (never read as if its cycles were hours).
export default function UsageRateField({ model, unit, onChange }) {
  const w = rateWords(model.unit, unit);
  const [box, setBox] = useState(usageRate(model) != null ? String(usageRate(model)) : "");
  const [error, setError] = useState(null);
  const apply = (text) => {
    setBox(text);
    const t = String(text).trim();
    const v = Number(t);
    const ok = t !== "" && Number.isFinite(v) && v > 0;
    setError(ok || !t ? null : `Enter how many ${w.from} it uses per ${w.per}: a number above 0.`);
    const { usage_rate: _old, ...rest } = model;
    onChange(ok ? { ...rest, usage_rate: v } : rest);
  };
  const rate = usageRate(model);
  const help = rate != null
    ? `${formatNumber(rate)} ${w.from} per ${w.per}: its life in ${w.from} is put on the diagram's ${w.to}.`
    : `It's fitted in ${w.from} and this diagram counts in ${w.to}. Set how many ${w.from} it uses per ${w.per}: nothing is worked out until you do.`;
  return (
    <Field label={w.label} help={error ? null : help} error={error}>
      <TextInput inputMode="decimal" value={box} placeholder="e.g. 30" onChange={(e) => apply(e.target.value)} />
    </Field>
  );
}
