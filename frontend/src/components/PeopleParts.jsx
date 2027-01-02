import { useCallback, useEffect, useState } from "react";
import { getMaintenancePeople } from "../api.js";
import { useRoles } from "../RolesProvider.jsx";
import { useWorkspace } from "../WorkspaceProvider.jsx";
import { MAX_PEOPLE, PRIORITIES, peopleText, priorityOf } from "../maintenancePeople.js";
import { PersonField } from "./FailureReportForms.jsx";
import { Field } from "./MaintenanceParts.jsx";
import Button from "./ui/Button.jsx";
import Chip from "./ui/Chip.jsx";
import { Select } from "./ui/Controls.jsx";
import "./PeopleParts.css";

// Who does the work and how urgent it is (docs/design-system/components/PeopleParts.md): the people a
// workspace can pick from, the field that picks them, and a priority as a chip and as a field.

// {members, groups, left, team, can_set_rates, refresh}. `members` is null in a workspace of one's own (a name is
// typed) and until they're read, so a form can always be filled in.
export function usePeople() {
  const { workspace } = useWorkspace() || {};
  const on = !!useRoles()?.has?.work_orders;
  const [people, setPeople] = useState(null);
  const refresh = useCallback(() => getMaintenancePeople().then(setPeople).catch(() => {}), []);
  useEffect(() => {
    setPeople(null);
    if (!on) return undefined;
    let live = true;
    getMaintenancePeople().then((p) => live && setPeople(p)).catch(() => {});
    return () => { live = false; };
  }, [workspace, on]);
  return { ...(people || { team: false, groups: [], left: [], can_set_rates: false }), members: people?.team ? people.members : null, refresh };
}

// Nothing where no priority is set.
export function PriorityChip({ priority }) {
  const p = priorityOf(priority);
  return p ? <Chip tone={p.tone}>{p.label}</Chip> : null;
}

export function PriorityField({ value, onChange, label = "Priority" }) {
  return (
    <Field label={label} optional>
      <Select value={value || ""} onChange={(e) => onChange(e.target.value)}>
        <option value="">None</option>
        {PRIORITIES.map((p) => <option key={p.value} value={p.value}>{p.label}</option>)}
      </Select>
    </Field>
  );
}

// "Assigned to Sam Lee, Robin Hart and Acme Pumps."
export const AssignedTo = ({ people }) => <span className="wrap-anywhere">{people?.length ? `Assigned to ${peopleText(people)}` : "Not assigned"}</span>;

const NOBODY = { uid: null, name: "" };

// The people on a job: the lead, then up to nine others, each picked from the team or typed.
//   value     [{uid, name}], the lead first; blank ones are left out when it's sent (peopleToSend). The lead can
//             be a group, {group_id, name}: anyone in it can take the job
//   team      what usePeople() gives
//   one       a single person: no others can be added
//   optional  false where somebody has to be chosen
export function PeopleField({ label = "Assigned to", value, onChange, team = {}, emptyLabel = "Nobody", one = false, optional = true }) {
  const rows = value.length ? value : [NOBODY];
  const set = (i, person) => onChange(rows.map((x, n) => (n === i ? person : x)));
  const lead = rows[0];
  const props = { members: team.members, exact: true, typedHelp: "They have no My work page here: tell them yourself." };
  return (
    <>
      <PersonField label={label} value={lead} onChange={(p) => set(0, p)} emptyLabel={emptyLabel} optional={optional} groups={team.groups} {...props} />
      {lead.group_id && !one && <p className="text-muted sm m-0">It&apos;s in the My work of everyone in {lead.name} until one of them takes it.</p>}
      {rows.slice(1).map((person, i) => (
        // Told apart by place: two boxes can both be empty.
        <div key={i} className="cluster flex-nowrap items-start people-other">
          <div className="stack">
            <PersonField label="With" value={person} onChange={(p) => set(i + 1, p)} emptyLabel="Choose somebody…" {...props} />
          </div>
          <span className="people-off">
            <Button variant="link" size="sm" onClick={() => onChange(rows.filter((_, n) => n !== i + 1))}
                    aria-label={`Take ${person.name || "them"} off`}>Take off</Button>
          </span>
        </div>
      ))}
      {!one && (lead.uid || lead.group_id || lead.name) && rows.length < MAX_PEOPLE && (
        <div><Button variant="link" size="sm" onClick={() => onChange([...rows, { ...NOBODY }])}>Add somebody else</Button></div>
      )}
    </>
  );
}
