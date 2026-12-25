import { useCallback, useEffect, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { approvals, editPlanDraft, getPlanDraft, issuePlanDraft, previewPlanDraft, withdrawPlanDraft } from "../api.js";
import { useWorkManagementOn } from "../ConfigProvider.jsx";
import { useConfirm } from "../components/ConfirmProvider.jsx";
import { usePageGuide } from "../components/HelpButton.jsx";
import LoadFailed from "../components/LoadFailed.jsx";
import { RowActions } from "../components/LibRows.jsx";
import { ViewOnlyNote } from "../components/MaintenanceDoor.jsx";
import { Field, fmtDate } from "../components/MaintenanceParts.jsx";
import Panel from "../components/Panel.jsx";
import { DraftForm } from "../components/PlanForms.jsx";
import Button from "../components/ui/Button.jsx";
import Callout from "../components/ui/Callout.jsx";
import Chip from "../components/ui/Chip.jsx";
import { TextArea } from "../components/ui/Controls.jsx";
import EmptyState from "../components/ui/EmptyState.jsx";
import FormModal from "../components/ui/FormModal.jsx";
import Loading from "../components/ui/Loading.jsx";
import PageHeader from "../components/ui/PageHeader.jsx";
import ScrollCue from "../components/ui/ScrollCue.jsx";
import SegmentedControl from "../components/ui/SegmentedControl.jsx";
import Toast from "../components/ui/Toast.jsx";
import { PageTitle } from "../components/usePageTitle.js";
import {
  JOB_CHOICES, PACKAGE_STATES, PLANS_PATH, beforeAfterRows, changeWords, changedYearRows, conflictRows, draftMeta, draftStatus, jobLines, planPath, plural,
} from "../maintenancePlans.js";
import { approvalPath, requestLine } from "../approvals.js";
import { workOrderPath } from "../maintenanceOrders.js";
import { PLANS_LABEL } from "../navigation.js";
import "./Maintenance.css";
import "./MaintenancePlans.css";

// Maintenance › Plans › a draft: the changes in it, what issuing it does to the next 12 months and to the
// work orders already raised (each updated or left, as its author says), and what somebody else has
// changed meanwhile. All of it comes from the server running the changes on a copy, so what's shown is
// what issuing writes. Issuing writes every change, or none.
export default function MaintenancePlanDraft() {
  const { id } = useParams();
  const navigate = useNavigate();
  const confirm = useConfirm();
  const workOrders = useWorkManagementOn();
  usePageGuide("maintenance-plans");
  const [draft, setDraft] = useState(null);
  const [preview, setPreview] = useState(null);
  const [error, setError] = useState(null);
  const [unseen, setUnseen] = useState(null); // why the preview couldn't be worked out
  const [busy, setBusy] = useState(false);
  const [modal, setModal] = useState(null); // "edit" | "issue" | "withdraw"
  const [said, setSaid] = useState(null);

  // The draft, then (while it can still change) what it would do. take: the plan as it is now becomes
  // its starting point.
  const load = useCallback(async (take = false) => {
    setBusy(true);
    try {
      const d = await getPlanDraft(id);
      setDraft(d);
      setError(null);
      if (["open", "sent"].includes(d.status) && d.count) {
        setPreview(await previewPlanDraft(id, take).catch((e) => { setUnseen(e.message); return null; }));
      } else setPreview(null);
      if (take) setDraft(await getPlanDraft(id));
    } catch (e) {
      setError(e.message);
    } finally {
      setBusy(false);
    }
  }, [id]);
  useEffect(() => { setDraft(null); setPreview(null); setUnseen(null); load(); }, [load]);

  if (error && !draft) return <div className="app"><LoadFailed header onRetry={() => load()} error={error} notFound="Draft not found." to={PLANS_PATH} label="Back to Plans" /></div>;
  if (!draft) return <div className="app"><Loading card /></div>;

  const open = draft.status === "open" && draft.can_edit;
  // Approved, and somebody changed the same things first: its author can take those in and make it.
  const waitsForUs = draft.status === "sent" && draft.can_edit && draft.approval?.status === "approved";
  const status = draftStatus(draft);
  const conflicts = draft.conflicts || [];
  const say = (text, tone = null) => setSaid({ text, tone, at: Date.now() });
  // The plan the draft's changes are for: its record's, else the first asset or place it touches.
  const home = draft.plan?.id || preview?.context?.position_ids?.[0] || preview?.context?.location_ids?.[0] || null;
  const drop = async (index) => {
    try {
      await editPlanDraft(draft.id, { changes: draft.changes.filter((_, i) => i !== index) });
      say("Taken out of the draft.");
      await load();
    } catch (e) {
      say(e.message, "danger");
    }
  };
  const choose = async (job, choice) => {
    setPreview((p) => ({ ...p, jobs: p.jobs.map((j) => (j.id === job.id ? { ...j, choice } : j)) }));
    try {
      await editPlanDraft(draft.id, { jobs: { [job.id]: choice } });
    } catch (e) {
      say(e.message, "danger");
      await load();
    }
  };
  const withdraw = async () => {
    const ok = await confirm({
      title: `Withdraw draft ${draft.number}?`, body: "It's kept, with its changes, but can't be issued any more. The plan stays as it is.", danger: true,
      confirmLabel: "Withdraw the draft", pendingLabel: "Withdrawing…", failedWhat: "withdraw it", run: () => withdrawPlanDraft(draft.id).then(() => true),
    });
    if (ok) { say("Withdrawn."); load(); }
  };
  // Why it can't be issued yet, in words; null when it can.
  const why = !draft.count ? "Nothing in it yet" : conflicts.length ? "Preview it again first"
    : preview && !preview.ok ? "A change can't be made" : !preview ? "No preview yet" : null;

  return (
    <div className="app">
      <PageTitle name={draft.title} />
      <PageHeader
        crumbs={[{ label: PLANS_LABEL, to: PLANS_PATH }, draft.plan && { label: draft.plan.name, to: planPath(draft.plan.id) }].filter(Boolean)}
        title={draft.title} badges={<Chip tone={status.tone}>{status.text}</Chip>} meta={draftMeta(draft)} id={draft.id}
        actions={open && home && <button className="secondary" onClick={() => navigate(planPath(home, draft.id))}>Add changes</button>}
        primary={draft.status === "open" ? <Button disabled={!open || !!why || busy} reason={open && !busy ? why : null} onClick={() => setModal("issue")}>Issue…</Button> : null}
        menu={open ? (
          <>
            <button className="ovm-item" onClick={() => setModal("edit")}>Edit title and reason…</button>
            <button className="ovm-item danger" onClick={withdraw}>Withdraw…</button>
          </>
        ) : null}
      />
      <ViewOnlyNote />
      <div className="mt-4">
        {draft.reason && <p className="mt-3">{draft.reason}</p>}
        <Approval draft={draft} busy={busy} blocked={conflicts.length > 0 || preview?.ok === false} onMade={() => { say("Made."); load(); }} />
        {draft.status === "issued" && <Issued draft={draft} />}
        {open && preview?.needs_approval && <Callout tone="info" className="mb-4">Issuing it needs approval: {preview.needs_approval.who}.</Callout>}
        {conflicts.length > 0 && <Conflicts rows={conflictRows(preview?.conflicts?.length ? preview.conflicts : conflicts)} canTake={open || waitsForUs} busy={busy} onTake={() => load(true)} />}
        {preview?.failed && (
          <Callout tone="danger" title="A change can't be made any more" className="mb-4">
            <p className="m-0">{preview.failed.error} Take it out of the draft, or change the plan so it can be made.</p>
          </Callout>
        )}
        {unseen && !preview && draft.count > 0 && <LoadFailed className="mb-4" what="Couldn't work out what it does." error={unseen} onRetry={() => { setUnseen(null); load(); }} />}

        <div className="stack gap-4">
          <Changes draft={draft} preview={preview} canEdit={open} home={home} onDrop={drop} />
          {busy && !preview && draft.count > 0 && ["open", "sent"].includes(draft.status) && <Loading label="Working out the next 12 months…" />}
          {preview?.year && <Year year={preview.year} workOrders={workOrders} />}
          {preview?.year_note && <Callout tone="info">The next 12 months aren&apos;t compared here. {preview.year_note}</Callout>}
          {workOrders && preview?.jobs?.length > 0 && <Jobs jobs={preview.jobs} canChoose={open} onChoose={choose} />}
          <History rows={draft.history || []} />
        </div>
      </div>

      {modal === "edit" && <DraftForm draft={draft} onClose={() => setModal(null)} onDone={() => { setModal(null); say("Saved."); load(); }} />}
      {modal === "issue" && <IssueForm draft={draft} jobs={workOrders ? preview?.jobs || [] : []} onClose={() => { setModal(null); load(); }}
                                       onDone={() => { setModal(null); say("Issued."); load(); }} />}
      {said && <Toast key={said.at} message={said.text} tone={said.tone} onClose={() => setSaid(null)} />}
    </div>
  );
}

// Where its approval stands: waiting, sent back (or closed by itself, as one of its changes was settled another way), or
// given and still to be made.
function Approval({ draft, busy, blocked, onMade }) {
  const [making, setMaking] = useState(false);
  const [error, setError] = useState(null);
  const r = draft.approval;
  if (!r) return draft.status === "sent" ? <Callout tone="info" className="mb-4">Sent for approval{draft.sent_on ? ` on ${fmtDate(draft.sent_on)}` : ""}. It can&apos;t be changed meanwhile.</Callout> : null;
  const line = <Link className="link" to={approvalPath(r.id)}>{requestLine(r)}</Link>;
  if (draft.status === "sent" && r.status === "approved") {
    const make = async () => {
      setMaking(true);
      setError(null);
      try {
        const now = await approvals.retry(r.id);
        if (now.done) onMade(); else setError(now.why_not_done);
      } catch (e) {
        setError(e.message);
      } finally {
        setMaking(false);
      }
    };
    return (
      <Callout tone="warning" role={null} title="Approved, but not made yet" className="mb-4"
               actions={draft.can_edit && <Button variant="secondary" size="sm" disabled={blocked || busy || making} onClick={make}
                                                  reason={blocked ? "Preview it again first" : null}>{making ? "Making it…" : "Make it now"}</Button>}>
        <p className="m-0">{error || r.why_not_done}</p>
        <p className="m-0">Changing it here means sending it for approval again.</p>
        <p className="m-0"><Link className="link" to={approvalPath(r.id)}>See who approved it</Link></p>
      </Callout>
    );
  }
  if (draft.status === "sent") return <Callout tone="info" className="mb-4">{line}. It can&apos;t be changed meanwhile.</Callout>;
  const itself = !!r.withdrawn?.itself; // its line says why
  if (draft.status !== "open" || !(itself || ["sent_back", "rejected"].includes(r.status))) return null;
  const why = !itself && [...(draft.history || [])].reverse().find((h) => h.what === "returned")?.note;
  return (
    <Callout tone="warning" role={null} className="mb-4">
      <p className="m-0">{line}{why ? `: ${why}` : "."}</p>
      <p className="m-0">Change it and issue it again, or withdraw it.</p>
    </Callout>
  );
}

function IssueForm({ draft, jobs, onClose, onDone }) {
  const [note, setNote] = useState("");
  const updated = jobs.filter((j) => j.choice === "update").length;
  return (
    <FormModal title={`Issue draft ${draft.number}?`} submitLabel="Issue" pendingLabel="Issuing…" onClose={onClose}
               onSubmit={async () => onDone(await issuePlanDraft(draft.id, note.trim()))}>
      <p className="m-0">{plural(draft.count, "change")} {draft.count === 1 ? "is" : "are"} made to the plan together, or none if one can&apos;t be.
        {draft.plan && ` ${draft.plan.name} gets its next version.`}
        {jobs.length > 0 && ` ${plural(updated, "open work order")} ${updated === 1 ? "is" : "are"} updated and ${jobs.length - updated} left as ${jobs.length - updated === 1 ? "it is" : "they are"}.`}</p>
      <Field label="Note" optional help="Kept with the version: such as why, or who agreed it">
        <TextArea rows={2} autoFocus value={note} onChange={(e) => setNote(e.target.value)} />
      </Field>
    </FormModal>
  );
}

const DID = { updated: "Updated", left: "Left as it was", cancelled: "Cancelled" };
function Issued({ draft }) {
  const { result, plan } = draft;
  const jobs = result?.jobs || [];
  return (
    <Panel.Section title="Issued" headingLevel={2} page fold={false} className="mb-4">
      <dl className="maint-dl">
        <dt>When</dt><dd>{fmtDate(draft.issued_on)}{draft.issued_by_name && ` by ${draft.issued_by_name}`}</dd>
        {draft.approval && <><dt>Approval</dt><dd><Link className="link quiet" to={approvalPath(draft.approval.id)}>{requestLine(draft.approval)}</Link></dd></>}
        {result?.version && <><dt>Version</dt><dd>{plan ? <Link className="link quiet" to={`${planPath(plan.id)}?tab=versions`}>Version {result.version}</Link> : result.version}</dd></>}
        {draft.note && <><dt>Note</dt><dd>{draft.note}</dd></>}
        {jobs.length > 0 && <><dt>Open work orders</dt><dd>{jobs.map((j) => (
          <div key={j.id}><Link className="link quiet" to={workOrderPath(j.id)}>#{j.number} {j.title}</Link>: {DID[j.did]?.toLowerCase() || j.did}</div>
        ))}</dd></>}
      </dl>
    </Panel.Section>
  );
}

function Conflicts({ rows, canTake, busy, onTake }) {
  return (
    <Callout tone="warning" role={null} title="Somebody has changed the same things since" className="mb-4"
             actions={canTake && <button className="secondary sm" disabled={busy} onClick={onTake}>{busy ? "Previewing…" : "Preview it again with these in"}</button>}>
      <ScrollCue className="maint-scroll"><table className="table table-compact">
        <thead><tr><th>What</th><th>Field</th><th>When this was saved</th><th className="maint-nowrap">Now</th><th>With this draft</th></tr></thead>
        <tbody>{rows.map((r) => (
          <tr key={`${r.id}-${r.field}`}><td className="plan-name">{r.name}</td><td className="maint-nowrap">{r.field || "—"}</td><td className="plan-words">{r.then || "—"}</td><td className="plan-words">{r.now}</td><td className="plan-words">{r.draft || "—"}</td></tr>
        ))}</tbody>
      </table></ScrollCue>
    </Callout>
  );
}

function Changes({ draft, preview, canEdit, home, onDrop }) {
  return (
    <Panel.Section title="Changes" count={draft.count} headingLevel={2} page>
      {!draft.count ? (
        <EmptyState inline>Nothing in it yet. {canEdit && (home ? <Link className="link" to={planPath(home, draft.id)}>Add changes from the plan</Link>
          : <>Open an asset&apos;s plan from <Link className="link" to={PLANS_PATH}>Plans</Link> and choose Add to it.</>)}</EmptyState>
      ) : (
        <ScrollCue className="maint-scroll"><table className="table">
          <thead><tr><th>Change</th><th>Task or package</th><th>Detail</th>{canEdit && <th><span className="sr-only">Actions</span></th>}</tr></thead>
          <tbody>{draft.changes.map((op, i) => {
            const tried = preview?.changes?.[i];
            const w = changeWords(op, draft.names, draft.changes, tried?.says);
            const failed = tried?.status === "failed";
            return (
              <tr key={i}>
                <td>{w.what}{failed && <> <Chip tone="danger">Can&apos;t be made</Chip></>}</td><td>{w.subject || "—"}</td><td className="plan-words">{w.detail || "—"}</td>
                {canEdit && <RowActions name={`${w.what}: ${w.subject}`} onDelete={() => onDrop(i)} deleteLabel="Take it out of the draft" />}
              </tr>
            );
          })}</tbody>
        </table></ScrollCue>
      )}
    </Panel.Section>
  );
}

// "12 → 6", or the one figure when it stays the same.
function Moved({ pair }) {
  if (pair.same) return pair.now;
  return <><span className="text-muted">{pair.was}</span> → {pair.now}</>;
}

function Year({ year, workOrders }) {
  const tasks = changedYearRows(year.tasks);
  const packages = changedYearRows(year.packages, PACKAGE_STATES);
  return (
    <>
      <Panel.Section title="The next 12 months" headingLevel={2} page>
        <ScrollCue className="maint-scroll"><table className="table table-numbers table-pin">
          <thead><tr><th>From {fmtDate(year.from)}</th><th>Now</th><th>With this draft</th><th>Difference</th></tr></thead>
          <tbody>{beforeAfterRows(year, { workOrders }).map((r) => (
            <tr key={r.label}><th scope="row">{r.label}</th>
              {["before", "after", "change"].map((k) => <td key={k}>{r[k]}{r.notes[k] && <span className="cell-range text-muted sm">{r.notes[k]}</span>}</td>)}</tr>
          ))}</tbody>
        </table></ScrollCue>
      </Panel.Section>
      <Panel.Section title="Tasks that move" count={tasks.length} headingLevel={2} page>
        {tasks.length === 0 ? <EmptyState inline>No task&apos;s dates, hours or cost change in the next 12 months.</EmptyState> : (
          <ScrollCue className="maint-scroll"><table className="table">
            <thead><tr><th>Task</th><th>Next due</th><th className="num">Times<span className="th-unit">a year</span></th><th className="num">Hours<span className="th-unit">a year</span></th>
              <th className="num">Cost<span className="th-unit">a year</span></th></tr></thead>
            <tbody>{tasks.map((t) => (
              <tr key={t.id}>
                <td className="plan-name">{t.name}{t.state && <> <Chip tone={t.tone}>{t.state}</Chip></>}<div className="text-muted sm">{t.on}</div></td>
                <td className="maint-nowrap"><Moved pair={t.next} />{t.later && <div className="text-muted sm">{t.later}</div>}</td><td className="num"><Moved pair={t.times} /></td>
                <td className="num"><Moved pair={t.hours} /></td><td className="num"><Moved pair={t.cost} /></td>
              </tr>
            ))}</tbody>
          </table></ScrollCue>
        )}
      </Panel.Section>
      {packages.length > 0 && (
        <Panel.Section title="Package visits that move" count={packages.length} headingLevel={2} page>
          <ScrollCue className="maint-scroll"><table className="table">
            <thead><tr><th>Package</th><th>Next visit</th><th className="num">Visits<span className="th-unit">a year</span></th></tr></thead>
            <tbody>{packages.map((p) => (
              <tr key={p.id}><td>{p.name}{p.state && <> <Chip tone={p.tone}>{p.state}</Chip></>}</td>
                <td className="maint-nowrap"><Moved pair={p.next} /></td><td className="num"><Moved pair={p.times} /></td></tr>
            ))}</tbody>
          </table></ScrollCue>
        </Panel.Section>
      )}
    </>
  );
}

function Jobs({ jobs, canChoose, onChoose }) {
  return (
    <Panel.Section title="Open work orders" count={jobs.length} headingLevel={2} page>
      <p className="text-muted mt-0">One that hasn&apos;t been started is updated. One that has is left as it is, with a note on it saying the plan has changed. Choose otherwise for any of them.</p>
      <ScrollCue className="maint-scroll"><table className="table">
        <thead><tr><th>Work order</th><th>Due</th><th>What changes on it</th><th>When this is issued</th></tr></thead>
        <tbody>{jobs.map((j) => (
          <tr key={j.id}>
            <td className="plan-name"><Link className="lib-name" to={workOrderPath(j.id)}>#{j.number} {j.title}</Link>
              <div className="text-muted sm">{[j.started ? `Started: ${j.started}` : "Not started", j.assignee].filter(Boolean).join(" · ")}</div></td>
            <td className="maint-nowrap">{fmtDate(j.due) || "—"}</td>
            <td className="plan-why">{jobLines(j).map((l) => <div key={l}>{l}</div>)}</td>
            <td className="plan-choice"><SegmentedControl size="sm" label={`Work order ${j.number}`} options={JOB_CHOICES} value={j.choice} onChange={(c) => onChoose(j, c)} disabled={!canChoose} /></td>
          </tr>
        ))}</tbody>
      </table></ScrollCue>
    </Panel.Section>
  );
}

const HAPPENED = { opened: "Started", edited: "Edited", sent: "Sent for approval", returned: "Sent back", withdrawn: "Withdrawn", issued: "Issued" };
function History({ rows }) {
  return (
    <Panel.Section title="History" count={rows.length} headingLevel={2} page defaultOpen={false}>
      <ScrollCue className="maint-scroll"><table className="table">
        <thead><tr><th>Date</th><th>What</th><th>By</th><th>Note</th></tr></thead>
        <tbody>{[...rows].reverse().map((h, i) => (
          <tr key={i}><td className="maint-nowrap">{fmtDate(h.on)}</td><td>{HAPPENED[h.what] || h.what}</td><td>{h.by_name || "—"}</td><td className="plan-words">{h.note || "—"}</td></tr>
        ))}</tbody>
      </table></ScrollCue>
    </Panel.Section>
  );
}
