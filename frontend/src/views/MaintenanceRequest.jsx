import { useCallback, useEffect, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { deleteFieldReport, getAlreadyReported, getRequest, keepFieldReport, linkRequest, reopenRequest, setFieldReportStatus } from "../api.js";
import ApprovalLine from "../components/approvals/ApprovalLine.jsx";
import { useConfirm } from "../components/ConfirmProvider.jsx";
import LoadFailed from "../components/LoadFailed.jsx";
import { ViewOnlyNote, useViewOnly } from "../components/MaintenanceDoor.jsx";
import { fmtDate, today } from "../components/MaintenanceParts.jsx";
import Panel from "../components/Panel.jsx";
import { PriorityChip } from "../components/PeopleParts.jsx";
import ReportMedia from "../components/ReportMedia.jsx";
import RequestAnswer from "../components/RequestAnswers.jsx";
import Button from "../components/ui/Button.jsx";
import Callout from "../components/ui/Callout.jsx";
import Chip from "../components/ui/Chip.jsx";
import EmptyState from "../components/ui/EmptyState.jsx";
import Loading from "../components/ui/Loading.jsx";
import PageHeader from "../components/ui/PageHeader.jsx";
import Toast from "../components/ui/Toast.jsx";
import { PageTitle } from "../components/usePageTitle.js";
import { useWorkManagementOn } from "../ConfigProvider.jsx";
import { arrivingText, keepText, takenText } from "../fieldReports.js";
import { workOrderPath } from "../maintenanceOrders.js";
import { JOB_WAITS, REQUESTS_PATH, WAITS_ALREADY, answeredText, answersFor, goesNotice, insteadText, jobStep, jobWaiting, outcome, requestPath, requestState, waitingText } from "../maintenanceRequests.js";
import { subjectPath } from "../maintenanceSubjects.js";
import { REQUESTS_LABEL } from "../navigation.js";
import { requestsChanged } from "../useRequestCount.js";
import "./Maintenance.css";

// One request (/maintenance/inbox/:id): what somebody reported, with its photos and any sound; what's open on the
// same asset already, so a second report of one thing joins its job; and what became of it.
export default function MaintenanceRequest() {
  const { id } = useParams();
  const navigate = useNavigate();
  const confirm = useConfirm();
  const viewOnly = useViewOnly();
  const cantKeep = useViewOnly({ keepReports: true }); // Keep and Delete outlast a person's own plan
  const workOrders = useWorkManagementOn();
  const [r, setR] = useState(null);
  const [error, setError] = useState(null);
  const [failed, setFailed] = useState(null);
  const [busy, setBusy] = useState(false);
  const [how, setHow] = useState(null);
  const [picked, setPicked] = useState(null); // the open job to add it to, picked before the dialog
  const [said, setSaid] = useState(null);

  const load = useCallback(() => {
    setError(null);
    return getRequest(id).then(setR, setError);
  }, [id]);
  useEffect(() => { setR(null); load(); }, [load]);

  if (error && !r) return <div className="app"><LoadFailed header onRetry={load} error={error} notFound="Request not found." to={REQUESTS_PATH} label="Open the requests" /></div>;
  if (!r) return <div className="app"><Loading card /></div>;

  const answered = (text, job) => {
    setHow(null);
    setSaid({ text, job, at: Date.now() });
    requestsChanged();
    load();
  };
  // A change with no form of its own.
  const act = async (work, text = "") => {
    setBusy(true);
    setFailed(null);
    try {
      const job = await work();
      if (text) setSaid({ text: typeof text === "function" ? text(job) : text, job: typeof text === "function" ? job : null, at: Date.now() });
    } catch (e) {
      setFailed(e.message);
    }
    requestsChanged();
    await load(); // refused too: somebody else may have just answered it
    setBusy(false);
  };
  const remove = async () => {
    if (await confirm({
      title: "Delete what this request says?",
      body: `Its words, photos and sound are deleted for good${r.answer?.work_order ? ". What's on its job stays there" : ""}. The record that somebody asked stays.`,
      confirmLabel: "Delete it",
    })) await act(() => deleteFieldReport(r.id));
  };
  // Everything somebody could do with it, greyed for a person who may only read.
  const can = answersFor(r, { canEdit: true, workOrders });
  const waits = can.raise && jobWaiting(r); // one job from it at a time
  const keep = () => act(() => keepFieldReport(r.id, !r.keep), r.keep ? "It goes on its day again." : "Kept until you say otherwise.");
  const goes = goesNotice(r, { today: today(), fmt: fmtDate, workOrders });
  const markDone = async () => {
    const waiting = jobWaiting(r);
    if (!waiting || await confirm({ title: `Mark request #${r.number} done?`, body: `${WAITS_ALREADY}. ${insteadText("done", waiting)}`,
      confirmLabel: "Mark it done", destructive: false })) await act(() => setFieldReportStatus(r.id, "done"), "Marked done.");
  };
  const state = requestState(r.state);
  const o = outcome(r, fmtDate);
  const off = !!viewOnly || busy;
  return (
    <div className="app">
      <PageTitle name={`Request #${r.number}`} />
      <PageHeader
        crumbs={[{ label: REQUESTS_LABEL, to: REQUESTS_PATH }]}
        title={`#${r.number} ${r.title}`}
        badges={<><Chip tone={state.tone}>{state.label}</Chip>{r.priority && <> <PriorityChip priority={r.priority} /></>}</>}
        meta={`Reported by ${r.by_name || "somebody"}, ${takenText(r.taken_at) || fmtDate(r.made_on)}`}
        id={r.id}
        actions={(
          <>
            {can.reopen && <Button variant="secondary" disabled={off} onClick={() => act(() => reopenRequest(r.id), "Back with the new ones.")}>Open again</Button>}
            {can.decline && <Button variant="secondary" disabled={off} onClick={() => setHow("decline")}>Decline…</Button>}
            {can.link && <Button variant="secondary" disabled={off} onClick={() => { setPicked(null); setHow("link"); }}>Add to an open job…</Button>}
          </>
        )}
        primary={can.raise ? <Button disabled={off || !!waits} reason={waits && JOB_WAITS} onClick={() => setHow("raise")}>Raise a job…</Button>
          : can.decline && r.status !== "done" ? <Button disabled={off} onClick={markDone}>Mark it done</Button> : null}
        menu={r.expired || (viewOnly && cantKeep) ? null : (
          <>
            {!viewOnly && can.raise && !r.answer && r.status !== "done" && (
              <button className="ovm-item" onClick={markDone}>Mark it done{waits && "…"}</button>
            )}
            {!cantKeep && <button className="ovm-item" onClick={keep}>{r.keep ? "Stop keeping it" : "Keep it"}</button>}
            {!cantKeep && <button className="ovm-item danger" onClick={remove}>Delete what it says…</button>}
          </>
        )}
      />
      <ViewOnlyNote>{cantKeep ? null : "You can still keep or delete a request."}</ViewOnlyNote>
      {failed && <Callout tone="danger">{failed}</Callout>}
      {goes && (
        <Callout tone="warning" role={null} actions={!cantKeep && <Button variant="secondary" size="sm" disabled={busy} onClick={keep}>Keep it</Button>}>
          <p className="m-0">{goes}</p>
        </Callout>
      )}
      <ApprovalLine about={r.id} at={r} />
      <Panel mode="inline" bare className="maint-record" ariaLabel={`Request ${r.number}`}>
        {(r.answer || r.state !== "new") && (
          <Panel.Section title="What became of it" headingLevel={2} page>
            <p className="m-0">{o.job ? <><Link to={workOrderPath(o.job.id)}>Job #{o.job.number} {o.job.title}</Link>: {jobStep(o.job, fmtDate)}.</> : r.answer ? null : `Marked ${r.status === "done" ? "done" : "read"} with no job.`}</p>
            {r.answer && <p className="m-0 text-muted wrap-anywhere">{answeredText(r, fmtDate)}</p>}
          </Panel.Section>
        )}
        <Panel.Section title="What was reported" headingLevel={2} page>
          <div className="request-said">
            {r.expired ? <EmptyState inline>What it said was deleted on {fmtDate(r.expired_on)}.{o.job ? " It's on the job." : ""}</EmptyState> : (
              <>
                <p className="request-words">{r.words || <span className="text-muted">No words with it.</span>}</p>
                <About request={r} workOrders={workOrders} />
                {r.clock_suspect && <p className="text-muted">The phone&apos;s clock was ahead when this arrived, so the time above may be wrong.</p>}
                {arrivingText(r) && <p className="text-muted">{arrivingText(r)}</p>}
                {r.location && (
                  <p className="text-muted">Sent from {r.location.lat}, {r.location.lon}{r.location.accuracy_m != null && ` (within ${Math.round(r.location.accuracy_m)} m)`}</p>
                )}
                <ReportMedia id={r.id} media={r.media} />
                {!goes && <p className="text-muted sm m-0">{retention(r)}</p>}
              </>
            )}
          </div>
        </Panel.Section>
        {r.on && !r.on.retired && can.decline && <OpenThere request={r} canLink={can.link && !viewOnly} busy={busy}
          onLink={(job) => {
            if (waits) { setPicked(job.id); setHow("link"); } // said first, in its dialog
            else act(() => linkRequest(r.id, job.id), (w) => `Request #${r.number} added to job #${w.number}.`);
          }} />}
      </Panel>
      <RequestAnswer how={how} request={r} job={picked} onClose={() => setHow(null)} onDone={answered} />
      {said && <Toast key={said.at} message={said.text} onClose={() => setSaid(null)}
                      action={said.job && workOrders ? { label: "Open the job", onSelect: () => navigate(workOrderPath(said.job.id)) } : null} />}
    </div>
  );
}

// How long its words and photos are kept: "Deletes in 12 days unless somebody takes it up", and that the job has them.
function retention(r) {
  const text = keepText(r, today());
  if (!text) return "";
  if (r.state === "new" && !r.keep) return `${text} unless somebody takes it up.`;
  return `${text}.${r.answer?.work_order && !r.keep ? " The words and photos are on the job, and stay there." : ""}`;
}

function About({ request: r, workOrders }) {
  // The asset first, then anything else a report from a phone named.
  const rest = r.about.filter((a) => a.id !== r.on?.id);
  if (!r.on && !rest.length) return <p className="text-muted">They didn&apos;t say which asset it&apos;s on.</p>;
  return (
    <p className="wrap-anywhere">
      {r.on && <>On {r.on.retired ? r.on.name : <Link to={subjectPath(r.on)}>{r.on.name}</Link>}{r.on.path && <span className="text-muted"> · {r.on.path}</span>}</>}
      {rest.map((a) => (
        <span key={a.id}>{r.on ? ", " : "About "}{a.kind !== "WorkOrder" ? a.name : workOrders
          ? <Link to={workOrderPath(a.id)}>{a.number != null ? `#${a.number} ` : ""}{a.name}</Link> : `${a.name} (work order)`}</span>
      ))}
      {r.about_missing > 0 && <span className="text-muted"> · {r.about_missing} more no longer in the workspace</span>}
    </p>
  );
}

// "Someone has already reported this": the open jobs on the same asset, each with a way to add this one to it.
function OpenThere({ request, canLink, onLink, busy }) {
  const workOrders = useWorkManagementOn();
  const [found, setFound] = useState(null);
  const on = request.on.id;
  useEffect(() => {
    let live = true;
    getAlreadyReported(on).then((d) => live && setFound(d)).catch(() => {}); // a help beside the request
    return () => { live = false; };
  }, [on, request]);
  const others = (found?.waiting || []).filter((w) => w.id !== request.id);
  if (!found || (!found.jobs.length && !others.length)) return null;
  return (
    <Panel.Section title={`Already open on ${others.some((w) => w.where === "around") ? "or around " : ""}${request.on.name}`} headingLevel={2} page>
      <ul className="maint-cards">
        {workOrders && found.jobs.map((j) => (
          <li key={j.id} className="my-work-row cluster flex-nowrap gap-3">
            <Link to={workOrderPath(j.id)} className="maint-card-row">
              <span className="maint-card-title">#{j.number} {j.title}</span>
              <span className="maint-card-meta text-muted sm">{[jobStep(j, fmtDate), !j.here && `on ${j.on.name}`].filter(Boolean).join(" · ")}</span>
            </Link>
            {canLink && <Button variant="secondary" size="sm" disabled={busy} onClick={() => onLink(j)} aria-label={`Add to job #${j.number}`}>Add to this job</Button>}
          </li>
        ))}
        {others.map((w) => (
          <li key={w.id}>
            <Link to={requestPath(w.id)} className="maint-card-row">
              <span className="maint-card-title">{w.title}</span>
              <span className="maint-card-meta text-muted sm">{waitingText(w, fmtDate)}, not answered yet either</span>
            </Link>
          </li>
        ))}
      </ul>
      {found.more_jobs > 0 && <p className="text-muted sm">{found.more_jobs} more open.</p>}
    </Panel.Section>
  );
}
