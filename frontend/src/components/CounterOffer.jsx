import { useState } from "react";
import AddCounter from "./AddCounter.jsx";
import { today } from "./MaintenanceParts.jsx";
import { counterOfferWords } from "../addCounter.js";
import { useViewOnly } from "./MaintenanceDoor.jsx";

// A task that falls due by use ("every 2,860 hours") on a position with no counter in that unit gets
// no date, so it never comes up by itself. Said where the task is, with the way to put it right in
// place: Add an hours counter… opens the same form as the Summary's (AddCounter) under the line.
//   unit      the task's unit ("hours")
//   position  {id, name}: where the counter goes, the task's own position
//   byDate    the task's other limit is by the calendar, so it still comes due: said instead
//   lead      the line before the button; default "No hours counter on <position>, so it has no due date."
//   rows      the tree's rows, for the line saying which lives the counter ages
//   inForm    inside a form of its own (AddCounter)
//   onAdded(text)
export default function CounterOffer({ unit, position, lead = null, byDate = false, rows = null, inForm = false, open: startOpen = false, onAdded }) {
  const viewOnly = useViewOnly(); // the line stays: it says why there's no date
  const [open, setOpen] = useState(startOpen);
  const words = counterOfferWords(unit, position.name, { byDate });
  return (
    <div className="stack gap-2">
      <p className="field-help" role="note">
        {lead || words.why}{" "}
        {!open && !viewOnly && <button type="button" className="link" onClick={() => setOpen(true)}>{words.add}</button>}
      </p>
      {open && !viewOnly && (
        <AddCounter position={position} rows={rows} today={today()} startOn={unit} inForm={inForm}
                    onDone={(text) => { setOpen(false); onAdded?.(text); }} onCancel={() => setOpen(false)} />
      )}
    </div>
  );
}
