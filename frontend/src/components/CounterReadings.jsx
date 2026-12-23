import { useCallback, useEffect, useState } from "react";
import { getMeasurementPoint, recordMeasurementReading } from "../api.js";
import { typedNumber } from "../typedNumber.js";
import { workspaceToday } from "../workspaceDate.js";
import Field from "./ui/Field.jsx";
import { QuantityInput } from "./ui/QuantityInput.jsx";
import { DateInput } from "./ui/DateTimeInput.jsx";
import Loading from "./ui/Loading.jsx";
import ReadingsTable from "./ReadingsTable.jsx";
import { saveErrorText } from "../confirm.js";
import { useBringIntoView } from "../useBringIntoView.js";
import { fmtDate } from "./MaintenanceParts.jsx";
import { formatDecimals } from "../format.js";
import EmptyState from "./ui/EmptyState.jsx";

// A counter's readings, open under its row on a Summary (never a dialog): "Add a reading" with its
// value and the day it was read (today, or any day before: a logbook's earlier entries backdate),
// then its history, newest first. A reading is never edited in place: a wrong one is corrected or
// voided from its ⋯ (ReadingsTable), and the original stays listed, struck out.
//
//   point     {id, name, unit}: the counter
//   onChanged(point)  after a reading is added, corrected or voided (the Summary reads it again)
// Its row's own button closes it.

export default function CounterReadings({ point: brief, onChanged }) {
  const [point, setPoint] = useState(null);
  const [error, setError] = useState(null);
  const [value, setValue] = useState("");
  const [on, setOn] = useState(() => workspaceToday());
  const [busy, setBusy] = useState(false);
  const [said, setSaid] = useState(null);
  const load = useCallback(() => getMeasurementPoint(brief.id).then(setPoint).catch((e) => setError(e.message)), [brief.id]);
  useEffect(() => { load(); }, [load]);
  const shown = useBringIntoView();
  const today = workspaceToday();
  const number = typedNumber(value);
  const bad = number !== null && !(Number.isFinite(number) && number >= 0);
  const ready = number !== null && !bad && !!on && !busy;
  const unit = brief.unit || point?.unit || "";
  const submit = async (e) => {
    e.preventDefault();
    if (!ready) return;
    setBusy(true);
    setError(null);
    setSaid(null);
    try {
      const next = await recordMeasurementReading(brief.id, number, on);
      setValue("");
      setSaid(`Added ${formatDecimals(number)}${unit ? ` ${unit}` : ""} read on ${on === today ? "today" : fmtDate(on)}.`);
      if (next?.readings) setPoint(next); else await load();
      onChanged?.(next);
    } catch (err) {
      setError(saveErrorText(err, { offline: navigator.onLine === false }));
    }
    setBusy(false);
  };
  return (
    <div ref={shown} className="stack gap-3">
      <form className="td-fit-form stack gap-3" onSubmit={submit} aria-label={`Add a reading to ${brief.name}`}>
        <Field label="Reading" help="Its value on that day, from the meter or the logbook. 2,900 and 2900 both work."
               error={bad ? "Type a number, 0 or more: 2,900 or 2900 (a decimal takes a point)." : null}>
          <QuantityInput type="text" label="Reading" value={value} onChange={setValue} chars={8} suffix={unit || null}
                         invalid={bad} disabled={busy} />
        </Field>
        <Field label="Read on" help="Today, or an earlier day for a past entry. What it runs after that is counted from the start of that day.">
          <DateInput value={on} max={today} onChange={(e) => setOn(e.target.value)} disabled={busy} />
        </Field>
        {error && <p className="field-error" role="alert">{error}</p>}
        {said && <p className="text-muted sm m-0" role="status">{said}</p>}
        <div className="actions items-stretch">
          <button type="submit" className="sm" disabled={!ready}>{busy ? "Saving…" : "Add reading"}</button>
        </div>
      </form>
      <h4 className="td-readings-head">History</h4>
      {!point ? (error ? null : <Loading />)
        : point.readings?.length
          ? <div className="maint-scroll"><ReadingsTable point={point} idPrefix={`cr-${brief.id}`}
                                                          onChanged={(p) => { setPoint(p); onChanged?.(p); }} /></div>
          : <EmptyState inline>No readings yet.</EmptyState>}
    </div>
  );
}
