import { useMemo, useState } from "react";
import { addMeasurementPoint, recordMeasurementReading } from "../api.js";
import { saveErrorText } from "../confirm.js";
import { formatDay } from "../dates.js";
import { formatCount, formatDecimals } from "../format.js";
import { readingBoxes, typedReadings } from "../startingReadings.js";
import { unitWordsOf } from "../lifeUnits.js";
import { useBringIntoView } from "../useBringIntoView.js";
import { workspaceToday } from "../workspaceDate.js";
import Button from "./ui/Button.jsx";
import Field from "./ui/Field.jsx";
import Section from "./ui/Section.jsx";
import { InlineError } from "./ui/Callout.jsx";
import { DateInput } from "./ui/DateTimeInput.jsx";
import { QuantityInput } from "./ui/QuantityInput.jsx";

// Enter readings, under a mission's answers: one box for each meter its blocks' ages are read from, all
// on one day, so a truck's hours go in where the answer says they're missing. A part with no counter
// gets one (kind counter, read by hand) with its first reading: the same records Add a counter and Add a
// reading make. Blank boxes are left as they are.
//   ages     the answers' start_ages      whole  the mission's position {id, name}: one meter for all of it
//   onSaved(text)  readings were saved: the caller works the mission out again    onCancel()
export default function StartingReadings({ ages, whole = null, onSaved, onCancel }) {
  const boxes = useMemo(() => readingBoxes(ages, whole), [ages, whole]);
  const today = workspaceToday();
  const [values, setValues] = useState({});
  const [on, setOn] = useState(today);
  const [busy, setBusy] = useState(false);
  const [errors, setErrors] = useState({});
  // Counters made here whose reading was then refused: a second try reads them, never adds another.
  const [made, setMade] = useState({});
  const { ready, bad } = typedReadings(boxes, values);
  const shown = useBringIntoView();
  const submit = async (e) => {
    e.preventDefault();
    if (!ready.length || bad.size || !on || busy) return;
    setBusy(true);
    const failed = {}, done = {}, points = { ...made };
    for (const { box, value } of ready) {
      try {
        let id = box.counterId || points[box.key];
        if (!id) {
          id = (await addMeasurementPoint(box.positionId, { name: box.name, kind: "counter", unit: box.unit, source: "manual" })).id;
          points[box.key] = id;
        }
        await recordMeasurementReading(id, value, on);
        done[box.key] = "";
      } catch (err) {
        failed[box.key] = saveErrorText(err, { offline: navigator.onLine === false });
      }
    }
    setMade(points);
    setErrors(failed);
    setValues((v) => ({ ...v, ...done }));
    setBusy(false);
    const n = Object.keys(done).length;
    if (n) onSaved(`Saved ${formatCount(n)} reading${n === 1 ? "" : "s"}.`, !Object.keys(failed).length);
  };
  return (
    <div ref={shown} className="mt-4">
      <Section title="Enter readings" className="mission-sec">
        <form className="stack gap-3" onSubmit={submit} aria-label="Enter readings">
          <p className="text-muted sm m-0">What each meter reads: the part&apos;s use since it was new. Leave a box blank to leave it as it is.</p>
          <div className="mission-setup-grid">
            {boxes.map((b) => (
              <Field key={b.key} label={b.label}
                     help={b.whole ? "One meter for every part with no counter of its own." : b.last ? `${b.name}: ${formatDecimals(b.last.value)} on ${formatDay(b.last.on)}` : `New counter: ${b.name}`}
                     error={bad.has(b.key) ? "Type a number, 0 or more: 2,900 or 2900." : errors[b.key] || null}>
                <QuantityInput type="text" label={`${b.label} reading`} suffix={unitWordsOf(b.unit)} chars={8} disabled={busy}
                               value={values[b.key] ?? ""} onChange={(x) => setValues((v) => ({ ...v, [b.key]: x }))}
                               invalid={bad.has(b.key)} />
              </Field>
            ))}
          </div>
          <Field label="Read on">
            <DateInput value={on} max={today} onChange={(e) => setOn(e.target.value)} disabled={busy} />
          </Field>
          {Object.keys(errors).length > 0 && <InlineError>Not every reading was saved: see the boxes above.</InlineError>}
          <div className="actions items-stretch">
            <Button type="button" variant="secondary" size="sm" onClick={onCancel} disabled={busy}>Cancel</Button>
            <Button type="submit" variant="primary" size="sm" disabled={!ready.length || bad.size > 0 || !on || busy}>{busy ? "Saving…" : "Save readings"}</Button>
          </div>
        </form>
      </Section>
    </div>
  );
}
