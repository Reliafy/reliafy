import { useEffect, useMemo, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { getAlreadyReported, openWorkOrder, raisePackageVisit, setWorkStatus, takeWorkOrder } from "../api.js";
import { useAuth } from "../AuthProvider.jsx";
import { canStart, groupToTakeFrom, peopleText } from "../maintenancePeople.js";
import { workOrderPath } from "../maintenanceOrders.js";
import { jobStep, mayStart, requestPath, waitingText, workHere } from "../maintenanceRequests.js";
import { useWorkManagementOn } from "../ConfigProvider.jsx";
import usePhone from "../usePhone.js";
import { useCmms } from "../RolesProvider.jsx";
import { useViewOnly } from "./MaintenanceDoor.jsx";
import { fmtDate, today } from "./MaintenanceParts.jsx";
import { PriorityChip } from "./PeopleParts.jsx";
import ReportProblem from "./ReportProblem.jsx";
import Button from "./ui/Button.jsx";
import Callout from "./ui/Callout.jsx";
import Section from "./ui/Section.jsx";

// The top of an asset's, an item's or a place's page on a phone, for somebody standing at it (a scanned label opens
// it): report a problem, what others have reported that nobody has answered yet (on it, inside it, or on what it's in),
// the jobs open here, and what's due that has no job yet, each a thumb's reach from a start.
//   on    {id, name}
//   view  the page's own read: its work_orders, tasks and (a position's) item_tasks
export default function PhoneAsset({ on, view, onChanged }) {
  const navigate = useNavigate();
  const cmms = useCmms();
  const phone = usePhone();
  const workOrders = useWorkManagementOn() && cmms;
  const viewOnly = useViewOnly();
  const { user } = useAuth();
  const [busy, setBusy] = useState(null);
  const [failed, setFailed] = useState(null);
  const day = today();
  const { open, due } = useMemo(() => workHere(view, day), [view, day]);
  const [reported, setReported] = useState(null); // {waiting, more_waiting}; read again with the page (`view`)
  const wanted = cmms && phone;
  useEffect(() => {
    if (!wanted) return undefined;
    let live = true;
    getAlreadyReported(on.id).then((d) => live && setReported(d), () => {}); // a help: the page works without it
    return () => { live = false; };
  }, [wanted, on.id, view]);
  if (!wanted) return null;
  const run = async (key, work) => {
    setBusy(key);
    setFailed(null);
    try {
      const to = await work();
      if (to) return navigate(workOrderPath(to));
    } catch (e) {
      setFailed(e.message);
    }
    setBusy(null);
    return onChanged();
  };
  // A job that's mine or nobody's starts; one my group has is taken; somebody else's only opens.
  const next = (w) => {
    if (viewOnly) return null;
    if (groupToTakeFrom(w)) return { label: "Take it", go: () => run(w.id, () => takeWorkOrder(w.id).then(() => null)) };
    return canStart(w) && mayStart(w, user?.uid) ? { label: "Start", go: () => run(w.id, () => setWorkStatus(w.id, "in_progress").then(() => w.id)) } : null;
  };
  // Work that's due with no job: starting it raises the job, or its package's visit, and opens it under way.
  const start = (d) => run(d.key, async () => {
    const id = d.package ? (await raisePackageVisit(d.package.id)).work_order.id
      : (await openWorkOrder({ type: "preventive", task_id: d.task.id, due: d.due })).id;
    await setWorkStatus(id, "in_progress");
    return id;
  });
  return (
    <div className="phone-asset stack gap-4">
      <ReportProblem on={on} variant={viewOnly ? "primary" : "secondary"} className="phone-asset-report" onSent={onChanged} />
      {failed && <Callout tone="danger">{failed}</Callout>}
      {reported?.waiting?.length > 0 && (
        <Section className="ruled" headingLevel={2} title="Reported, not answered yet" count={reported.waiting.length + reported.more_waiting}>
          <ul className="maint-cards">
            {reported.waiting.map((r) => (
              <li key={r.id}>
                <Link to={requestPath(r.id)} className="maint-card-row">
                  <span className="maint-card-title">{r.title}{r.priority && r.priority !== "normal" && <> <PriorityChip priority={r.priority} /></>}</span>
                  <span className="maint-card-meta text-muted sm">{waitingText(r, fmtDate)}</span>
                </Link>
              </li>
            ))}
          </ul>
        </Section>
      )}
      {workOrders && (open.length > 0 || due.length > 0) && (
        <Section className="ruled" headingLevel={2} title="Work here" count={open.length + due.length}>
          <ul className="maint-cards">
            {open.map((w) => {
              const n = next(w);
              return (
                <li key={w.id} className="my-work-row cluster flex-nowrap gap-3">
                  <Link to={workOrderPath(w.id)} className="maint-card-row">
                    <span className="maint-card-title">#{w.number} {w.title}{w.priority && <> <PriorityChip priority={w.priority} /></>}</span>
                    <span className="maint-card-meta text-muted sm"><span className={w.overdue ? "maint-card-late" : undefined}>{jobStep(w, fmtDate)}</span>{w.people?.length ? ` · ${peopleText(w.people)}` : ""}</span>
                  </Link>
                  {n && <Button variant="secondary" disabled={busy != null} onClick={n.go} aria-label={`${n.label}: #${w.number} ${w.title}`}>{busy === w.id ? "Saving…" : n.label}</Button>}
                </li>
              );
            })}
            {due.map((d) => (
              <li key={d.key} className="my-work-row cluster flex-nowrap gap-3">
                <span className="maint-card-row">
                  <span className="maint-card-title">{d.name}</span>
                  <span className="maint-card-meta text-muted sm"><span className={d.overdue ? "maint-card-late" : undefined}>due {fmtDate(d.due)}</span>{d.tasks > 1 ? ` · ${d.tasks} tasks` : ""} · no job yet</span>
                </span>
                {!viewOnly && <Button variant="secondary" disabled={busy != null} onClick={() => start(d)} aria-label={`Start: ${d.name}`}>{busy === d.key ? "Starting…" : "Start"}</Button>}
              </li>
            ))}
          </ul>
        </Section>
      )}
    </div>
  );
}
