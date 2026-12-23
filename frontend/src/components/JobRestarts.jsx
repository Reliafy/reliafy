import { Link } from "react-router-dom";
import { packagePath } from "../maintenanceOrders.js";

// What a closed work order did to other work, under "What was done" on its page: the planned tasks
// it was credited with, and what it restarted. Nothing for most jobs.
export default function JobRestarts({ wo }) {
  const rows = [
    wo.also_did?.length > 0 && { key: "did", label: "It also did", list: wo.also_did },
    wo.restarted?.length > 0 && { key: "restarted", label: "It restarted", list: wo.restarted },
  ].filter(Boolean);
  if (!rows.length && !wo.taken_off?.length) return null;
  return (
    <div className="stack gap-1">
      {rows.map((r) => (
        <p key={r.key} className="m-0">
          {r.label}: {r.list.map((x, i) => (
            <span key={x.id}>{i > 0 && ", "}{x.kind === "package" ? <Link to={packagePath(x.id)}>{x.name}</Link> : x.name}</span>
          ))}.
        </p>
      ))}
      {(wo.taken_off || []).map((x) => <p key={x.task_id} className="m-0 text-muted">{x.name} was taken off it: {x.reason}.</p>)}
    </div>
  );
}
