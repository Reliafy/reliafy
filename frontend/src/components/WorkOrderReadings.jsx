import { useState } from "react";
import { Link } from "react-router-dom";
import { recordWorkOrderReadings } from "../api.js";
import { pointPagePath } from "../measurementsTab.js";
import { boxLabel, boxProblem, clearSent, progressText, readingRows, readingsToSend, rowDetail, takenText } from "../workOrderReadings.js";
import { fmtDate } from "./MaintenanceParts.jsx";
import Panel from "./Panel.jsx";
import Fold from "./ui/Fold.jsx";
import Callout from "./ui/Callout.jsx";
import QuantityInput from "./ui/QuantityInput.jsx";
import { useViewOnly } from "./MaintenanceDoor.jsx";

// A work order's "Readings and settings" (workOrderReadings.js): a value box for
// each point it asks for (its tasks' tools, trigger and counter, the settings
// where it is) and the other hand-read points there. Values go in when the work
// order closes (the page passes them to its close) or now, with Record. Nothing
// is forced: an empty box records nothing. A closed work order lists what was
// taken at it. `values` and `setValues` live on the page so the close sees them.
export default function WorkOrderReadings({ wo, values, setValues, onRecorded }) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);
  const viewOnly = useViewOnly();
  const open = !viewOnly && !["closed", "cancelled"].includes(wo.status);
  const rows = readingRows(wo);
  const taken = wo.readings_taken || [];
  if ((!open || !rows.length) && !taken.length) return null;
  const asked = rows.filter((r) => r.group === "asked");
  const other = rows.filter((r) => r.group === "other");
  const pending = readingsToSend(rows, values);
  const single = wo.task && wo.readings_by_task?.[wo.task.id];
  const set = (id, value) => setValues((v) => ({ ...v, [id]: { value, dirty: true } }));

  const record = async () => {
    setBusy(true);
    setError(null);
    try {
      const sent = pending;
      const fresh = await recordWorkOrderReadings(wo.id, sent);
      setValues((v) => clearSent(v, sent));
      onRecorded(fresh);
    } catch (e) {
      setError(e.message);
    } finally {
      setBusy(false);
    }
  };

  const problems = rows.filter((r) => values[r.id]?.dirty && boxProblem(r, values[r.id]?.value));
  const box = (r) => {
    const problem = values[r.id]?.dirty ? boxProblem(r, values[r.id]?.value) : "";
    return (
    <div key={r.id} className="wor-row">
      <label className="wor-label" htmlFor={`wor-${r.id}`}>
        <span className="wor-name">{boxLabel(r)}</span>
        <span className="text-muted wor-detail">{rowDetail(r)}</span>
      </label>
      {/* A row of a list: named by the label beside it (its name, unit and why it's asked). */}
      <QuantityInput id={`wor-${r.id}`} className="wor-input" chars={9} suffix={r.unit || null}
                     value={values[r.id]?.value ?? ""} placeholder={r.last != null ? `last: ${r.last}` : ""}
                     min={r.range[0] ?? undefined} max={r.range[1] ?? undefined}
                     invalid={problem ? true : undefined} aria-describedby={problem ? `wor-${r.id}-why` : undefined}
                     onChange={(text) => set(r.id, text)} />
      {problem && <p className="field-error wor-problem" id={`wor-${r.id}-why`} role="alert">{problem}</p>}
    </div>
    );
  };

  return (
    <Panel.Section title="Readings and settings" headingLevel={2} page aside={<>{single && <span className="text-muted sm">{progressText(single)}</span>}</>} label="Readings and settings">
      {error && <Callout tone="danger">{error}</Callout>}
      {open && (
        <>
          <p className="text-muted">Fill in what was read or set; an empty box records nothing. They're recorded when you close the
            work order, or now with Record, and each one's history names this work order.</p>
          {asked.map(box)}
          {other.length > 0 && (
            <Fold className="wor-other" title="Other measurements here" summary={`${other.length}`} defaultOpen={!asked.length}>
              {other.map(box)}
            </Fold>
          )}
          <div className="maint-row">
            <button type="button" className="secondary" disabled={busy || !pending.length || problems.length > 0} onClick={record}>
              {busy ? "Recording…" : pending.length > 1 ? `Record ${pending.length} values` : "Record"}
            </button>
          </div>
        </>
      )}
      {taken.length > 0 && (
        <>
          <h3 className="wor-taken-head">Taken at this work order</h3>
          <ul className="maint-list">
            {taken.map((r) => (
              <li key={r.id}>
                <Link to={pointPagePath(r.point)}>{takenText(r)}</Link>
                <span className="text-muted sm"> · {fmtDate(r.on)}{r.task ? ` · ${r.task.name}` : ""}</span>
              </li>
            ))}
          </ul>
        </>
      )}
    </Panel.Section>
  );
}
