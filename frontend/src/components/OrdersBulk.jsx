import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { assignWorkOrders, handOver, planWorkOrders, prioritiseWorkOrders } from "../api.js";
import { MAX_SHEETS, sheetsPath } from "../jobSheet.js";
import { MAX_TICKED, PRIORITIES, assignedText, handedText, leftText, peopleToSend, personName, plannedOnText, priorityText } from "../maintenancePeople.js";
import { Field, fmtDate } from "./MaintenanceParts.jsx";
import { PeopleField } from "./PeopleParts.jsx";
import PickBar from "./PickBar.jsx";
import Button from "./ui/Button.jsx";
import Callout from "./ui/Callout.jsx";
import { Checkbox, Select } from "./ui/Controls.jsx";
import { DateInput } from "./ui/DateTimeInput.jsx";
import FormModal from "./ui/FormModal.jsx";

const orders = (n) => `${n} work order${n === 1 ? "" : "s"}`;

// Orders: what can be done with the ticked work orders at once: who does them, how urgent they are, the day
// they're planned for, and their sheets to print. onDone(said): the list is read again and nothing is ticked.
export default function OrdersPickBar({ rows, team, onClear, onDone }) {
  const [doing, setDoing] = useState(null); // "assign" | "priority" | "planned"
  const navigate = useNavigate();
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
        <Button variant="secondary" size="sm" disabled={n > MAX_SHEETS} reason={n > MAX_SHEETS ? `At most ${MAX_SHEETS} print at once.` : undefined}
                onClick={() => navigate(sheetsPath({ ids: rows.map((w) => w.id) }), { state: { back: `${window.location.pathname}${window.location.search}` } })}>Print…</Button>
      </PickBar>
      {doing === "assign" && <AssignModal {...props} team={team} />}
      {doing === "priority" && <PriorityModal {...props} />}
      {doing === "planned" && <PlannedModal {...props} />}
    </>
  );
}

// Taking something off is ticked on purpose, never what an empty form does.
function AssignModal({ ids, team, onClose, onDone }) {
  const [people, setPeople] = useState([]);
  const [nobody, setNobody] = useState(false);
  const chosen = nobody ? [] : people.filter((p) => p.uid || p.group_id || p.name?.trim());
  return (
    <FormModal title={`Assign ${orders(ids.length)}`} submitLabel={nobody ? "Take everybody off" : "Assign"} onClose={onClose}
               canSubmit={nobody || chosen.length > 0} missing="Choose who does them."
               note={nobody ? null : "They replace whoever each one is assigned to now."}
               onSubmit={async () => {
                 await assignWorkOrders(ids, peopleToSend(chosen));
                 onDone(assignedText(ids.length, chosen));
               }}>
      {!nobody && <PeopleField value={people} onChange={setPeople} team={team} emptyLabel="Choose somebody…" optional={false} />}
      <Checkbox checked={nobody} onChange={(e) => setNobody(e.target.checked)} label="Assign them to nobody" />
    </FormModal>
  );
}

const NONE = "none";

function PriorityModal({ ids, onClose, onDone }) {
  const [value, setValue] = useState("");
  const priority = value === NONE ? "" : value;
  return (
    <FormModal title={`Priority of ${orders(ids.length)}`} submitLabel="Set priority" onClose={onClose}
               canSubmit={!!value} missing="Choose a priority."
               onSubmit={async () => {
                 await prioritiseWorkOrders(ids, priority || null);
                 onDone(priorityText(ids.length, priority));
               }}>
      <Field label="Priority">
        <Select value={value} onChange={(e) => setValue(e.target.value)}>
          <option value="">Choose…</option>
          {PRIORITIES.map((p) => <option key={p.value} value={p.value}>{p.label}</option>)}
          <option value={NONE}>None</option>
        </Select>
      </Field>
    </FormModal>
  );
}

function PlannedModal({ ids, onClose, onDone }) {
  const [day, setDay] = useState("");
  const [none, setNone] = useState(false);
  return (
    <FormModal title={`Plan ${orders(ids.length)}`} submitLabel={none ? "Take the date off" : "Plan them"} onClose={onClose}
               canSubmit={none || !!day} missing="Choose a day." note="When they're due doesn't change."
               onSubmit={async () => {
                 await planWorkOrders(ids, none ? null : day);
                 onDone(plannedOnText(ids.length, none ? "" : fmtDate(day)));
               }}>
      {!none && <Field label="Planned for"><DateInput value={day} onChange={(e) => setDay(e.target.value)} /></Field>}
      <Checkbox checked={none} onChange={(e) => setNone(e.target.checked)} label="No planned date" />
    </FormModal>
  );
}

// Somebody who has left the team and still has work here, or a group with nobody in it now: said once, with
// everything of theirs given to somebody else in one go. onDone(said).
export function WhoLeft({ team, viewOnly, onDone }) {
  const [giving, setGiving] = useState(null);
  const left = team.left || [];
  if (!left.length) return null;
  return (
    <>
      <Callout tone="warning" role={null}>
        {left.map((p) => (
          <p key={p.uid} className="m-0">
            {leftText(p)}{" "}
            {!viewOnly && <Button variant="link" onClick={() => setGiving(p)}>{p.group ? "Give it to somebody else…" : `Give ${p.name ? `${p.name}'s` : "their"} work to somebody else…`}</Button>}
          </p>
        ))}
      </Callout>
      {giving && (
        <HandOver from={giving} team={team} onClose={() => setGiving(null)} onDone={(said) => { setGiving(null); onDone(said); }} />
      )}
    </>
  );
}

function HandOver({ from, team, onClose, onDone }) {
  const [to, setTo] = useState([]);
  const [nobody, setNobody] = useState(false);
  const person = nobody ? null : peopleToSend(to)[0] || null;
  return (
    <FormModal title={from.group ? `Give the work of ${from.name} to somebody else` : `Give ${from.name}'s work to somebody else`} submitLabel={nobody ? "Leave it with nobody" : "Give it to them"} onClose={onClose}
               canSubmit={nobody || !!person} missing="Choose who takes it on."
               note="Closed work orders keep the name they were done under."
               onSubmit={async () => onDone(handedText(await handOver(from.uid, person), person ? personName(to[0]).trim() : ""))}>
      <p>{leftText(from)}</p>
      {!nobody && <PeopleField label="Give it to" value={to} onChange={setTo} team={team} emptyLabel="Choose somebody…" optional={false} one />}
      <Checkbox checked={nobody} onChange={(e) => setNobody(e.target.checked)} label="Leave it with nobody for now" />
    </FormModal>
  );
}
