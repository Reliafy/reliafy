import { useCallback, useEffect, useState } from "react";
import { Link, useNavigate, useParams, useSearchParams } from "react-router-dom";
import LoadFailed from "../components/LoadFailed.jsx";
import {
  addPartUsed, addWorkCost, cancelWorkOrder, closeWorkOrder, getVisit, getWorkOrder, listMaintenanceLocations,
  listMaintenanceParts, logLabour, raiseFollowUp, removeWorkEntry,
  setWorkStatus, skipVisit, takeWorkOrder, updateWorkOrder,
} from "../api.js";
import PageHeader from "../components/ui/PageHeader.jsx";
import { DocumentsCard, Field, NotesCard, fmtDate } from "../components/MaintenanceParts.jsx";
import FormModal from "../components/ui/FormModal.jsx";
import MaintenancePhotos from "../components/MaintenancePhotos.jsx";
import ApprovalLine from "../components/approvals/ApprovalLine.jsx";
import VisitActions, { MoveVisitDialog, SkipFields } from "../components/VisitMoves.jsx";
import { newMove, skipBlocked, skipBody, skipMissing, stillDueText } from "../visitMoves.js";
import { workspaceToday } from "../workspaceDate.js";
import WorkOrderReadings from "../components/WorkOrderReadings.jsx";
import PlanChangeNotes from "../components/PlanChangeNotes.jsx";
import PackageLines from "../components/PackageLines.jsx";
import ChecklistLine from "../components/ChecklistLine.jsx";
import { StopsSection } from "../components/AssetStops.jsx";
import LabourFields from "../components/LabourFields.jsx";
import { AssignedTo, PeopleField, PriorityChip, PriorityField, usePeople } from "../components/PeopleParts.jsx";
import { JobNeeds, JobSafety } from "../components/JobNeeds.jsx";
import RelatedJobs, { CopyJob, LinkJob } from "../components/RelatedJobs.jsx";
import { OutOfDateSince, SayWhatFailed, WhatFailedChanges } from "../components/WhatFailed.jsx";
import { ASKED, nothingSaid, sayable } from "../whatFailed.js";
import { raisedFrom, startWarning, waitsText } from "../relatedJobs.js";
import { sheetPath } from "../jobSheet.js";
import { mergeValues, progressText, readingRows, readingsToSend } from "../workOrderReadings.js";
import { partChoices } from "../maintenanceSpares.js";
import { followUpText, itemAtText, subjectPath } from "../maintenanceSubjects.js";
import JobParts from "../components/JobParts.jsx";
import JobRestarts from "../components/JobRestarts.jsx";
import WorkDoneForm from "../components/WorkDoneForm.jsx";
import { KINDS, StockPicker, mostStock, partLabel } from "../components/WorkActions.jsx";
import CorrectClose from "../components/CorrectClose.jsx";
import JobHistory, { CloseCorrections } from "../components/JobRecord.jsx";
import { CERTIFICATE, LegalNote, LegalSaid } from "../components/LegalParts.jsx";
import { legalMarks } from "../legalWork.js";
import { endedText, followedText, notesOf } from "../jobRecord.js";
import "./Maintenance.css";
import { lengthMissing, tooLong } from "../maintenanceText.js";
import { PageTitle } from "../components/usePageTitle.js";
import { ORDERS_LABEL, ORDERS_PATH } from "../navigation.js";
import { cancelNote, isOpenOrder, orderLateText, workOrderPath } from "../maintenanceOrders.js";
import { reportedBy, requestPath } from "../maintenanceRequests.js";
import { groupToTakeFrom, labourToSend, peopleToSend, privateRatesText, samePeople } from "../maintenancePeople.js";
import { reportLink, rootCauseLabel } from "../failureReports.js";
import { DateInput } from "../components/ui/DateTimeInput.jsx";
import { Cluster } from "../components/ui/Layout.jsx";
import Loading from "../components/ui/Loading.jsx";
import Chip from "../components/ui/Chip.jsx";
import ChoiceChips from "../components/ui/ChoiceChips.jsx";
import { Select, TextInput } from "../components/ui/Controls.jsx";
import QuantityInput from "../components/ui/QuantityInput.jsx";
import { prefixCurrency, workspaceCurrency } from "../money.js";
import Panel from "../components/Panel.jsx";
import { formatDecimals } from "../format.js";
import Callout, { InlineError } from "../components/ui/Callout.jsx";
import EmptyState from "../components/ui/EmptyState.jsx";
import Button from "../components/ui/Button.jsx";
import { RowActions } from "../components/LibRows.jsx";
import { useConfirm } from "../components/ConfirmProvider.jsx";

