import { useState } from "react";
import Field from "./ui/Field.jsx";
import { TextInput } from "./ui/Controls.jsx";
import ChoiceChips from "./ui/ChoiceChips.jsx";
import { wearEcho, wearModel } from "../wear.js";

// A wear-process block's model in the block dialog: wear that builds up in random steps until it
// reaches a limit (a liner worn to 12 mm). Gamma: the wear only grows (shape per unit of time, rate
// per unit of wear); Wiener: it can dip (drift and spread). Its measured wear today goes in the
// Calculator's As of now. Emits the block model (wear.js) or null while it's incomplete.
export default function WearFields({ value, onChange, unit = "" }) {
  const init = value?.kind === "wear" ? value : null;
  const [process, setProcess] = useState(init?.process || "gamma");
  const [a, setA] = useState(init ? String(init.process === "wiener" ? init.mu : init.alpha) : "");
  const [b, setB] = useState(init ? String(init.process === "wiener" ? init.sigma : init.beta) : "");
  const [threshold, setThreshold] = useState(init?.threshold != null ? String(init.threshold) : "");
  const [y0, setY0] = useState(init?.y0 ? String(init.y0) : "");
  const [levelUnit, setLevelUnit] = useState(init?.level_unit || "");
  const timeUnit = init?.unit || unit;

  const emit = (next) => {
    const m = wearModel({ process, a, b, threshold, y0, unit: timeUnit, levelUnit, ...next });
    onChange(m && !m.error ? m : null);
  };
  const model = wearModel({ process, a, b, threshold, y0, unit: timeUnit, levelUnit });
  const per = String(timeUnit || "unit of time").toLowerCase().replace(/s$/, "");
  const lu = levelUnit || "of wear";
  const gamma = process === "gamma";
  return (
    <div className="picker">
      <Field label="How it wears" as="fieldset">
        <ChoiceChips label="How it wears" value={process}
                     onChange={(v) => { const p = v || "gamma"; setProcess(p); emit({ process: p }); }}
                     options={[{ value: "gamma", label: "Only grows (gamma)" }, { value: "wiener", label: "Can dip (Wiener)" }]} />
      </Field>
      <div className="param-fields">
        <Field label={gamma ? `Shape per ${per} (α)` : `Drift per ${per} (μ)`}>
          <TextInput inputMode="decimal" value={a} placeholder={gamma ? "e.g. 1.2" : "e.g. 0.3"}
                     onChange={(e) => { setA(e.target.value); emit({ a: e.target.value }); }} />
        </Field>
        <Field label={gamma ? `Rate per ${lu} (β)` : `Spread (σ)`}>
          <TextInput inputMode="decimal" value={b} placeholder={gamma ? "e.g. 4" : "e.g. 0.2"}
                     onChange={(e) => { setB(e.target.value); emit({ b: e.target.value }); }} />
        </Field>
      </div>
      <div className="param-fields">
        <Field label="Fails at (wear limit)">
          <TextInput inputMode="decimal" value={threshold} placeholder="e.g. 12"
                     onChange={(e) => { setThreshold(e.target.value); emit({ threshold: e.target.value }); }} />
        </Field>
        <Field label="Wear unit" optional>
          <TextInput value={levelUnit} placeholder="e.g. mm" maxLength={20}
                     onChange={(e) => { setLevelUnit(e.target.value); emit({ levelUnit: e.target.value }); }} />
        </Field>
        <Field label="A new part's wear" optional>
          <TextInput inputMode="decimal" value={y0} placeholder="0"
                     onChange={(e) => { setY0(e.target.value); emit({ y0: e.target.value }); }} />
        </Field>
      </div>
      {model?.error && <p className="rbd-dlg-echo is-error" role="alert">{model.error}</p>}
      {model && !model.error && <p className="rbd-dlg-echo">{wearEcho(model)}</p>}
      <p className="muted-line">
        Its wear measured today goes in the Calculator’s As of now (Measured): its life is then from that
        reading, not its age.
      </p>
    </div>
  );
}
