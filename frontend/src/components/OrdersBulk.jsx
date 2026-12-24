import { useState } from "react";
import { assignWorkOrders, handOver, planWorkOrders, prioritiseWorkOrders } from "../api.js";
import { MAX_TICKED, assignedText, handedText, leftText, peopleToSend, plannedOnText, priorityText } from "../maintenancePeople.js";
import { Field, fmtDate } from "./MaintenanceParts.jsx";
import { PeopleField, PriorityField } from "./PeopleParts.jsx";
import PickBar from "./PickBar.jsx";
import Button from "./ui/Button.jsx";
import Callout from "./ui/Callout.jsx";
import { DateInput } from "./ui/DateTimeInput.jsx";
import FormModal from "./ui/FormModal.jsx";

const orders = (n) => `${n} work order${n === 1 ? "" : "s"}`;

// Orders: what can be done with the ticked work orders at once: who does them, how urgent they are, the day
// they're planned for. onDone(said): the list is read again and nothing is ticked.
export default function OrdersPickBar({ rows, members, onClear, onDone }) {
  const [doing, setDoing] = useState(null); // "assign" | "priority" | "planned"
  const n = rows.length;
  const over = n > MAX_TICKED;
  const props = { ids: rows.map((w) => w.id), onClose: () => setDoing(null), onDone: (said) => { setDoing(null); onDone(said); } };
  return (
    <>
      <PickBar count={n} onClear={onClear} foot>
        {over && <span className="text-muted">Change at most {MAX_TICKED} at a time.</span>}
        <Button variant="secondary" size="sm" disabled={over} onClick={() => setDoing("assign")}>Assign…</Button>
        <Button variant="secondary" size="sm" disabled={over} onClick={() => setDoing("priority")}>Priority…</Button>
        <Button variant="secondary" size="sm" disabled={over} onClick={() => setDoing("planned")}>Planned date…</Button>
      </PickBar>
      {doing === "assign" && <AssignModal {...props} members={members} />}
      {doing === "priority" && <PriorityModal {...props} />}
      {doing === "planned" && <PlannedModal {...props} />}
    </>
  );
}

function AssignModal({ ids, members, onClose, onDone }) {
  const [people, setPeople] = useState([]);
  const send = peopleToSend(people);
  return (
    <FormModal title={`Assign ${orders(ids.length)}`} submitLabel={send.length ? "Assign" : "Leave with nobody"} onClose={onClose}
               note="They replace whoever each one is assigned to now."
               onSubmit={async () => {
                 await assignWorkOrders(ids, send);
                 onDone(assignedText(ids.length, people.filter((p) => p.uid || p.name?.trim())));
               }}>
      <PeopleField value={people} onChange={setPeople} members={members} />
    </FormModal>
  );
}

function PriorityModal({ ids, onClose, onDone }) {
  const [priority, setPriority] = useState("");
  return (
    <FormModal title={`Priority of ${orders(ids.length)}`} submitLabel={priority ? "Set priority" : "Take the priority off"} onClose={onClose}
               onSubmit={async () => {
                 await prioritiseWorkOrders(ids, priority || null);
                 onDone(priorityText(ids.length, priority));
               }}>
      <PriorityField value={priority} onChange={setPriority} />
    </FormModal>
  );
}

function PlannedModal({ ids, onClose, onDone }) {
  const [day, setDay] = useState("");
  return (
    <FormModal title={`Plan ${orders(ids.length)}`} submitLabel={day ? "Plan them" : "Take the planned date off"} onClose={onClose}
               note="When they're due doesn't change."
               onSubmit={async () => {
                 await planWorkOrders(ids, day || null);
                 onDone(plannedOnText(ids.length, day && fmtDate(day)));
               }}>
      <Field label="Planned for" optional><DateInput value={day} onChange={(e) => setDay(e.target.value)} /></Field>
    </FormModal>
  );
}

// Somebody who has left the team and still has work here: said once, with everything of theirs given to
// somebody else in one go. onDone(said).
export function WhoLeft({ left = [], members, viewOnly, onDone }) {
  const [giving, setGiving] = useState(null);
  if (!left.length) return null;
  return (
    <>
      <Callout tone="warning" role={null}>
        {left.map((p) => (
          <p key={p.uid} className="m-0">
            {leftText(p)}{" "}
            {!viewOnly && <Button variant="link" onClick={() => setGiving(p)}>Give {p.name ? `${p.name}'s` : "their"} work to somebody else…</Button>}
          </p>
        ))}
      </Callout>
      {giving && (
        <HandOver from={giving} members={members} onClose={() => setGiving(null)} onDone={(said) => { setGiving(null); onDone(said); }} />
      )}
    </>
  );
}

function HandOver({ from, members, onClose, onDone }) {
  const [to, setTo] = useState([]);
  const person = peopleToSend(to)[0] || null;
  return (
    <FormModal title={`Give ${from.name}'s work to somebody else`} submitLabel={person ? "Give it to them" : "Leave it with nobody"} onClose={onClose}
               note="Closed work orders keep the name they were done under."
               onSubmit={async () => onDone(handedText(await handOver(from.uid, person), person ? to[0].name.trim() : ""))}>
      <p>{leftText(from)}</p>
      <PeopleField label="Give it to" value={to} onChange={setTo} members={members} one />
    </FormModal>
  );
}