import Card from "../components/ui/Card.jsx";
import { useViewOnly, ViewOnlyNote } from "../components/MaintenanceDoor.jsx";
const STATUS_LABELS = {
  open: "open", planned: "planned", in_progress: "in progress", waiting: "waiting", closed: "closed", cancelled: "cancelled",
};


// A work order: what it's for, and closing it with what was done. A
// replacement ends the fitted item's time here and starts the new one's. It's on a
// position, an item (wherever the item is now) or a location (a round).
export default function MaintenanceWorkOrder() {
  const viewOnly = useViewOnly();
  const { id } = useParams();
  const navigate = useNavigate();
  const confirm = useConfirm();
  const [wo, setWo] = useState(null);
  const [error, setError] = useState(null);
  const [modal, setModal] = useState(null);
  const [followed, setFollowed] = useState(""); // what else changed when its close was put right
  // What failed, asked of one of its actions: by a button here, or by the address (whatFailed.js sayFailedPath).
  const [params, setParams] = useSearchParams();
  const [failedOn, setFailedOn] = useState(undefined);
  const asking = viewOnly || !wo ? null : sayable(wo, failedOn === undefined ? params.get(ASKED) || undefined : failedOn);
  const asked = () => {
    setFailedOn(undefined);
    if (params.has(ASKED)) setParams((p) => { p.delete(ASKED); return p; }, { replace: true });
  };
  // The Readings and settings boxes: here, so closing sends what's filled in.
  const [values, setValues] = useState({});

  const refresh = useCallback(() => {
    getWorkOrder(id).then(setWo).catch((e) => setError(e.message));
  }, [id]);
  useEffect(() => refresh(), [refresh]);
  // Boxes for the work order as (re)loaded: a setting starts at its value, and a box being typed in keeps
  // what was typed (a functional update, so it can't race a keystroke after a Record or a checklist tick).
  useEffect(() => { if (wo) setValues((prev) => mergeValues(readingRows(wo), prev)); }, [wo]);

  const take = async () => {
    setError(null);
    try {
      setWo(await takeWorkOrder(id));
    } catch (e) { // somebody else may have just taken it: show who
      setError(e.message);
      refresh();
    }
  };

  // Starting one that waits for another says so first.
  const setStatus = async (status) => {
    const warning = status === "in_progress" ? startWarning(wo) : null;
    if (warning && !(await confirm(warning))) return;
    setWo(await setWorkStatus(wo.id, status));
  };

  if (error && !wo) return <div className="app"><LoadFailed header onRetry={() => { setError(null); refresh(); }} error={error} notFound="Work order not found." to={ORDERS_PATH} label="Back to Orders" /></div>;
  if (!wo) return <div className="app"><Loading card /></div>;
  const late = orderLateText(wo, workspaceToday()); // as Orders says it
  const legal = legalMarks(wo);

  return (
    <div className="app">
      <PageTitle name={wo && `#${wo.number} ${wo.title}`} />
      <PageHeader
        crumbs={[{ label: ORDERS_LABEL, to: ORDERS_PATH },
          ...(wo.subject ? [{ label: wo.subject.name, to: subjectPath(wo.subject) }] : [])]}
        title={`#${wo.number} ${wo.title}`}
        badges={wo.priority || late || legal.length ? (
          <>{wo.priority && <PriorityChip priority={wo.priority} />}{late && <Chip tone="danger">{late}</Chip>}
            {legal.map((m) => <Chip key={m.label} tone={m.tone}>{m.label}</Chip>)}</>
        ) : null}
        meta={[wo.type, STATUS_LABELS[wo.status] || wo.status, `opened ${fmtDate(wo.opened)}`, wo.due && `due ${fmtDate(wo.due)}`,
          endedText(wo), wo.trade && `trade: ${wo.trade}`,
          wo.external_id && `${wo.external_id} in the other system`,
          wo.location && `at ${wo.location.display}`].filter(Boolean).join(" · ")}
        id={wo.id}
        menu={(
          <>
            {isOpenOrder(wo) && !viewOnly && <button className="ovm-item" onClick={() => setModal("edit")}>Edit work order…</button>}
            <button className="ovm-item" onClick={() => navigate(sheetPath(wo.id))}>Print…</button>
            {!viewOnly && <button className="ovm-item" onClick={() => setModal("copy")}>Copy…</button>}
            {!viewOnly && <button className="ovm-item" onClick={() => setModal("link")}>Link another job…</button>}
            {wo.status === "closed" && !viewOnly && <button className="ovm-item" onClick={() => setModal("correct")}>Correct this close…</button>}
            {isOpenOrder(wo) && !viewOnly && (
              <>
                <div className="row-menu-sep" role="separator" />
                <button className="ovm-item danger" onClick={() => setModal("cancel")}>Cancel work order…</button>
              </>
            )}
          </>
        )}
      />
      <ViewOnlyNote />
      {error && <Callout tone="danger">{error}</Callout>}
      {followed && <Callout tone="info">{followed}</Callout>}
      <ApprovalLine about={wo.id} at={wo} />
      {/* The record as one Panel at page width: its parts as Panel sections (Panel.jsx). */}
      <Panel mode="inline" bare className="maint-record" ariaLabel={`Work order ${wo.number}`}>
      {modal === "edit" && <EditWorkOrder wo={wo} onClose={() => setModal(null)} onDone={(d) => { setWo(d); setModal(null); }} onMoved={refresh} />}
      {modal === "cancel" && <CancelWorkOrder wo={wo} onClose={() => setModal(null)} onDone={(d) => { setWo(d); setModal(null); }} />}
      {modal === "correct" && (
        <CorrectClose wo={wo} onClose={() => setModal(null)}
                      onDone={(d) => { setWo(d); setFollowed(followedText(d.corrected || d.reopened)); setModal(null); }} />
      )}
      {modal === "copy" && <CopyJob wo={wo} onClose={() => setModal(null)} onDone={(made) => { setModal(null); navigate(workOrderPath(made.id)); }} />}
      {modal === "link" && <LinkJob wo={wo} onClose={() => setModal(null)} onDone={(d) => { setModal(null); if (d) setWo(d); else refresh(); }} />}
      {asking && <SayWhatFailed key={asking.action_id || "job"} wo={wo} about={asking} onClose={asked} onDone={(d) => { setWo(d); asked(); }} />}
      {wo.status === "closed" && <FollowUps wo={wo} onChanged={setWo} canRaise={!viewOnly} />}
      {/* First: what must be in place before the work starts. */}
      <JobSafety wo={wo} />
      {wo.subject?.kind === "item" && (
        <p className="text-muted">On the item <Link to={subjectPath(wo.subject)}>{wo.subject.name}</Link>, which goes with it:
          {" "}{itemAtText(wo.item_at) || "not fitted or placed anywhere"}.</p>
      )}
      {wo.subject?.kind === "location" && (
        <p className="text-muted">For the place <Link to={subjectPath(wo.subject)}>{wo.subject.name}</Link>: a round or area
          inspection. A replacement is recorded on a position's own work order.</p>
      )}
      <PlanChangeNotes wo={wo} />
      {wo.status !== "closed" && <CloseCorrections wo={wo} />}
      {isOpenOrder(wo) && <LegalNote wo={wo} />}
      <LegalSaid wo={wo} viewOnly={!!viewOnly} onChanged={setWo} />
      {wo.task && <p className="text-muted">From the task “{wo.task.name}”.</p>}
      {raisedFrom(wo) && (
        <p className="text-muted">Raised from <Link to={workOrderPath(wo.raised_from.id)}>#{wo.raised_from.number} {wo.raised_from.title}</Link>,
          for what was found there.</p>
      )}
      {(wo.requests || []).map((q) => (
        <p key={q.id} className="text-muted">{reportedBy(q, fmtDate)}: <Link to={requestPath(q.id)}>request #{q.number}</Link>.</p>
      ))}
      {(wo.failure_reports || []).map((r) => (
        <p key={`${r.id}-${r.action.id}`} className="text-muted">
          Corrective action on <Link to={reportLink(r)}>{r.label}</Link> {r.title ? `(${r.title})` : ""}: {r.action.what}
        </p>
      ))}
      {wo.warranty && (
        <Callout tone="info" role={null}>
          <p className="m-0"><strong>Under warranty.</strong>{" "}
            {wo.warranty.item && <Link to={`/asset-register/items/${wo.warranty.item.id}`}>{wo.warranty.item.name}</Link>}
            {" "}was in warranty when this was raised (until {fmtDate(wo.warranty.ends_on)}). Check the warranty before paying for the work.</p>
          {wo.warranty.coverage && <p className="m-0">Covers: {wo.warranty.coverage}</p>}
          {wo.warranty.terms && <p className="m-0" style={{ whiteSpace: "pre-wrap" }}>{wo.warranty.terms}</p>}
        </Callout>
      )}
      {isOpenOrder(wo) && (
        <Panel.Section label="Status">
          <div className="maint-row mt-0">
            <label className="maint-row mt-0 gap-1-5">Status
              <Select value={wo.status} disabled={!!viewOnly} onChange={(e) => setStatus(e.target.value)}>
                <option value="open">Open</option><option value="planned">Planned</option>
                <option value="in_progress">In progress</option><option value="waiting">Waiting (parts or access)</option>
              </Select>
            </label>
            <span className="text-muted"><AssignedTo people={wo.people} />
              {wo.planned_for ? ` · planned for ${fmtDate(wo.planned_for)}` : ""}
              {waitsText(wo) ? ` · ${waitsText(wo).toLowerCase()}` : ""}</span>
            {!viewOnly && groupToTakeFrom(wo) && <Button variant="secondary" size="sm" onClick={take}>Take it</Button>}
            <Button disabled={!!viewOnly} variant="link" size="sm" className="quiet" onClick={() => setModal("edit")}>Change</Button>
          </div>
        </Panel.Section>
      )}
      <VisitActions targetId={wo.id} stamp={`${wo.status}:${wo.due}`} title="When it's due" onChanged={refresh} />
      {wo.package ? <PackageLines wo={wo} onChanged={setWo} /> : (wo.instructions || wo.checklist.length > 0) && (
        <Panel.Section title="Instructions" headingLevel={2} page>
          {wo.instructions && <p style={{ whiteSpace: "pre-wrap" }}>{wo.instructions}</p>}
          {wo.checklist.map((c, i) => (
            <ChecklistLine key={i} wo={wo} index={i} open={!viewOnly && isOpenOrder(wo)} onChanged={setWo}
                      label={<>
                        <span style={c.done ? { textDecoration: "line-through", color: "var(--text-secondary)" } : null}>
                          {c.position_id ? <Link to={`/asset-register/positions/${c.position_id}`}>{c.text}</Link> : c.text}</span>
                        {c.task_id && !c.step && progressText(wo.readings_by_task?.[c.task_id]) && (
                          <> <span className="text-muted maint-line-readings">{progressText(wo.readings_by_task[c.task_id])}</span></>
                        )}
                      </>} />
          ))}
        </Panel.Section>
      )}
      <JobNeeds wo={wo} />
      <JobParts wo={wo} />
      <RelatedJobs wo={wo} editable={!viewOnly} onChanged={setWo} />
      <NotesCard notes={wo.notes} lines={notesOf(wo)} history={wo.note_history} canAppend={!viewOnly}
                 onAppend={async (text) => setWo(await updateWorkOrder(wo.id, { append_note: text }))} />
      <CostsCard wo={wo} onChanged={setWo} />

      <MaintenancePhotos title="Photos (before, after, damage)" targetId={wo.id} targetKind="WorkOrder" targetName={wo.subject?.name || wo.position?.name}
                         photos={wo.photos || []} onChanged={refresh}
                         related={[wo.subject, wo.position && { ...wo.position, kind: "Position" },
                           wo.location && { ...wo.location, kind: "Location" }]} />
      <DocumentsCard title="Documents (certificates, reports)" documents={wo.documents || []} target={{ target_id: wo.id }} onChanged={refresh}
                     kind={legal.length ? "certificate" : "other"} example={CERTIFICATE}
                     empty="No documents. Add the certificate, report or invoice for this job: a PDF, or a link to one." />

      {wo.status !== "cancelled" && <WorkOrderReadings wo={wo} values={values} setValues={setValues} onRecorded={setWo} />}
      {wo.status !== "cancelled" && (
        <StopsSection of={{ work_order_id: wo.id }} stops={wo.stops} starts={wo.stop_starts} editable={!viewOnly} onChanged={refresh} />
      )}

      {wo.status === "cancelled" ? (
        <Panel.Section label="Cancelled"><p>Cancelled {fmtDate(wo.closed)}{wo.closed_by_name ? ` by ${wo.closed_by_name}` : ""}{wo.cancel_reason ? `: ${wo.cancel_reason}` : ""}.</p></Panel.Section>
      ) : wo.status === "closed" ? (
        <Panel.Section title="What was done" headingLevel={2} page>
          <CloseCorrections wo={wo} />
          {wo.actions.length === 0 ? <EmptyState inline>{wo.lines?.length ? "Nothing recorded besides its lines." : "Closed with no actions recorded."}</EmptyState> : (
            <ul className="maint-list">
              {wo.actions.map((a) => (
                <li key={a.id}>
                  <strong>{KINDS.find((k) => k.id === a.kind)?.label || a.kind}</strong>
                  {a.position && <span> · on <Link to={`/asset-register/positions/${a.position.id}`}>{a.position.name}</Link></span>}
                  {a.finding && <span> · finding: {a.finding.replace("_", " ")}</span>}
                  {a.failure_mode && <span> · failure mode: {a.failure_mode.text}</span>}
                  {a.cause && <span> · cause: {rootCauseLabel(a.cause).toLowerCase()}</span>}
                  {a.removed && <span> · out: {a.removed.name}{a.removed.serial ? ` (${a.removed.serial})` : ""}</span>}
                  {a.fitted && <span> · in: {a.fitted.name}{a.fitted.serial ? ` (${a.fitted.serial})` : ""}</span>}
                  {!viewOnly && sayable(wo, a.id) && (
                    <> <Button variant="link" size="sm" className="quiet" onClick={() => setFailedOn(a.id)}
                               aria-label={a.failure_mode ? `Change what failed: ${a.failure_mode.text}` : undefined}>
                      {a.failure_mode ? "Change" : "Say what failed"}</Button></>
                  )}
                  {a.notes && <div className="text-muted">{a.notes}</div>}
                  <WhatFailedChanges wo={wo} actionId={a.id} />
                </li>
              ))}
            </ul>
          )}
          {nothingSaid(wo) && <div><Button variant="secondary" size="sm" disabled={!!viewOnly} onClick={() => setFailedOn(null)}>Say what failed</Button></div>}
          <OutOfDateSince wo={wo} />
          {wo.close_notes && <p className="maint-notes">{wo.close_notes}</p>}
          <JobRestarts wo={wo} />
        </Panel.Section>
      ) : !viewOnly && (
        <WorkDoneForm wo={wo} onDone={setWo} readings={readingsToSend(readingRows(wo), values)}
                      onFile={refresh} onSubmit={(payload) => closeWorkOrder(wo.id, payload)} />
      )}
      <JobHistory wo={wo} />
      </Panel>
    </div>
  );
}

