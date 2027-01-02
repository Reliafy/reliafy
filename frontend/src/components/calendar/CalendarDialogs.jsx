import { useEffect, useState } from "react";
import { getCalendar, setTradeHours } from "../../api.js";
import { formatDate } from "../../dates.js";
import { dayLabel, dayNote, entryKey, entryName, hoursBody, hoursForm, hoursProblem, plannedText } from "../../maintenanceCalendar.js";
import LoadFailed from "../LoadFailed.jsx";
import Modal from "../Modal.jsx";
import Button from "../ui/Button.jsx";
import { DateInput } from "../ui/DateTimeInput.jsx";
import Field from "../ui/Field.jsx";
import FormModal from "../ui/FormModal.jsx";
import Loading from "../ui/Loading.jsx";
import QuantityInput from "../ui/QuantityInput.jsx";
import CalendarEntry from "./CalendarEntry.jsx";

// The day a job is planned for: what dragging it does, from its menu. `save(day)` sends it.
export function PlanJobDialog({ entry: e, today, save, onClose, onDone }) {
  const [day, setDay] = useState(e.planned_for || "");
  const same = day === (e.planned_for || "");
  return (
    <FormModal title={`Plan ${entryName(e)}`} submitLabel="Save" canSubmit={!same} missing={same ? "Pick another day." : null} onClose={onClose}
               onSubmit={async () => { await save(day); onDone(plannedText(e, day)); }}>
      <Field label="Planned for" optional help={e.due ? `Its due date stays ${formatDate(e.due)}. Leave it blank for no planned day.` : "Leave it blank for no planned day."}>
        <DateInput value={day} min={today} onChange={(ev) => setDay(ev.target.value)} />
      </Field>
    </FormModal>
  );
}

// Everything on one day, or in one of the strips above the days: read whole when it's opened.
//   what   {title, day} or {title, strip: "late" | "no_date"}
export function WholeDay({ what, narrow, board, onClose }) {
  const [state, setState] = useState({ box: null, error: null });
  const [attempt, setAttempt] = useState(0);
  const { day, strip } = what;
  const { today } = board;
  useEffect(() => {
    let live = true;
    setState({ box: null, error: null });
    getCalendar({ start: day || today, end: day || today, perDay: 5000, ...narrow }).then(
      (read) => live && setState({ box: strip ? read[strip] : read.days[0], error: null }),
      (error) => live && setState({ box: null, error }));
    return () => { live = false; };
  }, [day, strip, today, narrow, attempt]);
  const { box, error } = state;
  // The menus act on the page behind, so this makes way for the dialog they open.
  const mine = { ...board, drag: null, carry: null, ...Object.fromEntries(["open", "move", "skip"].map((k) => [k, (e) => { onClose(); board[k](e); }])) };
  return (
    <Modal title={what.title} onClose={onClose} footer={<Button variant="secondary" onClick={onClose}>Close</Button>}>
      {error ? <LoadFailed what="Couldn't load the day." error={error} onRetry={() => setAttempt((n) => n + 1)} /> : !box ? <Loading rows={6} /> : (
        <>
          {day && dayNote(box, today) && <p className="text-muted m-0">{dayNote(box, today)}</p>}
          <ul className="cal-entries cal-whole">{box.entries.map((e) => <CalendarEntry key={entryKey(e)} entry={e} board={mine} line />)}</ul>
        </>
      )}
    </Modal>
  );
}
export const wholeDay = (d) => ({ title: dayLabel(d.on), day: d.on });

// The hours a week each trade has. Only trades with work here are listed; blank: not compared.
export function TradeHoursDialog({ trades, onClose, onDone }) {
  const named = trades.filter((t) => t.trade);
  const [f, setF] = useState(() => hoursForm(named));
  const problem = hoursProblem(f, named);
  return (
    <FormModal title="Hours available" submitLabel="Save" canSubmit={!problem} missing={problem} onClose={onClose}
               onSubmit={async () => { await setTradeHours(hoursBody(f, named)); onDone("Saved the hours available."); }}>
      <p className="m-0">The hours a week each trade has, everyone in it together. A week with days off has less. Leave one blank and it isn&apos;t compared.</p>
      {named.map(({ trade }) => (
        <Field key={trade} label={trade}>
          <QuantityInput label={`${trade}, hours a week`} value={f[trade]} min="0" chars={7} suffix="h a week" onChange={(v) => setF({ ...f, [trade]: v })} />
        </Field>
      ))}
    </FormModal>
  );
}
