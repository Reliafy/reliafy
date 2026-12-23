import { useEffect, useState } from "react";
import Field from "./ui/Field.jsx";
import { TextInput } from "./ui/Controls.jsx";
import ChoiceChips from "./ui/ChoiceChips.jsx";
import Select from "./Select.jsx";
import { getDegradationModel, listDegradationModels } from "../api.js";
import { linkedWearId, wearEcho, wearFromSaved, wearModel } from "../wear.js";
import { InlineError } from "./ui/Callout.jsx";

// A wear-process block's model in the block dialog: wear that builds up in random steps until it
// reaches a limit (a liner worn to 12 mm). Gamma: the wear only grows (shape per unit of time, rate
// per unit of wear); Wiener: it can dip (drift and spread). Its measured wear today goes in the
// Calculator's As of now. Emits the block model (wear.js) or null while it's incomplete.
// "From a saved model" fills it from a wear process fitted on the Degradation page and links the
// block to it (the diagram then follows the model when it is refitted); typing a value unlinks it.
// `onPosition`: on a position's Add a life model panel, where a saved model is assigned from the
// Assign list and there is no Calculator: the saved-model picker and the As of now line are left out.
export default function WearFields({ value, onChange, unit = "", onPosition = false }) {
  const init = value?.kind === "wear" ? value : null;
  const [process, setProcess] = useState(init?.process || "gamma");
  const [a, setA] = useState(init ? String(init.process === "wiener" ? init.mu : init.alpha) : "");
  const [b, setB] = useState(init ? String(init.process === "wiener" ? init.sigma : init.beta) : "");
  const [threshold, setThreshold] = useState(init?.threshold != null ? String(init.threshold) : "");
  const [y0, setY0] = useState(init?.y0 ? String(init.y0) : "");
  const [levelUnit, setLevelUnit] = useState(init?.level_unit || "");
  const [timeUnit, setTimeUnit] = useState(init?.unit || unit);
  const [linked, setLinked] = useState(() => (linkedWearId(init) ? { id: linkedWearId(init), name: init.name } : null));
  const [saved, setSaved] = useState([]); // the saved wear-process models the viewer can pick
  const [pickError, setPickError] = useState(null);
  useEffect(() => {
    let live = true;
    if (onPosition) return undefined;
    listDegradationModels()
      .then((d) => live && setSaved((d.models || d || []).filter((m) => m.process)))
      .catch(() => {});
    return () => { live = false; };
  }, [onPosition]);

  useEffect(() => { if (onPosition) setTimeUnit(unit); }, [onPosition, unit]); // the panel's Unit is its clock

  const emit = (next) => {
    setLinked(null); // a typed value: the block's own numbers from now on
    const m = wearModel({ process, a, b, threshold, y0, unit: timeUnit, levelUnit, ...next });
    onChange(m && !m.error ? m : null);
  };
  const pickSaved = async (id) => {
    setPickError(null);
    if (!id) return;
    try {
      const doc = await getDegradationModel(id);
      const m = wearFromSaved(id, doc.name, doc.results);
      if (!m) { setPickError("That model isn't a wear process."); return; }
      const gamma = m.process === "gamma";
      setProcess(m.process);
      setA(String(gamma ? m.alpha : m.mu));
      setB(String(gamma ? m.beta : m.sigma));
      setThreshold(String(m.threshold));
      setY0(m.y0 ? String(m.y0) : "");
      setLevelUnit(m.level_unit || "");
      setTimeUnit(m.unit || timeUnit);
      setLinked({ id, name: doc.name });
      onChange(m);
    } catch (err) {
      setPickError(err.message);
    }
  };
  const model = wearModel({ process, a, b, threshold, y0, unit: timeUnit, levelUnit });
  const per = String(timeUnit || "unit of time").toLowerCase().replace(/s$/, "");
  const lu = levelUnit || "of wear";
  const gamma = process === "gamma";
  return (
    <div className="picker">
      {saved.length > 0 && (
        <Field size="compact" label="From a saved model" optional
               help="A gamma or Wiener wear process fitted on the Degradation page. The block follows it if it is refitted.">
          <Select value={linked?.id || ""} onChange={pickSaved} placeholder="Type the numbers below, or pick one"
                  options={[{ value: "", label: "None: type the numbers below" },
                            ...saved.map((m) => ({ value: m.id, label: m.name, hint: m.path_model || undefined, savedAt: m.created_at }))]} />
        </Field>
      )}
      {linked && <p className="text-muted">Linked to “{linked.name}”: its numbers fill the fields below. Change one to use your own instead.</p>}
      {pickError && <InlineError>{pickError}</InlineError>}
      <Field size="compact" label="How it wears" as="fieldset">
        <ChoiceChips label="How it wears" value={process}
                     onChange={(v) => { const p = v || "gamma"; setProcess(p); emit({ process: p }); }}
                     options={[{ value: "gamma", label: "Only grows (gamma)" }, { value: "wiener", label: "Can dip (Wiener)" }]} />
      </Field>
      <div className="param-fields">
        <Field size="compact" label={gamma ? `Shape per ${per} (α)` : `Drift per ${per} (μ)`}>
          <TextInput inputMode="decimal" value={a} placeholder={gamma ? "e.g. 1.2" : "e.g. 0.3"}
                     onChange={(e) => { setA(e.target.value); emit({ a: e.target.value }); }} />
        </Field>
        <Field size="compact" label={gamma ? `Rate per ${lu} (β)` : `Spread (σ)`}>
          <TextInput inputMode="decimal" value={b} placeholder={gamma ? "e.g. 4" : "e.g. 0.2"}
                     onChange={(e) => { setB(e.target.value); emit({ b: e.target.value }); }} />
        </Field>
      </div>
      <div className="param-fields">
        <Field size="compact" label="Fails at (wear limit)">
          <TextInput inputMode="decimal" value={threshold} placeholder="e.g. 12"
                     onChange={(e) => { setThreshold(e.target.value); emit({ threshold: e.target.value }); }} />
        </Field>
        <Field size="compact" label="Wear unit" optional>
          <TextInput value={levelUnit} placeholder="e.g. mm" maxLength={20}
                     onChange={(e) => { setLevelUnit(e.target.value); emit({ levelUnit: e.target.value }); }} />
        </Field>
        <Field size="compact" label="A new part's wear" optional>
          <TextInput inputMode="decimal" value={y0} placeholder="0"
                     onChange={(e) => { setY0(e.target.value); emit({ y0: e.target.value }); }} />
        </Field>
      </div>
      {model?.error && <InlineError>{model.error}</InlineError>}
      {model && !model.error && <p className="rbd-dlg-echo text-muted sm">{wearEcho(model)}</p>}
      {!onPosition && (
        <p className="text-muted">
          Its wear measured today goes in the Calculator’s As of now (Measured): its life is then from that
          reading, not its age.
        </p>
      )}
    </div>
  );
}