// What was found failed, degraded or wrong and not fixed on this order: the corrective work order
// to raise next, one click, where it was found, or the one already raised.
function FollowUps({ wo, onChanged, canRaise }) {
  const navigate = useNavigate();
  const [busy, setBusy] = useState(null);
  const [failed, setFailed] = useState(null);
  const [said, setSaid] = useState(null); // someone else had raised it: the server's words
  const found = wo.follow_ups || [];
  if (!found.length) return null;
  const raise = async (f) => {
    setBusy(f.key);
    setFailed(null);
    setSaid(null);
    try {
      const job = await raiseFollowUp(wo.id, f.key);
      // One finding: on to its new work order. Several (a visit's lines): stay, so the rest can be raised too.
      if (found.length === 1 && !job.already_raised) return navigate(workOrderPath(job.id));
      setSaid(job.message || null);
      onChanged(await getWorkOrder(wo.id));
    } catch (e) {
      setFailed(e.message);
    }
    setBusy(null);
    return undefined;
  };
  // At the top of the closed job: it's what to do next.
  return (
    <Callout tone={found.every((f) => f.work_order) ? "info" : "warning"} role={null} aria-label="Follow-up work" className="mt-4">
      {found.map((f) => (
        <div key={f.key} className="maint-row mt-0">
          <span className="wrap-anywhere">{followUpText(f)}</span>
          {f.work_order ? (
            <span role="status">Raised: <Link to={workOrderPath(f.work_order.id)}>#{f.work_order.number}</Link></span>
          ) : (
            <Button variant={found.length === 1 ? "primary" : "secondary"} size="sm" disabled={busy != null || !canRaise} onClick={() => raise(f)}>
              {busy === f.key ? "Raising…" : "Raise a corrective work order"}
            </Button>
          )}
        </div>
      ))}
      {said && <p className="m-0" role="status">{said}</p>}
      {failed && <InlineError>{failed}</InlineError>}
    </Callout>
  );
}


