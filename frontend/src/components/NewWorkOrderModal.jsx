import { useState } from "react";
import { openWorkOrder } from "../api.js";
import { Field, PositionPicker } from "./MaintenanceParts.jsx";
import FormModal from "./ui/FormModal.jsx";
import { peopleToSend } from "../maintenancePeople.js";
import { lengthMissing } from "../maintenanceText.js";
import { PeopleField, PriorityField, usePeople } from "./PeopleParts.jsx";
import { DateInput } from "./ui/DateTimeInput.jsx";
import { Select, TextInput } from "./ui/Controls.jsx";

// A new work order on a position: what needs doing, its type, when it's due,
// and (both optional) who does it and how urgent it is.
// On a position's page the position is that one (`positionId`); on the
// Maintenance page it's picked from `positions` ([{id, name, depth}]).
export default function NewWorkOrderModal({ positionId = null, positions = null, onClose, onDone }) {
  const [on, setOn] = useState(positionId);
  const [title, setTitle] = useState("");
  const [type, setType] = useState("corrective");
  const [due, setDue] = useState("");
  const team = usePeople();
  const [people, setPeople] = useState([]);
  const [priority, setPriority] = useState("");
  const missing = !on ? "Choose the position it's for." : !title.trim() ? "Say what needs doing." : lengthMissing(title, "what needs doing");
  return (
    <FormModal title="New work order" submitLabel="Open work order" canSubmit={!missing} missing={missing} onClose={onClose}
               onSubmit={async () => {
                 const given = peopleToSend(people);
                 onDone(await openWorkOrder({ position_id: on, title, type, due: due || null,
                   ...(given.length ? { people: given } : {}), ...(priority ? { priority } : {}) }));
               }}>
      {!positionId && positions && (
        <Field label="Position">
          <PositionPicker positions={positions} value={on} onChange={setOn} emptyLabel="Choose a position…" />
        </Field>
      )}
      <Field label="What needs doing" text={title} hint="add the detail to the notes once it's open">
        <TextInput autoFocus={!!positionId} value={title} placeholder="e.g. No hot water" onChange={(e) => setTitle(e.target.value)} />
      </Field>
      <Field label="Type">
        <Select value={type} onChange={(e) => setType(e.target.value)}>
          <option value="corrective">Corrective (something's wrong)</option>
          <option value="preventive">Preventive</option>
          <option value="inspection">Inspection</option>
          <option value="other">Other</option>
        </Select>
      </Field>
      <Field label="Due" optional><DateInput value={due} onChange={(e) => setDue(e.target.value)} /></Field>
      <PriorityField value={priority} onChange={setPriority} />
      <PeopleField value={people} onChange={setPeople} team={team} />
    </FormModal>
  );
}
