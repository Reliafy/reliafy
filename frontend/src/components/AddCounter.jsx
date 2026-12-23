import { useEffect, useMemo, useRef, useState } from "react";
import { addLocationMeasurementPoint, addMeasurementPoint, listPositionModels, listMeasurementPoints, recordMeasurementReading } from "../api.js";
import { typedNumber } from "../typedNumber.js";
import Field from "./ui/Field.jsx";
import { TextInput } from "./ui/Controls.jsx";
import { QuantityInput } from "./ui/QuantityInput.jsx";
import Section from "./ui/Section.jsx";
import { fmtDate } from "./MaintenanceParts.jsx";
import { saveErrorText } from "../confirm.js";
import { useBringIntoView } from "../useBringIntoView.js";
import { COUNTER_UNITS, unitChoices } from "../lifeUnits.js";
import { agedBy, agesLine, counterName, notAged, notAgedLine, startUnit } from "../addCounter.js";
import { formatDecimals } from "../format.js";

// Add a counter… on an asset's (a location's) or a position's Summary, in the panel under its
// Measurements, never a dialog: the unit it counts, its first reading (a value on a day: 0 on the day
// a new unit went in) and a line saying which parts it ages (those below with a life in its unit and
// no nearer counter of their own). Saved as a measuring point (kind counter) and its first reading,
// the same records Monitoring's Add a measuring point… makes.
//
// The first reading starts blank (never a 0 that typing lands beside: "2900" became 29,000) and must
// be typed before Add counter is on; "2,900", "2900" and "2 900" all read as 2,900 (typedNumber.js).
//
//   position  {id, name, kind?: "loc"};  rows: the tree's rows (for what's below);  today (YYYY-MM-DD)
//   onDone(text, point), onCancel()
//   startOn   the unit to start on, when what asks for the counter says it (a task by hours)
//   inForm    it's inside another form (a task's): drawn as a group, so its button and Enter add the
//             counter and never send the form round it

function below(rows, key) {
  const out = [];
  const walk = (k) => {
    const r = rows?.get(k);
    if (!r || (r.type !== "pos" && r.type !== "loc")) return;
    if (r.type === "pos") out.push(k);
    for (const c of r.kids || []) walk(c);
  };
  walk(key);
  return out;
}