// Cancel a work order (its reason optional): the work order page's ⋯ and an order row's ⋯ on Orders. Cancelling
// a planned visit's job doesn't settle the visit, so the form asks what becomes of it: still due (a new job is
// raised), or skipped, with why.
export function CancelWorkOrder({ wo, onClose, onDone }) {
  const [f, setF] = useState(newMove);
  const [how, setHow] = useState("due"); // "due" | "skip"
  const [read, setRead] = useState({ visit: null, error: null });
  useEffect(() => {
    if (wo.is_visit) getVisit(wo.id).then((visit) => setRead({ visit, error: null }), (error) => setRead({ visit: null, error }));
  }, [wo.id, wo.is_visit]);
  const v = read.visit;
  const reading = wo.is_visit && !v && !read.error;
  const asks = v?.can && !skipBlocked(v);
  const skipping = asks && how === "skip";
  const missing = skipping ? skipMissing(v, f) : null;
  return (
    <FormModal title={`Cancel #${wo.number}`} submitLabel={skipping ? "Cancel and skip" : "Cancel work order"} cancelLabel="Keep it" onClose={onClose}
               canSubmit={!reading && !missing} missing={missing}
               onSubmit={async () => {
                 if (!skipping) return onDone(await cancelWorkOrder(wo.id, f.reason));
                 await skipVisit(v.id, skipBody(v, f));
                 return onDone(await getWorkOrder(wo.id));
               }}>
      <p>For work that won't be done (a duplicate, raised by mistake). Work that was done is closed instead.
        The notes stay as they are.</p>
      {cancelNote(wo) && <Callout tone="warning" role={null}>{cancelNote(wo)}</Callout>}
      {reading && <Loading shape="fields" rows={1} />}
      {asks && (
        <Field label="The visit">
          <ChoiceChips label="The visit" value={how} onChange={setHow}
                       options={[{ value: "due", label: "Keep it due" }, { value: "skip", label: "Skip this visit" }]} />
        </Field>
      )}
      {skipping ? <SkipFields visit={v} form={f} onChange={setF} /> : (
        <>
          {wo.is_visit && !reading && (!v || v.can) && <p className="m-0" role="status">{stillDueText(v, workspaceToday())}</p>}
          <Field label="Why" optional><TextInput value={f.reason} placeholder="e.g. duplicate of #12" onChange={(e) => setF({ ...f, reason: e.target.value })} /></Field>
        </>
      )}
    </FormModal>
  );
}

