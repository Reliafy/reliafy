import { useEffect, useMemo, useState } from "react";
import { addMeasurementPoint, listPositionModels, listMeasurementPoints, recordMeasurementReading } from "../api.js";
import Field from "./ui/Field.jsx";
import { TextInput } from "./ui/Controls.jsx";
import { QuantityInput } from "./ui/QuantityInput.jsx";
import Section from "./ui/Section.jsx";
import { fmtDate } from "./MaintenanceParts.jsx";
import { saveErrorText } from "../confirm.js";
import { useBringIntoView } from "../useBringIntoView.js";
import { COUNTER_UNITS } from "../lifeUnits.js";
import { agedBy, agesLine, counterName } from "../addCounter.js";

// Add a counter… on an asset's or a position's Summary (planning #1006), in the panel under its
// Measurements, never a dialog: the unit it counts, its first reading (a value on a day: 0 on the day
// a new unit went in) and a line saying which parts it ages (those below with a life in its unit and
// no nearer counter of their own). Saved as a measuring point (kind counter) and its first reading,
// the same records Monitoring's Add a measuring point… makes.
//
//   position  {id, name};  rows: the tree's rows (for what's below);  today (YYYY-MM-DD)
//   onDone(text), onCancel()

function below(rows, key) {
  const out = [];
  const walk = (k) => {
    const r = rows?.get(k);
    if (!r || r.type !== "pos") return;
    out.push(k);
    for (const c of r.kids || []) walk(c);
  };
  walk(key);
  return out;
}

export default function AddCounter({ position, rows, today = "", onDone, onCancel }) {
  const [unit, setUnit] = useState("hours");
  const [value, setValue] = useState("0");
  const [on, setOn] = useState("");
  const [name, setName] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);
  // What's at and below: each life model's unit and the counters there, for the "It ages" line.
  const [known, setKnown] = useState(null);
  useEffect(() => {
    let alive = true;
    const ids = below(rows, position.id);
    Promise.all([listPositionModels(null, { within: position.id }), listMeasurementPoints({ positionIds: ids })])
      .then(([m, p]) => alive && setKnown({
        models: (m.links || []).filter((l) => l.model && l.model_type !== "rbd" && l.role !== "prediction")
          .map((l) => ({ position_id: l.position_id, unit: l.model.unit })),
        counters: (p.points || []).filter((x) => x.kind === "counter" && x.position)
          .map((x) => ({ position_id: x.position.id, unit: x.unit })),
      }))
      .catch(() => alive && setKnown({ models: [], counters: [] }));
    return () => { alive = false; };
  }, [position.id, rows]);
  const aged = useMemo(() => (known ? agedBy({ rootKey: position.id, unit, rows, ...known }) : null), [known, unit, rows, position.id]);
  const number = Number(value);
  const ready = !!unit && !!on && value.trim() !== "" && Number.isFinite(number) && number >= 0;
  const submit = async (e) => {
    e.preventDefault();
    if (!ready || busy) return;
    setBusy(true);
    setError(null);
    try {
      const point = await addMeasurementPoint(position.id, { name: name.trim() || counterName(unit), kind: "counter", unit, source: "manual" });
      await recordMeasurementReading(point.id, number, on);
      onDone?.(`Added ${point.name} at ${position.name}, reading ${number.toLocaleString("en-AU")} ${unit} on ${fmtDate(on)}.`);
    } catch (err) {
      setError(saveErrorText(err, { offline: navigator.onLine === false }));
      setBusy(false);
    }
  };
  const shown = useBringIntoView();
  return (
    <div ref={shown}>
    <Section title={`Add a counter to ${position.name}`}>
      <form className="td-fit-form" onSubmit={submit} aria-label={`Add a counter at ${position.name}`}>
        <p className="td-quiet">
          Something that counts use: an hour meter, landings, starts. Parts here and below with a life in its unit are
          aged on it.
        </p>
        <Field label="First reading" help="Its value on that day: 0 on the day a new unit went in.">
          <QuantityInput label="First reading" value={value} onChange={setValue} min={0} chars={8}
                         units={COUNTER_UNITS} unit={unit} onUnitChange={setUnit} unitLabel="Counts" disabled={busy} />
        </Field>
        <Field label="Read on">
          <TextInput type="date" value={on} max={today || undefined} onChange={(e) => setOn(e.target.value)} disabled={busy} />
        </Field>
        <Field label="Name" optional help={`Blank: ${counterName(unit)}.`}>
          <TextInput value={name} maxLength={120} placeholder={counterName(unit)} onChange={(e) => setName(e.target.value)} disabled={busy} />
        </Field>
        <p className="td-quiet" aria-live="polite">{aged ? agesLine(aged, unit, position.name) : "Checking what it ages…"}</p>
        {error && <p className="field-error" role="alert">{error}</p>}
        <div className="td-fit-btns">
          <button type="submit" className="sm" disabled={!ready || busy}>{busy ? "Saving…" : "Add counter"}</button>
          <button type="button" className="secondary sm" onClick={onCancel} disabled={busy}>Cancel</button>
        </div>
      </form>
    </Section>
    </div>
  );
}
