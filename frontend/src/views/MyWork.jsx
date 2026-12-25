import { useCallback, useEffect, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { getMyWork, setWorkStatus, takeWorkOrder } from "../api.js";
import { APPROVALS_PATH } from "../approvals.js";
import LoadFailed from "../components/LoadFailed.jsx";
import { SectionHeader } from "../components/SectionPage.jsx";
import { useConfirm } from "../components/ConfirmProvider.jsx";
import { ViewOnlyNote, useViewOnly } from "../components/MaintenanceDoor.jsx";
import { fmtDate } from "../components/MaintenanceParts.jsx";
import { PriorityChip } from "../components/PeopleParts.jsx";
import ReportProblem from "../components/ReportProblem.jsx";
import WhatIReported from "../components/WhatIReported.jsx";
import Button from "../components/ui/Button.jsx";
import Callout from "../components/ui/Callout.jsx";
import Chip from "../components/ui/Chip.jsx";
import EmptyState from "../components/ui/EmptyState.jsx";
import Loading from "../components/ui/Loading.jsx";
import Section from "../components/ui/Section.jsx";
import { formatDate } from "../dates.js";
import { MY_WORK_LISTS, MY_WORK_PATH, approvalsText, canStart, groupName, groupToTakeFrom, myWorkText, plannedText } from "../maintenancePeople.js";
import { LEGAL_MARK, linesText, orderCardMeta, workOrderPath } from "../maintenanceOrders.js";
import { MY_WORK_LABEL, ORDERS_PATH } from "../navigation.js";
import { MAX_SHEETS, sheetsPath } from "../jobSheet.js";
import { startWarning, waitsText } from "../relatedJobs.js";
import { useRoles } from "../RolesProvider.jsx";
import { shortPartsText } from "../stores.js";
import { useWorkspace } from "../WorkspaceProvider.jsx";
import "./Maintenance.css";

const HELP = { guide: "maintenance-work-orders" };

// Maintenance › My work, in a team's workspace: the open work orders assigned to whoever is looking, late first,
// then this week's, then the rest, the most urgent first in each. Made for a phone: a row opens its work order,
// and Start says it's under way. One given to a group they're in is here too, to take, until somebody has.
export default function MyWork() {
  const { workspace, activeTeam } = useWorkspace();
  const viewOnly = useViewOnly();
  const navigate = useNavigate();
  const confirm = useConfirm();
  const { waiting = 0 } = useRoles() || {};
  const team = workspace !== "personal";
  const [work, setWork] = useState(null);
  const [loadError, setLoadError] = useState(null);
  const [failed, setFailed] = useState(null);
  const [busy, setBusy] = useState(null); // the work order being started or taken
  const [reports, setReports] = useState(0); // problems reported from here: what I reported is read again

  const refresh = useCallback(() => {
    setLoadError(null);
    return getMyWork().then(setWork).catch(setLoadError);
  }, []);
  useEffect(() => {
    setWork(null);
    if (team) refresh();
  }, [workspace, team, refresh]);

  const change = async (w, how) => {
    setBusy(w.id);
    setFailed(null);
    try {
      await how(w.id);
    } catch (e) {
      setFailed(e.message);
    }
    await refresh(); // refused too: somebody else may have just taken it
    setBusy(null);
  };
  // Starting one that waits for another says so first.
  const start = async (w) => {
    const warning = startWarning(w);
    if (!warning || await confirm(warning)) await change(w, (id) => setWorkStatus(id, "in_progress"));
  };
  // What a row's button does: takes a group's, starts mine.
  const next = (w) => {
    if (viewOnly) return null;
    if (groupToTakeFrom(w)) return { label: "Take it", doing: "Taking…", go: () => change(w, takeWorkOrder) };
    return canStart(w) ? { label: "Start", doing: "Starting…", go: () => start(w) } : null;
  };

  // On paper: what's late, and this week's.
  const soon = [...(work?.late || []), ...(work?.this_week || [])].slice(0, MAX_SHEETS).map((w) => w.id);
  const lists = MY_WORK_LISTS.map((l) => ({ ...l, rows: work?.[l.key] || [] })).filter((l) => l.rows.length);
  return (
    <div className="app">
      <SectionHeader section="maintenance" title={MY_WORK_LABEL} help={HELP}
                     purpose={`The open work orders assigned to you${activeTeam?.name ? ` in ${activeTeam.name}` : ""}.`}
                     actions={team ? <ReportProblem onSent={() => setReports((n) => n + 1)} /> : null} />
      <ViewOnlyNote report={team} />
      {team && waiting > 0 && <p className="maint-answer"><Link to={APPROVALS_PATH}>{approvalsText(waiting)}</Link></p>}
      {!team ? (
        <EmptyState level={2} title="My work is for a team's workspace"
                    body={<>In your own, every work order is yours. They&apos;re all on <Link to={ORDERS_PATH}>Orders</Link>.</>} />
      ) : loadError && !work ? (
        <LoadFailed what="Couldn't load your work." error={loadError} onRetry={refresh} />
      ) : work === null ? <Loading card /> : lists.length === 0 ? (
        <EmptyState level={2} title={myWorkText(work)}
                    body={<>Work orders assigned to you show here. Everyone&apos;s are on <Link to={ORDERS_PATH}>Orders</Link>.</>} />
      ) : (
        <>
          <div className="cluster justify-between items-baseline">
            <p className="maint-answer">{myWorkText(work)}</p>
            {soon.length > 0 && (
              <Button variant="link" className="quiet" onClick={() => navigate(sheetsPath({ ids: soon }), { state: { back: MY_WORK_PATH } })}>
                {work.late.length ? "Print what's late and this week's" : "Print this week's"}</Button>
            )}
          </div>
          {failed && <Callout tone="danger">{failed}</Callout>}
          {lists.map((l) => (
            <Section key={l.key} className="ruled" label={l.title} headingLevel={2} count={l.rows.length}
                     title={l.key === "late" ? <span className="maint-overdue">{l.title}</span> : l.title}
                     aside={l.key === "this_week" ? <span className="text-muted sm">to {formatDate(work.week_ends, { weekday: true, year: false })}</span> : null}>
              <ul className="maint-cards">
                {l.rows.map((w) => (
                  <Row key={w.id} w={w} today={work.today} next={next(w)} busy={busy} />
                ))}
              </ul>
            </Section>
          ))}
        </>
      )}
      {team && <WhatIReported stamp={reports} />}
    </div>
  );
}

function Row({ w, today, next, busy }) {
  const m = orderCardMeta(w, today, fmtDate);
  const others = (w.people || []).length - 1;
  const group = groupToTakeFrom(w);
  return (
    <li className={next ? "my-work-row cluster flex-nowrap gap-3" : undefined}>
      <Link to={workOrderPath(w.id)} className="maint-card-row">
        <span className="maint-card-title">#{w.number} {w.title}
          {w.priority && <> <PriorityChip priority={w.priority} /></>}
          {w.by_law && <> <Chip>{LEGAL_MARK}</Chip></>}
          {w.status === "in_progress" && <> <Chip tone="accent">In progress</Chip></>}
          {w.status === "waiting" && <> <Chip>Waiting</Chip></>}
          {w.short_parts?.length > 0 && <> <Chip tone="danger">Short of parts</Chip></>}
          {waitsText(w) && <> <Chip tone="warning">{waitsText(w)}</Chip></>}
        </span>
        <span className="maint-card-meta text-muted sm">
          <span className={m.late ? "maint-card-late" : undefined}>{m.when}</span>
          {[group && `for ${groupName(group)}`, plannedText(w, fmtDate), w.subject?.name, w.location?.name, linesText(w), shortPartsText(w.short_parts), others > 0 && `with ${others} other${others === 1 ? "" : "s"}`]
            .filter(Boolean).filter((t, i, all) => all.indexOf(t) === i).map((t) => ` · ${t}`).join("")}
        </span>
      </Link>
      {next && (
        <Button variant="secondary" size="sm" disabled={busy != null} onClick={next.go} aria-label={`${next.label}: #${w.number} ${w.title}`}>
          {busy === w.id ? next.doing : next.label}
        </Button>
      )}
    </li>
  );
}