// Edit a work order still to be done: from the same two menus. A planned visit's date goes later only by being
// deferred (which keeps the original date and why), so it's shown with Defer… beside it; other work's is a plain
// date. onMoved: it was deferred from here, so read the page again while the form stays open.
export function EditWorkOrder({ wo, onClose, onDone, onMoved = null }) {
  const [title, setTitle] = useState(wo.title);
  const [due, setDue] = useState(wo.due || "");
  const team = usePeople();
  const [people, setPeople] = useState(wo.people || []);
  const [priority, setPriority] = useState(wo.priority || "");
  const [planned, setPlanned] = useState(wo.planned_for || "");
  const [trade, setTrade] = useState(wo.trade || "");
  const [deferring, setDeferring] = useState(false);
  const [said, setSaid] = useState("");
  const visit = wo.is_visit;
  return (
    <>
    <FormModal title="Edit work order" submitLabel="Save" canSubmit={!!title.trim() && !tooLong(title)}
               missing={title.trim() ? lengthMissing(title, "the title") : "Give the work order a title to save it."} onClose={onClose}
               onSubmit={async () => onDone(await updateWorkOrder(wo.id, {
                 title, planned_for: planned, trade, ...(visit ? {} : { due }),
                 ...(samePeople(people, wo.people) ? {} : { people: peopleToSend(people) }),
                 ...(priority === (wo.priority || "") ? {} : { priority }),
               }))}>
      <Field label="Title" text={title} hint="put the detail in the notes"><TextInput value={title} onChange={(e) => setTitle(e.target.value)} /></Field>
      <Field label="Who may do it: trade, licence or competency"><TextInput value={trade} placeholder="e.g. Licensed electrician"
             onChange={(e) => setTrade(e.target.value)} /></Field>
      <PeopleField value={people} onChange={setPeople} team={team} />
      <PriorityField value={priority} onChange={setPriority} />
      <Field label="Planned for"><DateInput value={planned} onChange={(e) => setPlanned(e.target.value)} /></Field>
      {visit ? (
        <Field label="Due" as="fieldset" help="A planned visit: deferring it keeps its original date and why it moved.">
          <Cluster>
            <span role="status">{said || fmtDate(due)}</span>
            <Button variant="secondary" size="sm" onClick={() => setDeferring(true)}>Defer…</Button>
          </Cluster>
        </Field>
      ) : <Field label="Due"><DateInput value={due} onChange={(e) => setDue(e.target.value)} /></Field>}
    </FormModal>
    {/* Beside the form, not inside it: what's sent there isn't the form's. */}
    {deferring && (
      <MoveVisitDialog targetId={wo.id} name={`#${wo.number} ${wo.title}`} what="defer" onClose={() => setDeferring(false)}
                       onDone={(text, after) => { setDeferring(false); setDue(after.due); setSaid(`${fmtDate(after.due)}, deferred`); onMoved?.(); }} />
    )}
    </>
  );
}




