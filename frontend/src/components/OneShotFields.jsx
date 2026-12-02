import { useEffect, useState } from "react";
import Field from "./ui/Field.jsx";
import { TextInput } from "./ui/Controls.jsx";
import ChoiceChips from "./ui/ChoiceChips.jsx";
import Select from "./Select.jsx";
import { getModel, listModels } from "../api.js";
import { PER_MEASURES, RATE_UNITS, chanceText, demandsHow, oneShotEcho, oneShotModel, savedOneShot } from "../oneShot.js";
import { formatBound } from "../format.js";

const TYPED = "";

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
  const [chance, setChance] = useState(initial && initial.source !== "saved" ? chanceText(initial.reliability).replace("%", "") : "");
  const [how, setHow] = useState(demandsHow(initial));
  const [count, setCount] = useState(initial?.demands != null ? String(initial.demands) : "");
  const [rate, setRate] = useState(initial?.demand_rate != null ? String(initial.demand_rate) : "");
  const [rateUnit, setRateUnit] = useState(initial?.demand_rate_unit || unit || "Hours");
  const [per, setPer] = useState(initial?.demands_per || PER_MEASURES[0]);

  useEffect(() => {
    listModels().then((d) => setSavedList((d.models || []).filter((m) => m.kind === "per_demand"))).catch(() => {});
  }, []);

  const emit = (next) => {
    const s = { chance, how, count, rate, rateUnit, per, saved, ...next };
    onChange(oneShotModel(s));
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

  const model = oneShotModel({ chance, how, count, rate, rateUnit, per, saved });
  const perOptions = PER_MEASURES.includes(per) ? PER_MEASURES : [per, ...PER_MEASURES];
  const chanceBad = !saved && chance.trim() !== "" && model == null && how === "once";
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
                    ...savedList.map((m) => ({ value: m.id, label: m.name, hint: "Per demand" }))]} />
        </Field>
      )}
      {!saved && (
        <Field size="compact" label="Chance it works per demand (%)" error={chanceBad ? "Enter a chance above 0 and at most 100%, e.g. 99.95." : null}
               help="Each time it is called on, it works or it doesn't, however long the mission.">
          <TextInput inputMode="decimal" value={chance} placeholder="e.g. 99.95"
                     onChange={(e) => { setChance(e.target.value); emit({ chance: e.target.value }); }} />
        </Field>
      )}
      <Field size="compact" label="Called on" as="fieldset">
        <ChoiceChips label="Called on" value={how}
                     onChange={(v) => { const h = v || "once"; setHow(h); emit({ how: h }); }}
                     options={[{ value: "once", label: "Once" }, { value: "count", label: "A number of times" },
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
