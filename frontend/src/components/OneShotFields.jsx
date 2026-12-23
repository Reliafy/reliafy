import { useEffect, useState } from "react";
import Field from "./ui/Field.jsx";
import { TextInput } from "./ui/Controls.jsx";
import PercentField from "./PercentField.jsx";
import { checkPercent } from "../percent.js";
import ChoiceChips from "./ui/ChoiceChips.jsx";
import Select from "./Select.jsx";
import { getModel, listModels } from "../api.js";
import { PER_MEASURES, RATE_UNITS, chanceText, demandsHow, oneShotEcho, oneShotModel, otherChance, savedOneShot } from "../oneShot.js";
import { formatBound } from "../format.js";

const TYPED = "";
// Whether the last figure typed was a chance of failing: the next block's is most likely the same.
let lastFails = false;

// A one-shot block's model in the block dialog: the chance it works each time it is called on (typed,
// or a saved per-demand fit, which keeps its one-sided bound from the test counts), and how often it
// is called on over the mission: once, a number of times, at a rate through time, or once per landing
// (start, cycle) each mission phase counts. Emits the block model (oneShot.js) or null while it's
// incomplete.
export default function OneShotFields({ value, onChange, unit = "" }) {
  const initial = value?.kind === "per_demand" ? value : null;
  const [savedList, setSavedList] = useState([]);
  const [savedId, setSavedId] = useState(initial?.source === "saved" ? initial.modelId : TYPED);
  const [saved, setSaved] = useState(initial?.source === "saved"
    ? { modelId: initial.modelId, name: initial.name, reliability: initial.reliability, bound: initial.bound } : null);
  // Typed as a chance of failing, it opens as one: 10 read back as "Works 90", and the next 20 typed
  // there meant 80% failing.
  const startsFails = initial?.typed_as === "fails" && initial.reliability < 1;
  // A chance of 1% or less keeps its % sign on reopening, so it isn't asked about as a fraction.
  const [chance, setChance] = useState(() => {
    if (!initial || initial.source === "saved") return "";
    const r = startsFails ? otherChance(chanceText(initial.reliability)) : chanceText(initial.reliability);
    return Number.parseFloat(r) > 1 ? r.replace("%", "") : r;
  });
  // Safety data gives a chance of failing (a PFD), a test a chance of working: either can be typed.
  const [fails, setFails] = useState(initial ? startsFails : lastFails);
  const [how, setHow] = useState(demandsHow(initial));
  const [count, setCount] = useState(initial?.demands != null ? String(initial.demands) : "");
  const [rate, setRate] = useState(initial?.demand_rate != null ? String(initial.demand_rate) : "");
  const [rateUnit, setRateUnit] = useState(initial?.demand_rate_unit || unit || "Hours");
  const [per, setPer] = useState(initial?.demands_per || PER_MEASURES[0]);

  useEffect(() => {
    listModels().then((d) => setSavedList((d.models || []).filter((m) => m.kind === "per_demand"))).catch(() => {});
  }, []);

  // The chance is a percentage (99.5 for 99.5%). A value of 1 or less asks "Did you mean 99.5%?"
  // and holds the block until answered (NET-J06: a 0–1 number was read silently).
  const usable = (text, asFails = fails) => (checkPercent(text, { allowMax: !asFails }).state !== "ok" ? "" : asFails ? otherChance(text) : text);
  const emit = (next) => {
    const s = { chance, fails, how, count, rate, rateUnit, per, saved, ...next };
    onChange(oneShotModel({ ...s, chance: usable(s.chance, s.fails) }));
  };
  // The other way round, the figure typed turns with it (98 works is 2 fails).
  const turn = (v) => {
    const f = v === "fails";
    if (f === fails) return;
    const text = checkPercent(chance).state === "ok" ? otherChance(chance) : "";
    const next = Number.parseFloat(text) > 1 ? text.replace("%", "") : text;
    lastFails = f;
    setFails(f);
    setChance(next);
    emit({ chance: next, fails: f });
  };
  const pickSaved = async (id) => {
    setSavedId(id);
    if (!id) {
      setSaved(null);
      emit({ saved: null });
      return;
    }
    try {
      const ref = savedOneShot({ ...(await getModel(id)), id });
      setSaved(ref);
      emit({ saved: ref });
    } catch {
      setSaved(null);
      onChange(null);
    }
  };

  const model = oneShotModel({ chance: usable(chance), fails, how, count, rate, rateUnit, per, saved });
  const perOptions = PER_MEASURES.includes(per) ? PER_MEASURES : [per, ...PER_MEASURES];

  const units = RATE_UNITS.includes(unit) || !unit ? RATE_UNITS : [unit, ...RATE_UNITS];
  const bound = saved?.bound;
  return (
    <div className="picker">
      {savedList.length > 0 && (
        <Field size="compact" label="Chance from" help={bound ? `Fitted from ${bound.demands ?? "its"} demands: `
          + `${formatBound(saved.reliability, { lower: bound.reliability_lower }, { side: "lower", level: bound.confidence, form: "sentence", fmt: chanceText })}, `
          + "carried into the system's answer." : "Type it, or pick a per-demand model fitted from test counts."}>
          <Select value={savedId} onChange={pickSaved} ariaLabel="Chance from"
                  options={[{ value: TYPED, label: "Typed here" },
                    ...savedList.map((m) => ({ value: m.id, label: m.name, hint: "Per demand", savedAt: m.created_at }))]} />
        </Field>
      )}
      {!saved && (
        <>
          <Field size="compact" label="Your figure is the chance it" as="fieldset">
            <ChoiceChips label="Your figure is the chance it" value={fails ? "fails" : "works"} onChange={turn}
                         options={[{ value: "works", label: "Works" }, { value: "fails", label: "Fails" }]} />
          </Field>
          <PercentField size="compact" label={fails ? "Chance it fails" : "Chance it works"} allowMax={!fails}
                        value={chance} placeholder={fails ? "e.g. 0.05" : "e.g. 99.95"}
                        hint="Over the whole mission, or each time it is called on: set which under Called on."
                        onChange={(v) => { setChance(v); emit({ chance: v }); }} />
        </>
      )}
      <Field size="compact" label="Called on" as="fieldset">
        <ChoiceChips label="Called on" value={how}
                     onChange={(v) => { const h = v || "once"; setHow(h); emit({ how: h }); }}
                     options={[{ value: "once", label: "Once, or for the mission" }, { value: "count", label: "A number of times" },
                       { value: "rate", label: "At a rate" }, { value: "per", label: "Once per…" }]} />
      </Field>
      {how === "per" && (
        <Field size="compact" label="Once per" help="In a mission, each phase's count of it is the block's demands there (a phase can still set its own).">
          <Select value={per} ariaLabel="Called on once per"
                  onChange={(u) => { setPer(u); emit({ per: u }); }}
                  options={perOptions.map((u) => ({ value: u, label: u.replace(/s$/, "").toLowerCase() }))} />
        </Field>
      )}
      {how === "count" && (
        <Field size="compact" label="Demands over the mission" help="Works on all of them: its chance to the power of this number.">
          <TextInput inputMode="numeric" value={count} placeholder="e.g. 42"
                     onChange={(e) => { setCount(e.target.value); emit({ count: e.target.value }); }} />
        </Field>
      )}
      {how === "rate" && (
        <div className="param-fields">
          <Field size="compact" label="Demands">
            <TextInput inputMode="decimal" value={rate} placeholder="e.g. 40"
                       onChange={(e) => { setRate(e.target.value); emit({ rate: e.target.value }); }} />
          </Field>
          <Field size="compact" label="Per">
            <Select value={rateUnit} ariaLabel="Demands per"
                    onChange={(u) => { setRateUnit(u); emit({ rateUnit: u }); }}
                    options={units.map((u) => ({ value: u, label: u.replace(/s$/, "").toLowerCase() }))} />
          </Field>
        </div>
      )}
      {model && <p className="rbd-dlg-echo text-muted sm">{oneShotEcho(model)}</p>}
      <p className="text-muted">
        A changeover switch that only acts when a spare is switched in belongs in its standby group’s
        Chance a spare starts (multiply the two), not in series.
      </p>
    </div>
  );
}