export default function AddCounter({ position, rows = null, today = "", onDone, onCancel, startOn = null, inForm = false }) {
  // Starts on the unit the lives here are in (startUnit), once they're read; hours until then.
  const [picked, setUnit] = useState(startOn);
  const [value, setValue] = useState("");
  // Today by default, written as every date on the page is ("2 Dec 2026", as Replace… shows its day),
  // never a blank "dd/mm/yyyy" box beside a filled one.
  const [on, setOn] = useState(today || "");
  useEffect(() => { if (today) setOn((d) => d || today); }, [today]);
  const [name, setName] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);
  // What's at and below: each life model's unit and the counters there, for the "It ages" line.
  const [known, setKnown] = useState(null);
  useEffect(() => {
    if (!rows) return undefined; // no tree to read it from: the line is left out
    let alive = true;
    const ids = below(rows, position.id);
    Promise.all([listPositionModels(null, { within: position.id }),
      listMeasurementPoints({ positionIds: ids, ...(position.kind === "loc" ? { locationIds: [position.id] } : {}) })])
      .then(([m, p]) => alive && setKnown({
        models: (m.links || []).filter((l) => l.model && l.model_type !== "rbd" && l.role !== "prediction")
          .map((l) => ({ position_id: l.position_id, unit: l.model.unit })),
        counters: (p.points || []).filter((x) => x.kind === "counter" && (x.position || x.location))
          .map((x) => ({ position_id: (x.position || x.location).id, unit: x.unit })),
      }))
      .catch(() => alive && setKnown({ models: [], counters: [] }));
    return () => { alive = false; };
  }, [position.id, rows]);
  const unit = picked || (known && startUnit({ rootKey: position.id, units: COUNTER_UNITS, ...known })) || "hours";
  const aged = useMemo(() => (known ? agedBy({ rootKey: position.id, unit, rows, ...known }) : null), [known, unit, rows, position.id]);
  // Lives here in another unit that no counter ages yet: said, so a unit picked wrong shows at once.
  const left = useMemo(() => (known ? notAged({ rootKey: position.id, unit, rows, ...known }) : []), [known, unit, rows, position.id]);
  const number = typedNumber(value);
  const bad = number !== null && !(Number.isFinite(number) && number >= 0);
  const ready = !!unit && !!on && number !== null && !bad;
  const numberBox = useRef(null);
  // Picking the unit hands the keyboard back to the reading when it's still blank, so typing
  // after choosing "starts" lands in the box, not on the unit list.
  const pickUnit = (u) => {
    setUnit(u);
    if (!value.trim()) setTimeout(() => numberBox.current?.focus(), 0);
  };
  const submit = async (e) => {
    e?.preventDefault?.();
    if (!ready || busy) return;
    setBusy(true);
    setError(null);
    try {
      const body = { name: name.trim() || counterName(unit), kind: "counter", unit, source: "manual" };
      const point = position.kind === "loc" ? await addLocationMeasurementPoint(position.id, body) : await addMeasurementPoint(position.id, body);
      const read = await recordMeasurementReading(point.id, number, on);
      onDone?.(`Added ${point.name} at ${position.name}, reading ${formatDecimals(number)} ${unit} on ${fmtDate(on)}.`, read || point);
    } catch (err) {
      setError(saveErrorText(err, { offline: navigator.onLine === false }));
      setBusy(false);
    }
  };
  const shown = useBringIntoView();
  const Form = inForm ? "div" : "form";
  const sends = inForm ? {
    role: "group",
    onKeyDown: (e) => {
      if (e.key !== "Enter" || e.target.tagName !== "INPUT") return;
      e.stopPropagation();
      submit(e);
    },
  } : { onSubmit: submit };
  return (
    <div ref={shown}>
    <Section title={`Add a counter to ${position.name}`}>
      <Form className="td-fit-form stack gap-3" {...sends} aria-label={`Add a counter at ${position.name}`}>
        <p className="text-muted sm m-0">
          Something that counts use: an hour meter, landings, starts. Parts here and below with a life in its unit are
          aged on it.
        </p>
        <Field label="First reading" help="Its value on that day: 0 on the day a new unit went in. 2,900 and 2900 both work."
               error={bad ? "Type a number, 0 or more: 2,900 or 2900 (a decimal takes a point)." : null}>
          <QuantityInput ref={numberBox} type="text" label="First reading" value={value} onChange={setValue} chars={8} placeholder="0"
                         units={unitChoices(COUNTER_UNITS)} unit={unit} onUnitChange={pickUnit} unitLabel="Counts" disabled={busy} invalid={bad} />
        </Field>
        <Field label="Read on">
          <TextInput type="date" value={on} max={today || undefined} onChange={(e) => setOn(e.target.value)} disabled={busy} />
        </Field>
        <Field label="Name" optional help={`Blank: ${counterName(unit)}.`}>
          <TextInput value={name} maxLength={120} placeholder={counterName(unit)} onChange={(e) => setName(e.target.value)} disabled={busy} />
        </Field>
        {rows && <p className="text-muted sm m-0" aria-live="polite">{aged ? agesLine(aged, unit, position.name) : "Checking what it ages…"}</p>}
        {left.length > 0 && <p className="text-muted sm m-0">{notAgedLine(left)}</p>}
        {error && <p className="field-error" role="alert">{error}</p>}
        <div className="actions items-stretch">
          <button type={inForm ? "button" : "submit"} className="sm" onClick={inForm ? submit : undefined} disabled={!ready || busy}>{busy ? "Saving…" : "Add counter"}</button>
          <button type="button" className="secondary sm" onClick={onCancel} disabled={busy}>Cancel</button>
        </div>
      </Form>
    </Section>
    </div>
  );
}
