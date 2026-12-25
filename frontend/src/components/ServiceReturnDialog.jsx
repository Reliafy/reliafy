import { useCallback, useEffect, useMemo, useState } from "react";
import { backInService, getServiceReturn } from "../api.js";
import { formatDate } from "../dates.js";
import { formatCount } from "../format.js";
import { backText, choosable, outText, returnBody, returnChoices, returnRows, rowChoices } from "../serviceReturn.js";
import LoadFailed from "./LoadFailed.jsx";
import Chip from "./ui/Chip.jsx";
import ChoiceTile from "./ui/ChoiceTile.jsx";
import { Select } from "./ui/Controls.jsx";
import Field from "./ui/Field.jsx";
import FormModal from "./ui/FormModal.jsx";
import Loading from "./ui/Loading.jsx";
import Section from "./ui/Section.jsx";

// Back in service: the position (or item, `kind` "items") comes back today, with one choice for what its
// tasks' dates do for the time it was out, and any task's own. What came due while it was out is listed
// first. Guideline: docs/design-system/components/VisitMoves.md; the words are serviceReturn.js's.
const SHOWN = 50;

export default function ServiceReturnDialog({ id, name, kind = "positions", onClose, onDone }) {
  const [read, setRead] = useState({ view: null, error: null });
  const [choice, setChoice] = useState("keep");
  const [own, setOwn] = useState({});
  const load = useCallback(() => {
    setRead({ view: null, error: null });
    getServiceReturn(id, kind).then((view) => setRead({ view, error: null }), (error) => setRead({ view: null, error }));
  }, [id, kind]);
  useEffect(() => { load(); }, [load]);
  const { view } = read;
  const rows = useMemo(() => returnRows(view, choice, own), [view, choice, own]);
  const now = rows.filter((r) => r.due_now);
  const later = rows.filter((r) => !r.due_now);
  return (
    <FormModal title={`${name}: back in service`} submitLabel="Back in service" canSubmit={!!view}
               missing={view ? null : read.error ? "Its tasks have to load first." : "Reading its tasks…"} onClose={onClose}
               onSubmit={async () => { await backInService(id, returnBody(view, choice, own)); onDone(backText(name, rows, view.back)); }}>
      {read.error ? <LoadFailed what="Couldn't load its tasks." error={read.error} onRetry={load} /> : !view ? <Loading shape="fields" rows={3} /> : (
        <>
          <p className="m-0">{outText(view)}</p>
          {choosable(view) > 0 && (
            <Field label="What its tasks' dates do" as="fieldset">
              <ChoiceTile label="What its tasks' dates do" options={returnChoices(view)} value={choice} onChange={(c) => { setChoice(c); setOwn({}); }} />
            </Field>
          )}
          {rows.length === 0 && <p className="text-muted m-0">No tasks are due on it, so there are no dates to choose.</p>}
          <Rows title="Came due while it was out" rows={now} back={view.back} onPick={(t, what) => setOwn({ ...own, [t]: what })} />
          <Rows title="Due later" rows={later} back={view.back} onPick={(t, what) => setOwn({ ...own, [t]: what })} />
        </>
      )}
    </FormModal>
  );
}

function Rows({ title, rows, back, onPick }) {
  if (!rows.length) return null;
  const shown = rows.slice(0, SHOWN);
  const late = (r) => (r.date && r.date < back ? <Chip tone="danger">late</Chip> : null);
  return (
    <Section title={title} count={rows.length}>
      <div className="maint-scroll">
        <table className="table table-compact">
          <thead><tr><th scope="col">Task</th><th scope="col">Due</th></tr></thead>
          <tbody>
            {shown.map((r) => (
              <tr key={r.task_id}>
                <td>{r.name}<div className="text-muted sm">{r.subject?.name}</div></td>
                <td>
                  {r.only_keep ? <>{r.date ? formatDate(r.date) : "No date"} {late(r)}<div className="text-muted sm">{r.only_keep}</div></> : (
                    <Select value={r.what} aria-label={`${r.name} on ${r.subject?.name}`} onChange={(e) => onPick(r.task_id, e.target.value)}>
                      {rowChoices(r).map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}
                    </Select>
                  )}
                  {!r.only_keep && <> {late(r)}</>}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {rows.length > SHOWN && <p className="text-muted sm m-0">And {formatCount(rows.length - SHOWN)} more, by the choice above.</p>}
    </Section>
  );
}
