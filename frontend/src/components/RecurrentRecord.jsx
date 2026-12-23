// A repairable fit's record, on its Model step: when it ended (one end for every system, or each its own), and how
// many systems were watched to it and never failed, so have no row in a failure log.
import Field from "./ui/Field.jsx";
import InputGroup, { Addon } from "./ui/InputGroup.jsx";
import { TextInput } from "./ui/Controls.jsx";
import { DateInput } from "./ui/DateTimeInput.jsx";
import SegmentedControl from "./ui/SegmentedControl.jsx";
import Loading from "./ui/Loading.jsx";
import { formatDecimals } from "../format.js";
import { formatDate } from "../dates.js";
import { dayOfTime, timeOfDay } from "../recordDates.js";
import { eventFreeIssue } from "../recurrentMapping.js";
import "./RecurrentAside.css";

const MAX_OWN = 30; // past this many systems, their ends belong in a column of the data

// ``end``: { value, set, issue, dataset (the dataset's own end), countsFrom (the day the times count from), countsSaid (the page has said that day) };
// ``own``: { on, set, values ({ system: text }), setValues, systems (the ids, null while they load), count };
// ``free``: { value, set } or null where a number of them can't be added.
export default function RecurrentRecord({ unit, end, own, free }) {
  const u = unit ? String(unit).toLowerCase() : "";
  const canOwn = own.on || (own.count >= 2 && own.count <= MAX_OWN);
  return (
    <div className="stack gap-3 rec-record">
      <Field label="When did the record end?" optional as="fieldset" error={end.issue}
             help={own.on
               ? "The time each system's own record ran to, at or after its last failure."
               : end.dataset
               ? `The dataset's record ends at ${formatDecimals(end.dataset, { max: 6 })}${u ? ` ${u}` : ""}; leave this empty to use that, or type another end for this fit.`
               : "How far the record or test ran, for every system without an end of its own: for equipment still in service, its age today. Leave it empty if it stopped at the last failure."}>
        <div className="stack gap-2">
        {canOwn && (
          <div>
            <SegmentedControl size="sm" label="Whose end of record" value={own.on ? "own" : "one"} onChange={(v) => own.set(v === "own")}
                              options={[{ value: "one", label: "One end for all" }, { value: "own", label: "Each its own" }]} />
          </div>
        )}
        {own.on ? (own.systems == null ? <Loading inline as="p" label="Reading the systems…" /> : (
          <table className="table table-compact table-numbers">
            <thead><tr><th>System</th><th>Record ended{u ? ` (${u})` : ""}</th></tr></thead>
            <tbody>
              {own.systems.map((sid) => (
                <tr key={sid}>
                  <td>{sid}</td>
                  <td>
                    <TextInput size="compact" type="number" inputMode="decimal" min="0" step="any" aria-label={`When ${sid}'s record ended`}
                               value={own.values[sid] ?? ""} onChange={(e) => own.setValues({ ...own.values, [sid]: e.target.value })} />
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )) : (
          <InputGroup label="When the record ended, and its unit">
            <TextInput type="number" inputMode="decimal" min="0" step="any" value={end.value}
                       onChange={(e) => end.set(e.target.value)} aria-label="When the record ended"
                       placeholder={end.dataset ? String(end.dataset) : "e.g. 1000"} />
            {u && <Addon>{u}</Addon>}
          </InputGroup>
        )}
        </div>
      </Field>
      {!own.on && end.countsFrom != null && (
        <Field label="Or the date it ended" optional help={end.countsSaid ? null : `Counted from ${formatDate(dayOfTime(0, end.countsFrom))}, as the times are.`}>
          <DateInput value={dayOfTime(end.value, end.countsFrom)} onChange={(e) => end.set(timeOfDay(e.target.value, end.countsFrom))} />
        </Field>
      )}
      {free && (
        <Field label="Systems with no failures" optional error={eventFreeIssue(free.value)}
               help="How many more were watched to the same end and never failed. A failure log has no row for them, and leaving them out makes the rate of each system too high.">
          <TextInput type="number" inputMode="numeric" min="0" step="1" value={free.value} onChange={(e) => free.set(e.target.value)}
                     placeholder="e.g. 30" />
        </Field>
      )}
    </div>
  );
}
