import { Link } from "react-router-dom";
import { planChangeNotes, planDraftPath } from "../maintenancePlans.js";
import Callout from "./ui/Callout.jsx";

// On a work order's page: what a change to the plan did to it since it was raised, or, on one that had
// been started and was left as it was, what the plan says now (maintenancePlans.js planChangeNotes).
export default function PlanChangeNotes({ wo }) {
  const notes = planChangeNotes(wo);
  if (!notes.length) return null;
  return (
    <div className="stack gap-3 mt-3 mb-3">
      {notes.map((n, i) => (
        <Callout key={i} tone={n.tone} role={null} title={n.title} className="m-0">
          <p className="m-0">
            {n.draft && <><Link to={planDraftPath(n.draft.id)}>Draft {n.draft.number}: {n.draft.title}</Link>, </>}{n.when}.{n.reason && ` ${n.reason}`}
          </p>
          {n.lines.map((l) => <p key={l} className="m-0">{l}</p>)}
          {n.after && <p className="m-0">{n.after}</p>}
        </Callout>
      ))}
    </div>
  );
}
