import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { getUsual, setUsual } from "../api.js";
import { useRoles } from "../RolesProvider.jsx";
import { packagePath } from "../maintenanceOrders.js";
import { openJobsText, peopleToSend, samePeople, usualText } from "../maintenancePeople.js";
import { useViewOnly } from "./MaintenanceDoor.jsx";
import { PeopleField, PriorityField, usePeople } from "./PeopleParts.jsx";
import Button from "./ui/Button.jsx";
import { Checkbox } from "./ui/Controls.jsx";
import FormModal from "./ui/FormModal.jsx";
import { Cluster } from "./ui/Layout.jsx";

// Who usually does a task or a package, and how urgent its jobs are: one line, with Change…. Each job raised
// from it starts with them. It reads and saves itself (docs/design-system/components/PeopleParts.md).
//   wrap(body)   the section it goes in; nothing at all is drawn until it's read, or with work orders off
export default function UsualWork({ targetId, stamp = "", disabled = false, wrap = (body) => body }) {
  const viewOnly = useViewOnly();
  const on = !!useRoles()?.has?.work_orders;
  const [usual, setIt] = useState(null);
  const [editing, setEditing] = useState(false);
  const [said, setSaid] = useState("");
  useEffect(() => {
    setIt(null);
    setSaid("");
    if (!on) return undefined;
    let live = true;
    getUsual(targetId).then((u) => live && setIt(u)).catch(() => {});
    return () => { live = false; };
  }, [targetId, stamp, on]);
  if (!usual) return null;
  if (usual.raised_by) {
    return wrap(<p className="text-muted m-0">Its work is on the jobs of <Link to={packagePath(usual.raised_by.id)}>{usual.raised_by.name}</Link>,
      which says who does them.</p>);
  }
  return wrap(
    <>
      <Cluster>
        <span className="wrap-anywhere">{usualText(usual)}</span>
        {!viewOnly && <Button variant="secondary" size="sm" disabled={disabled} onClick={() => setEditing(true)}>Change…</Button>}
      </Cluster>
      {said && <p className="text-muted sm m-0" role="status">{said}</p>}
      {editing && (
        <UsualModal usual={usual} onClose={() => setEditing(false)}
                    onDone={(next, text) => { setIt(next); setSaid(text); setEditing(false); }} />
      )}
    </>,
  );
}

function UsualModal({ usual, onClose, onDone }) {
  const team = usePeople();
  const [people, setPeople] = useState(usual.people);
  const [priority, setPriority] = useState(usual.priority || "");
  const [openToo, setOpenToo] = useState(false);
  const waiting = usual.open_jobs.filter((j) => !j.started);
  const same = samePeople(people, usual.people) && priority === (usual.priority || "");
  return (
    <FormModal title={`Who usually does ${usual.name}`} submitLabel="Save" canSubmit={!same} missing={same ? "Change who does it, or its priority." : null} onClose={onClose}
               note={waiting.length && !openToo ? "Its open jobs stay as they are." : null}
               onSubmit={async () => {
                 const next = await setUsual(usual.id, { people: peopleToSend(people), priority, open_jobs: openToo });
                 onDone(next, next.changed ? `Saved, and ${openJobsText(next.changed)} changed.` : "Saved.");
               }}>
      <PeopleField label="Usually done by" value={people} onChange={setPeople} team={team} />
      <PriorityField label="Priority of its jobs" value={priority} onChange={setPriority} />
      {waiting.length > 0 && (
        <Checkbox checked={openToo} onChange={(e) => setOpenToo(e.target.checked)}
                  label={`Change ${waiting.length === 1 ? "its open job that hasn't" : `its ${waiting.length} open jobs that haven't`} started too: ${waiting.map((j) => `#${j.number}`).join(", ")}`} />
      )}
    </FormModal>
  );
}