function money(v) {
  return prefixCurrency(formatDecimals(v || 0, { min: 2, max: 2 }));
}

// Labour, parts and other costs, with totals. Entries can be added after closing. A cancelled work
// order takes no more, but a line on it can come off (its parts go back to their store).
function CostsCard({ wo, onChanged }) {
  const viewOnly = useViewOnly();
  const { members } = usePeople();
  const [form, setForm] = useState(null); // "labour" | "part" | "cost"
  const [f, setF] = useState({});
  const [error, setError] = useState(null);
  const [catalogue, setCatalogue] = useState(null);
  const [places, setPlaces] = useState([]);
  const openPart = () => {
    setForm("part"); setF({ quantity: 1 });
    if (catalogue === null) {
      listMaintenanceParts().then((d) => setCatalogue(d.parts)).catch(() => setCatalogue([]));
      listMaintenanceLocations().then((d) => setPlaces(d.locations)).catch(() => {});
    }
  };
  const set = (k) => (e) => setF({ ...f, [k]: e.target.value });
  const choices = partChoices(wo.suggested_parts || [], catalogue || []);
  const chosen = [...choices.listed, ...choices.others].find((x) => x.id === f.part_id);
  const pick = (e) => {
    const pt = [...choices.listed, ...choices.others].find((x) => x.id === e.target.value);
    setF({ ...f, part_id: e.target.value, quantity: pt?.quantity || f.quantity || 1, from: pt ? mostStock(pt) : "" });
  };
  const submit = async () => {
    setError(null);
    try {
      if (form === "labour") onChanged(await logLabour(wo.id, labourToSend(f, members)));
      if (form === "part") onChanged(await addPartUsed(wo.id, {
        part: f.part_id ? null : f.part, part_id: f.part_id || null, from_location_id: f.part_id && f.from ? f.from : null,
        quantity: Number(f.quantity || 1), unit_cost: f.unit_cost ? Number(f.unit_cost) : null,
      }));
      if (form === "cost") onChanged(await addWorkCost(wo.id, { description: f.description, amount: Number(f.amount) }));
      setForm(null); setF({});
    } catch (e) { setError(e.message); }
  };
  const confirm = useConfirm();
  const remove = async (r) => {
    if (!(await confirm({
      title: "Remove this line?", confirmLabel: "Remove line",
      body: [`“${r.what}”${r.hidden ? "" : ` (${money(r.cost)})`} comes off this work order's costs.`, r.stock?.text].filter(Boolean).join(" "),
    }))) return;
    setError(null);
    try {
      onChanged(await removeWorkEntry(r.id));
    } catch (e) { setError(e.message); }
  };
  const t = wo.totals;
  const rows = [
    ...wo.labour.map((e) => ({ id: e.id, what: `Labour${e.who ? `: ${e.who}` : ""}`, detail: `${e.hours} h${e.rate ? ` at ${money(e.rate)}` : ""}`,
      cost: (e.rate || 0) * e.hours, hidden: !!e.rate_private && e.rate == null })),
    ...wo.parts.map((e) => ({ id: e.id, what: e.part, detail: `${e.quantity}${e.unit_cost ? ` at ${money(e.unit_cost)}` : ""}`, cost: (e.unit_cost || 0) * e.quantity, stock: e.stock })),
    ...wo.other_costs.map((e) => ({ id: e.id, what: e.description, detail: "", cost: e.amount })),
  ];
  const cancelled = wo.status === "cancelled";
  if (cancelled && !rows.length) return null;
  return (
    <Panel.Section title="Labour, parts and costs" headingLevel={2} page aside={cancelled ? null : <><div className="maint-row mt-0">
          <button disabled={!!viewOnly} className="secondary" onClick={() => { setForm("labour"); setF({}); }}>Log labour</button>
          <button disabled={!!viewOnly} className="secondary" onClick={openPart}>Part used</button>
          <button disabled={!!viewOnly} className="secondary" onClick={() => { setForm("cost"); setF({}); }}>Other cost</button>
        </div></>}>
      {error && <Callout tone="danger">{error}</Callout>}
      {form && (
        <Card size="inner" pad="sm" className="maint-action">
          <div className="rcm-form">
            {form === "labour" && <LabourFields value={f} onChange={setF} members={members} />}
            {form === "part" && <>
              {(choices.listed.length > 0 || choices.others.length > 0) && (
                <Field label="From the catalogue" optional>
                  <Select value={f.part_id || ""} onChange={pick}>
                    <option value="">No: type it below</option>
                    {choices.listed.length > 0 && (
                      <optgroup label="This position's parts">
                        {choices.listed.map((pt) => <option key={pt.id} value={pt.id}>{partLabel(pt)}</option>)}
                      </optgroup>
                    )}
                    {choices.others.length > 0 && (
                      <optgroup label={choices.listed.length > 0 ? "The rest of the catalogue" : "The catalogue"}>
                        {choices.others.map((pt) => <option key={pt.id} value={pt.id}>{pt.part_number}: {pt.name} ({pt.on_hand} on hand)</option>)}
                      </optgroup>
                    )}
                  </Select>
                </Field>
              )}
              {f.part_id ? (
                <Field label="Take it from stock at" optional>
                  <StockPicker part={chosen} places={places} value={f.from || ""} onChange={(from) => setF({ ...f, from })} />
                </Field>
              ) : (
                <Field label="Part"><TextInput autoFocus value={f.part || ""} placeholder="e.g. 6203 bearing" onChange={set("part")} /></Field>
              )}
              <Field label="Quantity"><TextInput type="number" inputMode="decimal" min="0" step="any" value={f.quantity || ""} onChange={set("quantity")} /></Field>
              <Field label="Cost each" optional><QuantityInput label="Cost each" min="0" value={f.unit_cost || ""} suffix={workspaceCurrency()} chars={8} onChange={(v) => setF({ ...f, unit_cost: v })} /></Field>
            </>}
            {form === "cost" && <>
              <Field label="What for"><TextInput autoFocus value={f.description || ""} placeholder="e.g. Plumber call-out" onChange={set("description")} /></Field>
              <Field label="Amount"><QuantityInput label="Amount" min="0" value={f.amount || ""} suffix={workspaceCurrency()} chars={8} onChange={(v) => setF({ ...f, amount: v })} /></Field>
            </>}
          </div>
          <div className="maint-row">
            <button onClick={submit}>Add</button>
            <button className="secondary" onClick={() => setForm(null)}>Cancel</button>
          </div>
        </Card>
      )}
      {rows.length === 0 ? <EmptyState inline>Nothing recorded yet.</EmptyState> : (
        <table className="table">
          <thead><tr><th>What</th><th>Detail</th><th>Cost</th><th><span className="sr-only">Actions</span></th></tr></thead>
          <tbody>
            {rows.map((r) => (
              <tr key={r.id}><td>{r.what}</td><td className="text-muted sm">{r.detail}</td><td>{r.hidden ? "Private" : money(r.cost)}</td>
                <RowActions name={r.what} deleteLabel="Remove…" onDelete={viewOnly ? null : () => remove(r)} /></tr>
            ))}
            <tr><td><strong>Total</strong></td><td className="text-muted sm">{t.hours} h</td><td><strong>{money(t.total)}</strong></td><td /></tr>
          </tbody>
        </table>
      )}
      {t.private_rates > 0 && <p className="text-muted sm">{privateRatesText(t.private_rates)}</p>}
    </Panel.Section>
  );
}
