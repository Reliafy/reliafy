import { useState } from "react";
import { joinNames } from "../../approvals.js";
import { useRoles } from "../../RolesProvider.jsx";
import Modal from "../Modal.jsx";
import Button from "../ui/Button.jsx";
import Select from "../Select.jsx";
import { DateInput } from "../ui/DateTimeInput.jsx";
import { TextInput } from "../ui/Controls.jsx";
import Field from "../ui/Field.jsx";
import FormModal from "../ui/FormModal.jsx";
import PeopleList from "./PeopleList.jsx";

const usedBy = (group) => (group?.used_by.length ? `Used by ${joinNames(group.used_by.map((r) => `“${r.title}”`))}.` : null);

// Who is in a group, for someone who can't change it.
export function MembersModal({ group, onClose }) {
  return (
    <Modal title={group.name} onClose={onClose} footer={<Button onClick={onClose}>Done</Button>}>
      <ul className="appr-members">{group.people.map((p) => (
        <li key={p.uid}>{p.name}{!p.can_answer && <span className="text-muted sm"> · {p.why_not}</span>}</li>))}</ul>
      {usedBy(group) && <p className="text-muted sm">{usedBy(group)}</p>}
    </Modal>
  );
}

// A group: its name and the people in it.
export function GroupModal({ api, settings, group = null, onSaved, onClose, onRemove }) {
  const orders = !!useRoles()?.has?.work_orders;
  const [name, setName] = useState(group?.name || "");
  const [people, setPeople] = useState(() => (group?.people || []).map((p) => p.uid));
  // Someone who has left the team is still listed, to take out.
  const here = new Set(settings.people.map((p) => p.uid));
  const listed = [...settings.people, ...(group?.people || []).filter((p) => !here.has(p.uid))];
  const missing = !name.trim() ? "Give the group a name." : !people.length ? "Tick at least one person." : null;
  return (
    <FormModal title={group ? "Change a group" : "Add a group"} submitLabel={group ? "Save changes" : "Add the group"}
               canSubmit={!missing} missing={missing} note={usedBy(group)} onClose={onClose}
               start={onRemove && (({ busy }) => <Button variant="danger" disabled={busy} onClick={onRemove}>Remove…</Button>)}
               onSubmit={async () => onSaved(await api.saveGroup({ id: group?.id, rev: group?.rev, name: name.trim(), people }))}>
      <Field label="Name"><TextInput autoFocus value={name} maxLength={80} onChange={(e) => setName(e.target.value)} /></Field>
      <Field label="People" as="fieldset" help={`Being in a group doesn't change what someone can do elsewhere. People who can only view may approve too.${orders ? " A work order can be given to a group: anyone in it can take it." : ""}`}>
        <PeopleList people={listed} value={people} label="People" onChange={setPeople} />
      </Field>
    </FormModal>
  );
}

// Who answers for someone between two days. An administrator can name one for
// anyone; everyone else for themselves.
export function StandInModal({ api, settings, onSaved, onClose }) {
  const [person, setPerson] = useState(settings.me);
  const [standIn, setStandIn] = useState("");
  const [from, setFrom] = useState(settings.today);
  const [to, setTo] = useState("");
  const named = (p) => ({ value: p.uid, label: p.uid === settings.me ? `${p.name} (you)` : p.name });
  const mine = person === settings.me;
  const missing = !standIn ? "Choose who stands in." : !from || !to ? "Enter the first and last day away." : null;
  return (
    <FormModal title="Name a stand-in" submitLabel="Save" canSubmit={!missing} missing={missing} onClose={onClose}
               onSubmit={async () => onSaved(await api.setStandIn({ standIn, from, to, person: mine ? undefined : person }))}>
      {settings.can_change && (
        <Field label="Who is away"><Select value={person} options={settings.people.map(named)} onChange={setPerson} /></Field>
      )}
      <Field label={mine ? "Who answers for you" : "Who answers for them"}
             help={`They answer in ${mine ? "your" : "the other person's"} name, and the request shows both.`}>
        <Select value={standIn} placeholder="Choose someone…" onChange={setStandIn}
                options={settings.people.filter((p) => p.can_answer && p.uid !== person).map(named)} />
      </Field>
      <div className="cluster gap-3">
        <Field label="First day away"><DateInput value={from} onChange={(e) => setFrom(e.target.value)} /></Field>
        <Field label="Last day away"><DateInput value={to} min={from} onChange={(e) => setTo(e.target.value)} /></Field>
      </div>
    </FormModal>
  );
}
