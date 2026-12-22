import { useCallback, useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import {
  addCorrectiveAction, getFailureReport, listFailureReports, listMaintenanceWorkOrders, raiseActionWorkOrder,
  saveFailureReportInvestigation, setFailureReportStatus, updateCorrectiveAction, verifyFailureReport,
} from "../api.js";
import { workOrderPath } from "../maintenanceOrders.js";
import { useWorkManagementOn } from "../ConfigProvider.jsx";
import {
  ACTION_STATUSES, MAX_WHYS, RESULTS, ROOT_CAUSES, STATUSES, actionWhoText, canMoveTo, closeBlock, consequenceLabel, fmtWhen, historyRows,
  investigationBody, isOpen, itemText, lifeDataText, repeatSentence, resultLabel, rootCauseLabel, signOffText, stageOf, statusLabel,
} from "../failureReports.js";
import { SHORT_TEXT, tooLong } from "../maintenanceText.js";
import { useAuth } from "../AuthProvider.jsx";
import { useConfirm } from "./ConfirmProvider.jsx";
import MaintenancePhotos from "./MaintenancePhotos.jsx";
import { explorerCmms } from "../explorerTabs.js";
import { Field, fmtDate } from "./MaintenanceParts.jsx";
import NewFailureReportModal from "./NewFailureReportModal.jsx";
import { DateInput } from "./ui/DateTimeInput.jsx";
import Button from "./ui/Button.jsx";
import Loading from "./ui/Loading.jsx";
import { Radio, Select, TextArea, TextInput } from "./ui/Controls.jsx";
import Panel from "./Panel.jsx";
import { panelMode } from "./panel.js";
import usePhone from "../usePhone.js";
import EmptyState from "./ui/EmptyState.jsx";
import LoadFailed from "./LoadFailed.jsx";

// One failure report, in the Failure reports tab in place of the list: its
// stage on the loop (Reported › Investigating › Corrective action › Verifying
// › Closed, with Rejected and No fault found aside), the facts, then the loop's cards in order,
// the one for the stage it's at open: Investigation (notes, root cause, the
// whys), Corrective actions (what, who, by when, done or dropped), Verification
// (did it work? with the repeat check beside it), Close (the sign-off), No fault
// found (tested, nothing wrong: kept as a removal) and Reject (the reason, a duplicate). Photos, then every change at the bottom.
// Every save shows a short message and the report as the server now has it;
// a refusal shows the server's words. `onStatusChanged`: the tree's roll-up
// counts open reports, so it's read again when a report opens or closes.

const CARD_OF_STAGE = { investigating: "investigation", corrective_action: "actions", verifying: "verification" };

// What a save did, or why it failed: in the panel's head, or beside the button that was pressed.
function Said({ message }) {
  return <span className={`fr-msg ${message.tone}`} role="status">{message.text}</span>;
}

// What happened, in a few words, when a save fails.
function failText(e) {
  const msg = e?.message || "";
  return !msg || msg === "Failed to fetch" || /NetworkError|Load failed/i.test(msg)
    ? "Couldn't save. Check your connection and try again." : msg;
}

// A card of the loop that folds (a Panel section): open when its stage is the current one (or
// toggled), its one-line summary in the heading while folded.
function Fold({ id, title, summary, open, onToggle, children, className = "" }) {
  return (
    <Panel.Section id={`fr-${id}`} title={title} summary={summary} open={open} onToggle={() => onToggle(id)}
                   className={`fr-card ${className}`.trim()}>
      {children}
    </Panel.Section>
  );
}

// The loop as steps: the stage it's at is marked; an open report can be moved
// to any other open stage by its step (Closed goes through the Close card);
// a closed or rejected one back into the loop (a reopen, asked first).
function Stepper({ status, onMove, busy }) {
  const at = STATUSES.indexOf(status);
  return (
    <ol className="fr-steps" aria-label="Stage">
      {STATUSES.map((s, i) => {
        const can = s !== "closed" && canMoveTo(status, s);
        const cls = ["fr-step", s === status ? "current" : "", at >= 0 && i < at ? "done" : ""].filter(Boolean).join(" ");
        return (
          <li key={s} className={cls}>
            {can ? (
              <button type="button" className="fr-step-btn" disabled={busy} onClick={() => onMove(s)}
                      title={isOpen(status) ? `Move to ${statusLabel(s)}` : `Reopen at ${statusLabel(s)}`}>
                {statusLabel(s)}
              </button>
            ) : (
              <span className="fr-step-btn" aria-current={s === status ? "step" : undefined}>{statusLabel(s)}</span>
            )}
          </li>
        );
      })}
    </ol>
  );
}

function Investigation({ report, editable, onSave, busy, said, next }) {
  const inv = report.investigation;
  const [notes, setNotes] = useState(inv?.notes || "");
  const [category, setCategory] = useState(inv?.root_cause_category || "");
  const [rootCause, setRootCause] = useState(inv?.root_cause || "");
  const [whys, setWhys] = useState(inv?.whys?.length ? inv.whys : [""]);
  useEffect(() => {
    setNotes(inv?.notes || "");
    setCategory(inv?.root_cause_category || "");
    setRootCause(inv?.root_cause || "");
    setWhys(inv?.whys?.length ? inv.whys : [""]);
  }, [inv]);
  if (!editable) {
    if (!inv) return <EmptyState inline>Not investigated.</EmptyState>;
    return (
      <Panel.Facts label="Investigation" facts={[
        inv.notes && { key: "notes", label: "Notes", value: <span className="fr-pre">{inv.notes}</span> },
        { key: "cause", label: "Root cause", value: [rootCauseLabel(inv.root_cause_category), inv.root_cause].filter(Boolean).join(": ") || "Not said" },
        inv.whys?.length > 0 && { key: "whys", label: "The whys", value: <ol className="fr-whys-read">{inv.whys.map((w, i) => <li key={i}>{w}</li>)}</ol> },
        inv.on && { key: "on", label: "Recorded", value: fmtDate(inv.on), bound: inv.by ? `by ${inv.by}` : null },
      ]} />
    );
  }
  const setWhy = (i, v) => setWhys((w) => w.map((x, j) => (j === i ? v : x)));
  const save = () => onSave(investigationBody(inv, { notes, category, rootCause, whys }));
  return (
    <div className="rcm-form fr-form">
      <Field label="What was found">
        <TextArea rows={3} value={notes} placeholder="What was inspected, measured or taken apart, and what it showed"
                  onChange={(e) => setNotes(e.target.value)} />
      </Field>
      <div className="fr-modal-row">
        <Field label="Root cause category">
          <Select value={category} onChange={(e) => setCategory(e.target.value)}>
            <option value="">Not said yet</option>
            {ROOT_CAUSES.map((c) => <option key={c.id} value={c.id}>{c.label}</option>)}
          </Select>
        </Field>
        <Field label="Root cause" text={rootCause} max={SHORT_TEXT}>
          <TextInput value={rootCause} placeholder="e.g. Misaligned coupling after the last overhaul" onChange={(e) => setRootCause(e.target.value)} />
        </Field>
      </div>
      <fieldset className="fr-whys">
        <legend>The whys <span className="text-muted sm">(ask why until the cause is something you can change; up to {MAX_WHYS})</span></legend>
        <ol>
          {whys.map((w, i) => (
            <li key={i}>
              <TextInput value={w} aria-label={`Why ${i + 1}`} placeholder={i === 0 ? "Why did it fail?" : "Why was that?"}
                         onChange={(e) => setWhy(i, e.target.value)} />
              {whys.length > 1 && (
                <button type="button" className="secondary sm" aria-label={`Remove why ${i + 1}`}
                        onClick={() => setWhys((x) => x.filter((_, j) => j !== i))}>✕</button>
              )}
            </li>
          ))}
        </ol>
        {whys.length < MAX_WHYS && (
          <button type="button" className="secondary sm" onClick={() => setWhys((x) => [...x, ""])}>Add a why</button>
        )}
      </fieldset>
      <div className="actions justify-end">
        {said && <Said message={said} />}
        {next && <Button variant="secondary" onClick={next} disabled={busy}>Mark as investigating</Button>}
        <button type="button" onClick={save} disabled={busy || tooLong(rootCause)}>{busy ? "Saving…" : "Save investigation"}</button>
      </div>
    </div>
  );
}

// The work orders a corrective action can link: those on the report's position or its
// item, open ones first, then the latest closed.
function useReportWorkOrders(report, enabled) {
  const [wos, setWos] = useState([]);
  const ids = [report.position?.id, report.item?.id].filter(Boolean).join(",");
  useEffect(() => {
    if (!enabled) return undefined;
    let live = true;
    const wanted = new Set(ids.split(","));
    Promise.all([listMaintenanceWorkOrders({ status: "open" }), listMaintenanceWorkOrders({ status: "done", limit: 200 })])
      .then(([o, d]) => {
        if (!live) return;
        const rows = [...(o.work_orders || []), ...(d.work_orders || [])].filter((w) => wanted.has(w.subject?.id));
        setWos(rows);
      })
      .catch(() => live && setWos([]));
    return () => { live = false; };
  }, [ids, enabled]);
  return wos;
}

function woText(w) {
  return `#${w.number} ${w.title}${w.status === "closed" ? " (closed)" : w.status === "cancelled" ? " (cancelled)" : ""}`;
}

function Actions({ report, editable, today, onAdd, onUpdate, onRaise, busy, said, next }) {
  const [what, setWhat] = useState("");
  const [owner, setOwner] = useState("");
  const [due, setDue] = useState("");
  const [ref, setRef] = useState("");
  const [woId, setWoId] = useState("");
  const actions = report.actions || [];
  // Work management off (workManagement.js): an action keeps a reference kept elsewhere
  // and is marked done here; no work order is raised, linked or shown.
  // Work orders: with work management on, and for an account that has them (not one with the tree
  // and failure reports alone, explorerTabs.js explorerCmms): else a reference kept elsewhere.
  const workOrders = useWorkManagementOn() && explorerCmms();
  const wos = useReportWorkOrders(report, editable && workOrders);
  const add = async () => {
    const ok = await onAdd({ what: what.trim(), owner: owner.trim(), due: due || null, work_order_ref: ref.trim(),
      work_order_id: woId || null });
    if (!ok) return; // the reason is said; what was typed stays to try again
    setWhat(""); setOwner(""); setDue(""); setRef(""); setWoId("");
  };
  return (
    <>
      {actions.length ? (
        <div className="maint-scroll fr-actions">
          <table className="table">
            <thead>
              <tr><th>What</th><th>Owner</th><th>Due</th><th>{workOrders ? "Work order" : "Reference"}</th><th>Status</th>{editable && <th><span className="sr-only">Change</span></th>}</tr>
            </thead>
            <tbody>
              {actions.map((a) => (
                <tr key={a.id} className={a.status !== "open" ? "fr-action-done" : undefined}>
                  <td className="fr-action-what">{a.what}</td>
                  <td data-label="Owner">{a.owner || <span className="text-muted sm">—</span>}</td>
                  <td data-label="Due" className={a.due && a.status === "open" && a.due < today ? "maint-overdue" : "text-muted sm"}>
                    {a.due ? `${fmtDate(a.due)}${a.status === "open" && a.due < today ? " (overdue)" : ""}` : "—"}
                  </td>
                  <td data-label={workOrders ? "Work order" : "Reference"}>
                    {!workOrders ? (a.work_order_ref || <span className="text-muted sm">—</span>)
                      : a.work_order ? <Link to={workOrderPath(a.work_order.id)}>{woText(a.work_order)}</Link>
                      : a.work_order_ref || (editable && a.status === "open" ? (
                        <button type="button" className="secondary sm" disabled={busy} onClick={() => onRaise(a.id)}
                                title="A corrective work order on this position, linked to this action">Raise work order</button>
                      ) : <span className="text-muted sm">—</span>)}
                    {workOrders && a.work_order && a.work_order_ref && <div className="text-muted sm">{a.work_order_ref}</div>}
                  </td>
                  <td data-label="Status">
                    <span className={`td-pill act-${a.status}`}>{ACTION_STATUSES[a.status] || a.status}</span>
                    {actionWhoText(a, fmtDate) && <div className="text-muted sm">{actionWhoText(a, fmtDate)}</div>}
                  </td>
                  {editable && (
                    <td className="fr-action-btns">
                      {a.status === "open" ? (
                        <>
                          <button type="button" className="sm" disabled={busy} onClick={() => onUpdate(a.id, { status: "done", done_on: today }, "Marked done.")}>Done</button>
                          <button type="button" className="secondary sm" disabled={busy} onClick={() => onUpdate(a.id, { status: "dropped" }, "Dropped.")}>Drop</button>
                        </>
                      ) : (
                        <button type="button" className="secondary sm" disabled={busy} onClick={() => onUpdate(a.id, { status: "open", done_on: null }, "Open again.")}>Reopen</button>
                      )}
                    </td>
                  )}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : <EmptyState inline>No corrective action yet. What will stop this failure happening again?</EmptyState>}
      {editable && (
        <div className="rcm-form fr-form fr-add-action">
          <Field label="What will be done" text={what} max={SHORT_TEXT}>
            <TextInput value={what} placeholder="e.g. Replace the coupling and align to 0.05 mm" onChange={(e) => setWhat(e.target.value)} />
          </Field>
          <div className="fr-modal-row fr-row-3">
            <Field label="Owner" text={owner} max={SHORT_TEXT}>
              <TextInput value={owner} placeholder="A name" onChange={(e) => setOwner(e.target.value)} />
            </Field>
            <Field label="Due (optional)">
              <DateInput value={due} onChange={(e) => setDue(e.target.value)} />
            </Field>
            {workOrders && (
              <Field label="Work order (optional)">
                <Select value={woId} onChange={(e) => setWoId(e.target.value)}>
                  <option value="">None yet (raise one from the action once added)</option>
                  {wos.map((w) => <option key={w.id} value={w.id}>{woText(w)}</option>)}
                </Select>
              </Field>
            )}
          </div>
          <Field label={workOrders ? "Or a reference kept elsewhere (optional)" : "A reference kept elsewhere (optional)"} text={ref} max={SHORT_TEXT}>
            <TextInput value={ref} placeholder="A number or link in another system" onChange={(e) => setRef(e.target.value)} />
          </Field>
          <div className="actions justify-end">
            {said && <Said message={said} />}
            {next && <Button variant="secondary" onClick={next} disabled={busy}>Move to corrective action</Button>}
            <button type="button" onClick={add} disabled={busy || !what.trim() || tooLong(what) || tooLong(owner) || tooLong(ref)}>
              {busy ? "Adding…" : "Add action"}
            </button>
          </div>
        </div>
      )}
    </>
  );
}

function Verification({ report, editable, today, onSave, busy, said }) {
  const v = report.verification;
  const [on, setOn] = useState(v?.verified_on || today || "");
  const [result, setResult] = useState(v?.result || "");
  const [notes, setNotes] = useState(v?.notes || "");
  useEffect(() => {
    setOn(v?.verified_on || today || "");
    setResult(v?.result || "");
    setNotes(v?.notes || "");
  }, [v, today]);
  const repeat = repeatSentence(report.repeat_check, fmtDate);
  return (
    <>
      {repeat && <p className={`fr-repeat${report.repeat_check?.repeats ? " maint-overdue" : " td-ok"}`}>{repeat}</p>}
      {editable ? (
        <div className="rcm-form fr-form">
          <fieldset className="fr-radios">
            <legend>Did the corrective action work?</legend>
            {RESULTS.map((r) => (
              <Radio key={r.id} className="fr-radio" name="fr-result" value={r.id} checked={result === r.id}
                     onChange={() => setResult(r.id)} label={<span>{r.label}</span>} />
            ))}
          </fieldset>
          <div className="fr-modal-row">
            <Field label="Checked on">
              <DateInput value={on} max={today || undefined} onChange={(e) => setOn(e.target.value)} />
            </Field>
            <Field label="Notes (optional)">
              <TextInput value={notes} placeholder="What was checked, and how" onChange={(e) => setNotes(e.target.value)} />
            </Field>
          </div>
          <div className="actions justify-end">
            {said && <Said message={said} />}
            <button type="button" disabled={busy || !result || !on}
                    onClick={() => onSave({ result, notes: notes.trim(), verified_on: on })}>{busy ? "Saving…" : "Save verification"}</button>
          </div>
        </div>
      ) : v ? (
        <Panel.Facts label="Verification" facts={[
          { key: "result", label: "Result", value: resultLabel(v.result) },
          { key: "on", label: "Checked on", value: fmtDate(v.verified_on), bound: v.by ? `by ${v.by}` : null },
          v.notes && { key: "notes", label: "Notes", value: v.notes },
        ]} />
      ) : <EmptyState inline>Not verified.</EmptyState>}
    </>
  );
}

function Close({ report, user, today, onClose, busy }) {
  const [note, setNote] = useState("");
  const block = closeBlock(report);
  const who = user?.displayName || user?.email || "you";
  return (
    <div className="rcm-form fr-form">
      <p className="text-muted">Signed off by <strong>{who}</strong> on {fmtDate(today)}.</p>
      <Field label="Sign-off note (optional)">
        <TextInput value={note} placeholder="e.g. Coupling replaced and aligned; no leak in 60 days" onChange={(e) => setNote(e.target.value)} />
      </Field>
      {block && <p className="fr-block" role="note">{block}</p>}
      <div className="actions flex-nowrap items-stretch justify-end">
        <button type="button" disabled={busy || !!block} onClick={() => onClose(note.trim())}>{busy ? "Closing…" : "Close report"}</button>
      </div>
    </div>
  );
}

function Reject({ report, onReject, busy }) {
  const [reason, setReason] = useState("");
  const [duplicateOf, setDuplicateOf] = useState("");
  const [others, setOthers] = useState(null);
  useEffect(() => {
    let live = true;
    listFailureReports({ status: "all", sort: "newest", limit: 200 })
      .then((d) => live && setOthers((d.reports || []).filter((r) => r.id !== report.id)))
      .catch(() => live && setOthers([]));
    return () => { live = false; };
  }, [report.id]);
  return (
    <div className="rcm-form fr-form">
      <Field label="Why it's rejected">
        <TextInput value={reason} placeholder="e.g. Not a failure: the trip was a test" onChange={(e) => setReason(e.target.value)} />
      </Field>
      <Field label="A duplicate of (optional)">
        <Select value={duplicateOf} onChange={(e) => setDuplicateOf(e.target.value)}>
          <option value="">Not a duplicate</option>
          {(others || []).map((r) => <option key={r.id} value={r.id}>{r.label} · {r.title}</option>)}
        </Select>
      </Field>
      <div className="actions flex-nowrap items-stretch justify-end">
        <button type="button" className="secondary danger" disabled={busy || !reason.trim()}
                onClick={() => onReject(reason.trim(), duplicateOf || null)}>{busy ? "Rejecting…" : "Reject report"}</button>
      </div>
    </div>
  );
}

// No fault found: the removal was tested and nothing was wrong. The report ends
// here but is kept as a removal (it used a spare and labour), never a failure.
function NoFaultFound({ onSave, busy }) {
  const [finding, setFinding] = useState("");
  const [tested, setTested] = useState("");
  return (
    <div className="rcm-form fr-form">
      <p className="text-muted">Kept as a removal: it doesn't count as a failure in the life data, so a life it ended is counted as still working when it came off.</p>
      <Field label="What the test found">
        <TextInput value={finding} placeholder="e.g. Passed every test, no fault found" onChange={(e) => setFinding(e.target.value)} />
      </Field>
      <Field label="How it was tested (optional)" text={tested} max={SHORT_TEXT}>
        <TextInput value={tested} placeholder="e.g. Depot test set TS-2, with thermal soak" onChange={(e) => setTested(e.target.value)} />
      </Field>
      <div className="actions flex-nowrap items-stretch justify-end">
        <button type="button" className="secondary" disabled={busy || !finding.trim() || tooLong(tested)}
                onClick={() => onSave(finding.trim(), tested.trim())}>{busy ? "Saving…" : "Record no fault found"}</button>
      </div>
    </div>
  );
}

export default function FailureReportDetail({ id, today, viewOnly, onBack, onStatusChanged }) {
  const confirm = useConfirm();
  const { user } = useAuth();
  const [report, setReport] = useState(null);
  const [error, setError] = useState(null);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState(null);
  const [editing, setEditing] = useState(false);
  const [folds, setFolds] = useState({});
  const heading = useRef(null);
  const phone = usePhone();

  const load = useCallback(() => {
    setError(null);
    return getFailureReport(id).then(setReport).catch((e) => setError(e.message));
  }, [id]);
  useEffect(() => {
    setReport(null);
    setFolds({});
    load();
  }, [load]);
  useEffect(() => {
    if (report && heading.current) heading.current.focus({ preventScroll: true });
  }, [report?.id]); // eslint-disable-line react-hooks/exhaustive-deps

  const say = (text, tone = "ok", card = null) => setMessage({ text, tone, card, at: Date.now() });
  useEffect(() => {
    if (!message || message.tone === "error") return undefined;
    const t = setTimeout(() => setMessage((m) => (m === message ? null : m)), 6000);
    return () => clearTimeout(t);
  }, [message]);

  // A change: the server's view of the report comes back; the tree's roll-up
  // is read again when the status changed (it counts open reports).
  // `card`: whose button was pressed. Its message shows beside that button (the head can be a
  // screen above it: "saving gave no sign").
  const run = async (fn, text, { tree = false, card = null } = {}) => {
    if (busy) return false;
    setBusy(true);
    setMessage(null);
    try {
      const before = report?.status;
      const view = await fn();
      setReport(view);
      say(typeof text === "function" ? text(view) : text, "ok", card);
      if (tree || view.status !== before) onStatusChanged?.();
      return true;
    } catch (e) {
      say(failText(e), "error", card);
      return false;
    } finally {
      setBusy(false);
    }
  };
  const move = async (status) => {
    if (!report) return;
    if (!isOpen(report.status)) {
      const ok = await confirm({
        title: `Reopen ${report.label}?`,
        body: `It goes back to ${statusLabel(status)}. Its sign-off is kept in the history.`,
        confirmLabel: "Reopen",
      });
      if (!ok) return;
    }
    run(() => setFailureReportStatus(report.id, { status }), `Now ${statusLabel(status).toLowerCase()}.`);
  };

  // A wide Panel in place of the list (a sheet on a phone): × (‹ Back on a phone) and Esc go back to
  // the list.
  const mode = panelMode({ phone, expanded: true });
  const frame = { mode, legacyClass: "", className: "fr-detail", kind: "Failure report", onClose: onBack, closeLabel: "Back to all reports" };
  if (error) {
    return (
      <Panel {...frame} ariaLabel="Failure report">
        <LoadFailed error={error} what="Couldn't load the report." onRetry={load} />
      </Panel>
    );
  }
  if (!report) {
    return <Panel {...frame} ariaLabel="Failure report"><Loading /></Panel>;
  }

  const open = isOpen(report.status);
  const editable = open && !viewOnly;
  const stage = stageOf(report);
  const stageCard = CARD_OF_STAGE[stage];
  const saidBy = (card) => (message?.card === card ? message : null);
  const isFolded = (key) => !(folds[key] ?? (key === stageCard || (stage === "verifying" && key === "close")));
  const toggle = (key) => setFolds((f) => ({ ...f, [key]: isFolded(key) }));
  const actions = report.actions || [];
  const openActions = actions.filter((a) => a.status === "open").length;
  const inv = report.investigation;
  const invSummary = inv ? ([rootCauseLabel(inv.root_cause_category), inv.root_cause].filter(Boolean).join(": ") || "Notes recorded") : "Not started";
  const actSummary = actions.length ? `${actions.length} ${actions.length === 1 ? "action" : "actions"}${openActions ? `, ${openActions} open` : ", all done"}` : "None yet";
  const verSummary = report.verification ? `${resultLabel(report.verification.result)} · ${fmtDate(report.verification.verified_on)}` : "Not yet";
  const closeSummary = report.closed ? signOffText("Closed", report.closed, fmtDate) : closeBlock(report) ? "Not yet" : "Ready to close";
  const p = report.position || {};
  // The way down to the position (its path may or may not end with itself).
  const above = (p.path || []).filter((x) => x.id !== p.id).map((x) => x.name);
  const path = [...above, p.name].filter(Boolean).join(" › ");

  const signoff = report.status === "rejected" && report.rejected ? (
    <span className="fr-signoff maint-overdue">
      {signOffText("Rejected", report.rejected, fmtDate)}
      {report.rejected.duplicate_of && <span className="text-muted sm"> · a duplicate of another report</span>}
    </span>
  ) : report.status === "closed" && report.closed ? <span className="fr-signoff td-ok">{signOffText("Closed", report.closed, fmtDate)}</span>
    : report.status === "no_fault_found" && report.no_fault_found ? (
      <span className="fr-signoff">
        {signOffText("No fault found", report.no_fault_found, fmtDate)}
        {report.no_fault_found.tested_with && <span className="text-muted sm"> · tested with {report.no_fault_found.tested_with}</span>}
        <span className="text-muted sm"> · kept as a removal, not a failure</span>
      </span>
    ) : null;
  const fm = report.failure_mode;

  return (
    <Panel {...frame} busy={busy} ariaLabel={`Failure report ${report.label}`} where={p.name || ""}
           title={<><span className="fr-label">{report.label}</span> {report.title}</>} headingRef={heading}
           status={<span className={`td-pill st-${report.status}`}>{statusLabel(report.status)}</span>}
           sub={message && !message.card ? <Said message={message} /> : null}
           answer={signoff}
           actions={editable ? <button type="button" className="secondary sm" onClick={() => setEditing(true)}>Edit…</button> : null}
           facts={[
             { key: "when", label: "When", value: fmtDate(report.occurred_on), bound: `reported ${fmtDate(report.filed_on)}` },
             { key: "who", label: "Who found it", value: report.found_by || "Not said" },
             { key: "position", label: "Position", value: path || p.name || "—" },
             { key: "item", label: "Item", value: itemText(report.item) || "None", bound: itemText(report.item) ? null : "nothing was fitted at this position at the time" },
             { key: "mode", label: "Failure mode", value: fm ? fm.text : "Not known",
               bound: fm ? [fm.on && `analysed on ${fm.on.name}`, fm.ad_hoc && "not in the RCM"].filter(Boolean).join(" · ") || null : null },
             { key: "consequence", label: "Consequence", value: consequenceLabel(report.consequence) },
           ]}>
      <Stepper status={report.status} onMove={move} busy={busy || !!viewOnly} />
      {viewOnly && <p className="text-muted">{viewOnly}</p>}
      {(report.description || lifeDataText(report.life_data, fmtDate)) && (
        <Panel.Section className="fr-card">
          {report.description && <p className="fr-pre">{report.description}</p>}
          {lifeDataText(report.life_data, fmtDate) && <p className="text-muted">{lifeDataText(report.life_data, fmtDate)}</p>}
        </Panel.Section>
      )}

      <Fold id="investigation" title="Investigation" summary={invSummary} open={!isFolded("investigation")} onToggle={toggle}>
        <Investigation report={report} editable={editable} busy={busy} said={saidBy("investigation")}
                       next={editable && report.status === "reported" && inv ? () => move("investigating") : null}
                       onSave={(body) => run(() => saveFailureReportInvestigation(report.id, body), "Investigation saved.", { card: "investigation" })} />
      </Fold>
      <Fold id="actions" title="Corrective actions" summary={actSummary} open={!isFolded("actions")} onToggle={toggle}>
        <Actions report={report} editable={editable} today={today} busy={busy} said={saidBy("actions")}
                 next={editable && ["reported", "investigating"].includes(report.status) && actions.length ? () => move("corrective_action") : null}
                 onAdd={(body) => run(() => addCorrectiveAction(report.id, body), "Action added.", { card: "actions" })}
                 onUpdate={(aid, body, text) => run(() => updateCorrectiveAction(report.id, aid, body), text, { card: "actions" })}
                 onRaise={(aid) => run(() => raiseActionWorkOrder(report.id, aid),
                   (view) => `Raised work order #${view.actions.find((x) => x.id === aid)?.work_order?.number ?? ""}, linked to this action.`, { card: "actions" })} />
      </Fold>
      <Fold id="verification" title="Verification" summary={verSummary} open={!isFolded("verification")} onToggle={toggle}>
        <Verification report={report} editable={editable} today={today} busy={busy} said={saidBy("verification")}
                      onSave={(body) => run(() => verifyFailureReport(report.id, body), "Verification saved.", { card: "verification" })} />
      </Fold>
      {open && (
        <Fold id="close" title="Close" summary={closeSummary} open={!isFolded("close")} onToggle={toggle}>
          {editable ? (
            <Close report={report} user={user} today={today} busy={busy}
                   onClose={(note) => run(() => setFailureReportStatus(report.id, { status: "closed", note }), `Closed ${report.label}.`)} />
          ) : <p className="text-muted">{viewOnly}</p>}
        </Fold>
      )}
      {open && (
        <Fold id="nff" title="No fault found" summary="Tested and nothing wrong: kept as a removal" open={!isFolded("nff")} onToggle={toggle}>
          {editable ? (
            <NoFaultFound busy={busy}
                          onSave={(note, testedWith) => run(() => setFailureReportStatus(report.id, { status: "no_fault_found", note, tested_with: testedWith || undefined }), `${report.label}: no fault found.`)} />
          ) : <p className="text-muted">{viewOnly}</p>}
        </Fold>
      )}
      {open && (
        <Fold id="reject" title="Reject" summary="Not a failure (no removal), or a duplicate" open={!isFolded("reject")} onToggle={toggle} className="fr-reject">
          {editable ? (
            <Reject report={report} busy={busy}
                    onReject={(note, duplicateOf) => run(() => setFailureReportStatus(report.id, { status: "rejected", note, duplicate_of: duplicateOf }), `Rejected ${report.label}.`)} />
          ) : <p className="text-muted">{viewOnly}</p>}
        </Fold>
      )}

      {explorerCmms() && <MaintenancePhotos targetId={report.id} targetName={report.label} targetKind="FailureReport" photos={report.photos || []} onChanged={load}
                         related={[
                           p.id ? { id: p.id, kind: "Position", name: p.name } : null,
                           report.item?.id && report.item.exists !== false ? { id: report.item.id, kind: "Item", name: report.item.name } : null,
                         ].filter(Boolean)} />}

      <Panel.Section title="History" count={historyRows(report.history).length || null} fold={false} className="fr-card">
        <ul className="fr-history">
          {historyRows(report.history).map((h, i) => (
            <li key={i}><span className="text-muted sm">{fmtWhen(h.at)}{h.by ? ` · ${h.by}` : ""} · </span>{h.change}</li>
          ))}
        </ul>
      </Panel.Section>

      {editing && (
        <NewFailureReportModal positionId={p.id} positionName={p.name} today={today} report={report}
                               onClose={() => setEditing(false)}
                               onDone={(view) => { setEditing(false); setReport(view); say("Saved."); }} />
      )}
    </Panel>
  );
}
