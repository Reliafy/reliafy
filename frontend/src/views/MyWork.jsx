import { useCallback, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { getMyWork, setWorkStatus } from "../api.js";
import LoadFailed from "../components/LoadFailed.jsx";
import { SectionHeader } from "../components/SectionPage.jsx";
import { ViewOnlyNote, useViewOnly } from "../components/MaintenanceDoor.jsx";
import { fmtDate } from "../components/MaintenanceParts.jsx";
import { PriorityChip } from "../components/PeopleParts.jsx";
import Button from "../components/ui/Button.jsx";
import Callout from "../components/ui/Callout.jsx";
import Chip from "../components/ui/Chip.jsx";
import EmptyState from "../components/ui/EmptyState.jsx";
import Loading from "../components/ui/Loading.jsx";
import Section from "../components/ui/Section.jsx";
import { formatDate } from "../dates.js";
import { MY_WORK_LISTS, canStart, myWorkText, plannedText } from "../maintenancePeople.js";
import { linesText, orderCardMeta, workOrderPath } from "../maintenanceOrders.js";
import { MY_WORK_LABEL, ORDERS_PATH } from "../navigation.js";
import { useWorkspace } from "../WorkspaceProvider.jsx";
import "./Maintenance.css";

const HELP = { guide: "maintenance-work-orders" };

// Maintenance › My work, in a team's workspace: the open work orders assigned to whoever is looking, late first,
// then this week's, then the rest, the most urgent first in each. Made for a phone: a row opens its work order,
// and Start says it's under way.
export default function MyWork() {
  const { workspace, activeTeam } = useWorkspace();
  const viewOnly = useViewOnly();
  const team = workspace !== "personal";
  const [work, setWork] = useState(null);
  const [loadError, setLoadError] = useState(null);
  const [failed, setFailed] = useState(null);
  const [starting, setStarting] = useState(null);

  const refresh = useCallback(() => {
    setLoadError(null);
    return getMyWork().then(setWork).catch(setLoadError);
  }, []);
  useEffect(() => {
    setWork(null);
    if (team) refresh();
  }, [workspace, team, refresh]);

  const start = async (w) => {
    setStarting(w.id);
    setFailed(null);
    try {
      await setWorkStatus(w.id, "in_progress");
      await refresh();
    } catch (e) {
      setFailed(e.message);
    }
    setStarting(null);
  };

  const lists = MY_WORK_LISTS.map((l) => ({ ...l, rows: work?.[l.key] || [] })).filter((l) => l.rows.length);
  return (
    <div className="app">
      <SectionHeader section="maintenance" title={MY_WORK_LABEL} help={HELP}
                     purpose={`The open work orders assigned to you${activeTeam?.name ? ` in ${activeTeam.name}` : ""}.`} />
      <ViewOnlyNote />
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
          <p className="maint-answer">{myWorkText(work)}</p>
          {failed && <Callout tone="danger">{failed}</Callout>}
          {lists.map((l) => (
            <Section key={l.key} className="ruled" label={l.title} headingLevel={2} count={l.rows.length}
                     title={l.key === "late" ? <span className="maint-overdue">{l.title}</span> : l.title}
                     aside={l.key === "this_week" ? <span className="text-muted sm">to {formatDate(work.week_ends, { weekday: true, year: false })}</span> : null}>
              <ul className="maint-cards">
                {l.rows.map((w) => (
                  <Row key={w.id} w={w} today={work.today} busy={starting != null}
                       onStart={viewOnly || !canStart(w) ? null : () => start(w)} starting={starting === w.id} />
                ))}
              </ul>
            </Section>
          ))}
        </>
      )}
    </div>
  );
}

function Row({ w, today, onStart, starting, busy }) {
  const m = orderCardMeta(w, today, fmtDate);
  const others = (w.people || []).length - 1;
  return (
    <li className={onStart ? "my-work-row cluster flex-nowrap gap-3" : undefined}>
      <Link to={workOrderPath(w.id)} className="maint-card-row">
        <span className="maint-card-title">#{w.number} {w.title}
          {w.priority && <> <PriorityChip priority={w.priority} /></>}
          {w.status === "in_progress" && <> <Chip tone="accent">In progress</Chip></>}
          {w.status === "waiting" && <> <Chip>Waiting</Chip></>}
        </span>
        <span className="maint-card-meta text-muted sm">
          <span className={m.late ? "maint-card-late" : undefined}>{m.when}</span>
          {[plannedText(w, fmtDate), w.subject?.name, w.location?.name, linesText(w), others > 0 && `with ${others} other${others === 1 ? "" : "s"}`]
            .filter(Boolean).filter((t, i, all) => all.indexOf(t) === i).map((t) => ` · ${t}`).join("")}
        </span>
      </Link>
      {onStart && (
        <Button variant="secondary" size="sm" disabled={busy} onClick={onStart} aria-label={`Start #${w.number} ${w.title}`}>
          {starting ? "Starting…" : "Start"}
        </Button>
      )}
    </li>
  );
}
