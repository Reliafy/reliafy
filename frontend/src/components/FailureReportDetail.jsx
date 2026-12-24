import { useCallback, useEffect, useRef, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import {
  addCorrectiveAction, addFailureReportNote, confirmFailureReport, detachFromFailureReport, getFailureReport, raiseActionWorkOrder,
  saveFailureReportInvestigation, setFailureReportStatus, updateCorrectiveAction, verifyFailureReport,
} from "../api.js";
import {
  STATUSES, canMoveTo, consequenceLabel, fmtWhen, historyRows, isOpen, itemText, lifeDataText, reportLink, resultLabel, rootCauseLabel,
  signOffText, stageOf, statusLabel,
} from "../failureReports.js";
import { closeSummary, withoutCheckText } from "../reportEnds.js";
import { isMe, positionPath, withFact, workRecorded } from "../reportHandover.js";
import { useAuth } from "../AuthProvider.jsx";
import { useConfirm } from "./ConfirmProvider.jsx";
import MaintenancePhotos from "./MaintenancePhotos.jsx";
import { explorerCmms } from "../explorerTabs.js";
import { fmtDate } from "./MaintenanceParts.jsx";
import { Actions, Attached, Investigation, Notes, Said, Verification } from "./FailureReportCards.jsx";
import Ends from "./FailureReportEnds.jsx";
import { StopDialog, StopList } from "./AssetStops.jsx";
import { stopsSummary } from "../assetStops.js";
import { AttachModal, CheckModal, DoneModal, EditActionModal, GiveModal, MoveModal, useTeamMembers } from "./FailureReportForms.jsx";
import NewFailureReportModal from "./NewFailureReportModal.jsx";
import ReportPlanChanges from "./ReportPlanChanges.jsx";
import Button from "./ui/Button.jsx";
import Loading from "./ui/Loading.jsx";
import Panel from "./Panel.jsx";
import { panelMode } from "./panel.js";
import usePhone from "../usePhone.js";
import LoadFailed from "./LoadFailed.jsx";

// One failure report, in the Failure reports tab in place of the list: its
// stage on the loop (Reported › Investigating › Corrective action › Verifying
// › Closed, with Rejected and No fault found aside), the facts, then the loop's cards in order,
// the one for the stage it's at open: Investigation (notes, root cause, the
// whys), Corrective actions (what, who, by when, done or dropped), Verification
// (did it work? with the repeat check beside it), then Close, its three ends in one card: closed (who did
// what, the sign-off), no fault found (tested, nothing wrong: kept as a removal) or rejected (the reason, a
// duplicate). The cards are in FailureReportCards.jsx and FailureReportEnds.jsx, the dialogs in FailureReportForms.jsx. Notes and the attached analyses sit with them.
// "Give to…" hands it to the person who has it next. Photos, then every change at the bottom.
// Every save shows a short message and the report as the server now has it;
// a refusal shows the server's words. `onStatusChanged`: the tree's roll-up
// counts open reports, so it's read again when a report opens or closes.

const HISTORY_ROWS = 8; // the latest ones; the rest under "Show all"
const ENDED = { closed: (r) => `Closed ${r}.`, no_fault_found: (r) => `${r}: no fault found.`, rejected: (r) => `Rejected ${r}.` };
const CARD_OF_STAGE = { investigating: "investigation", corrective_action: "actions", verifying: "verification" };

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
// A step passed is marked done when something was recorded at it (workRecorded): a report closed
// straight from Reported didn't have its cause found or its fix checked.
function Stepper({ report, onMove, busy }) {
  const status = report.status;
  const at = STATUSES.indexOf(status);
  return (
    <ol className="fr-steps" aria-label="Stage">
      {STATUSES.map((s, i) => {
        const can = s !== "closed" && canMoveTo(status, s);
        const cls = ["fr-step", s === status ? "current" : "", at >= 0 && i < at && workRecorded(report, s) ? "done" : ""].filter(Boolean).join(" ");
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

export default function FailureReportDetail({ id, today, viewOnly, onBack, onStatusChanged }) {
  const confirm = useConfirm();
  const { user: signedIn } = useAuth();
  // The name the server records what you do under (`you`): the sign-off, and what's yours, go by it.
  const [you, setYou] = useState("");
  const user = signedIn && you ? { ...signedIn, displayName: you } : signedIn;
  const [report, setReport] = useState(null);
  const [error, setError] = useState(null);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState(null);
  // The dialog open: {what: "edit" | "give" | "attach" | "check" | "move" | "done" | "action" | "stop", action?, stop?}.
  const [dialog, setDialog] = useState(null);
  const [allHistory, setAllHistory] = useState(false);
  const members = useTeamMembers();
  const navigate = useNavigate();
  const [folds, setFolds] = useState({});
  const heading = useRef(null);
  const phone = usePhone();

  const load = useCallback(() => {
    setError(null);
    return getFailureReport(id).then((r) => { setYou(r.you || ""); setReport(r); }).catch((e) => setError(e.message));
  }, [id]);
  useEffect(() => {
    setReport(null);
    setFolds({});
    setDialog(null);
    setAllHistory(false);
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
  // A dialog's own save (its error shows in it): the report as it now is, and what happened.
  const saved = (view, text, card = null) => {
    setDialog(null);
    setReport(view);
    say(text, "ok", card);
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
  const frame = { mode, legacyClass: "", className: "fr-detail", kind: "Failure report", onClose: onBack, closeLabel: "Back to the list of reports" };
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
  const isFolded = (key) => !(folds[key] ?? (key === stageCard || (key === "notes" && notes.length > 0) || (key === "close" && report.to_look_at) || (stage === "verifying" && key === "close")));
  const toggle = (key) => setFolds((f) => ({ ...f, [key]: isFolded(key) }));
  const actions = report.actions || [];
  const openActions = actions.filter((a) => a.status === "open").length;
  const inv = report.investigation;
  const invSummary = inv ? ([rootCauseLabel(inv.root_cause_category), inv.root_cause].filter(Boolean).join(": ") || "Notes recorded") : "Not started";
  const actSummary = actions.length ? `${actions.length} ${actions.length === 1 ? "action" : "actions"}${openActions ? `, ${openActions} open` : ", all done"}` : "None yet";
  const verSummary = report.verification ? `${resultLabel(report.verification.result)} · ${fmtDate(report.verification.verified_on)}` : "Not yet";
  const p = report.position || {};
  const notes = report.notes || [];
  // (One to look at says it isn't counted on its own card.)
  const lifeText = report.to_look_at ? "" : lifeDataText(report.life_data, fmtDate);
  const links = report.links || [];
  const given = withFact(report.with, user, fmtDate);
  const duplicate = report.rejected?.duplicate_report;
  const history = historyRows(report.history);
  const more = [
    { id: "print", label: "Print or save as PDF…", onSelect: () => navigate(`/asset-register/failure-reports/${report.id}/print`) },
    editable && { id: "move", label: "Move to another position…", onSelect: () => setDialog({ what: "move" }) },
  ].filter(Boolean);

  const signoff = report.status === "rejected" && report.rejected ? (
    <span className="fr-signoff">
      {signOffText("Rejected", report.rejected, fmtDate)}
      {duplicate && <> · the same failure as <Link to={reportLink(duplicate)}>{duplicate.label} {duplicate.title}</Link></>}
    </span>
  ) : report.status === "closed" && report.closed ? (
    <span className="fr-signoff td-ok">
      {signOffText("Closed", report.closed, fmtDate)}
      {report.closed.without_check && <span className="text-muted sm"> · {withoutCheckText(report.closed)}</span>}
    </span>
  )
    : report.status === "no_fault_found" && report.no_fault_found ? (
      <span className="fr-signoff">
        {signOffText("No fault found", report.no_fault_found, fmtDate)}
        {report.no_fault_found.tested_with && <span className="text-muted sm"> · tested with {report.no_fault_found.tested_with}</span>}
        <span className="text-muted sm"> · kept as a removal, not a failure</span>
      </span>
    ) : null;
  const fm = report.failure_mode;
  // What's yours to do comes first, not three screens down among everyone's.
  const ownActions = actions.filter((a) => a.status === "open" && isMe(a.owner, user, a.owner_uid));

  return (
    <Panel {...frame} busy={busy} ariaLabel={`Failure report ${report.label}`} where={p.name || ""}
           title={<><span className="fr-label">{report.label}</span> {report.title}</>} headingRef={heading}
           status={<span className={`td-pill st-${report.status}`}>{statusLabel(report.status)}</span>}
           sub={message && !message.card ? <Said message={message} /> : null}
           answer={signoff}
           more={more} moreLabel="More for this report"
           actions={editable ? (
             <>
               <Button variant="secondary" size="sm" onClick={() => setDialog({ what: "give" })}>Give to…</Button>
               <Button variant="secondary" size="sm" onClick={() => setDialog({ what: "edit" })}>Edit…</Button>
             </>
           ) : null}
           facts={[
             open && { key: "with", label: "With", value: given.value, bound: given.bound },
             { key: "when", label: "When", value: fmtDate(report.occurred_on), bound: `reported ${fmtDate(report.filed_on)}` },
             { key: "who", label: "Who found it", value: report.found_by || "Not said" },
             { key: "position", label: "Position", value: positionPath(p) || "—" },
             { key: "item", label: "Item", value: itemText(report.item) || "None", bound: itemText(report.item) ? null : "nothing was fitted at this position at the time" },
             report.fitted_since && { key: "since", label: "Fitted since", value: itemText({ ...report.fitted_since.item, exists: true }), bound: `from ${fmtDate(report.fitted_since.from)}` },
             { key: "mode", label: "Failure mode", value: fm ? fm.text : "Not known",
               bound: fm ? [fm.on && `analysed on ${fm.on.name}`, fm.ad_hoc && "not in the RCM"].filter(Boolean).join(" · ") || null : null },
             { key: "consequence", label: "Consequence", value: consequenceLabel(report.consequence) },
             report.duplicates?.length > 0 && { key: "also", label: "Also reported as", value: report.duplicates.map((d, i) => (
               <span key={d.id}>{i > 0 && ", "}<Link to={reportLink(d)}>{d.label} {d.title}</Link>{d.found_by ? ` (${d.found_by})` : ""}</span>)) },
           ].filter(Boolean)}>
      <Stepper report={report} onMove={move} busy={busy || !!viewOnly} />
      {viewOnly && <p className="text-muted">{viewOnly}</p>}
      {open && report.with?.note && (
        <Panel.Section className="fr-card" title={isMe(report.with.name, user, report.with.uid) ? "What you're asked" : `What ${report.with.name} is asked`} fold={false}>
          <p className="fr-pre m-0" data-testid="fr-asked">{report.with.note}</p>
        </Panel.Section>
      )}
      {editable && ownActions.length > 0 && (
        <Panel.Section className="fr-card" title={ownActions.length === 1 ? "Your action" : "Your actions"} fold={false}>
          <ul className="fr-links" data-testid="fr-own">
            {ownActions.map((a) => (
              <li key={a.id} className="cluster flex-nowrap items-baseline justify-between gap-3">
                <div className="fr-ref">
                  <span className="fr-pre">{a.what}</span>
                  {a.due && <div className={a.due < today ? "maint-overdue sm" : "text-muted sm"}>by {fmtDate(a.due)}</div>}
                </div>
                <Button variant="secondary" size="sm" disabled={busy} onClick={() => setDialog({ what: "done", action: a })}>Done…</Button>
              </li>
            ))}
          </ul>
        </Panel.Section>
      )}
      {report.to_look_at && (
        <Panel.Section className="fr-card">
          <p className="m-0"><strong>Something to look at.</strong> It isn't counted as a failure unless it's confirmed as one.</p>
          {editable && (
            <div className="actions justify-end">
              <Button variant="secondary" disabled={busy} onClick={() => run(() => confirmFailureReport(report.id), "It counts as a failure now.", { tree: true })}>It was a failure</Button>
            </div>
          )}
        </Panel.Section>
      )}
      {(report.description || lifeText) && (
        <Panel.Section className="fr-card">
          {report.description && <p className="fr-pre">{report.description}</p>}
          {lifeText && <p className="text-muted">{lifeText}</p>}
        </Panel.Section>
      )}

      <Fold id="notes" title="Notes" summary={notes.length ? `${notes.length}, the last by ${notes.at(-1).by || "somebody"}` : "None yet"}
            open={!isFolded("notes")} onToggle={toggle}>
        <Notes report={report} canAdd={!viewOnly} busy={busy} said={saidBy("notes")}
               onAdd={(text) => run(() => addFailureReportNote(report.id, text), "Note added.", { card: "notes" })} />
      </Fold>
      {(report.stops?.length > 0 || !viewOnly) && (
        <Fold id="stops" title="Asset stopped" summary={stopsSummary(report.stops)} open={!isFolded("stops")} onToggle={toggle}>
          <StopList of={{ report_id: report.id }} stops={report.stops || []} usual={p.id} editable={!viewOnly}
                    onEdit={(stop) => setDialog({ what: "stop", stop })} onChanged={load} />
          {!viewOnly && <div className="actions justify-end"><Button variant="secondary" onClick={() => setDialog({ what: "stop", stop: null })}>Add a stop</Button></div>}
        </Fold>
      )}
      <Fold id="investigation" title="Investigation" summary={invSummary} open={!isFolded("investigation")} onToggle={toggle}>
        <Investigation key={report.id} report={report} editable={editable} busy={busy} said={saidBy("investigation")}
                       next={editable && report.status === "reported" && inv ? () => move("investigating") : null}
                       onSave={(body) => run(() => saveFailureReportInvestigation(report.id, body), "Investigation saved.", { card: "investigation" })} />
      </Fold>
      <Fold id="links" title="Analyses" summary={links.length ? links.map((x) => x.title).join(", ") : "None attached"} open={!isFolded("links")} onToggle={toggle}>
        <Attached report={report} editable={editable} busy={busy} said={saidBy("links")} onAttach={() => setDialog({ what: "attach" })}
                  onDetach={(linkId) => run(() => detachFromFailureReport(report.id, linkId), "Taken off.", { card: "links" })} />
      </Fold>
      <Fold id="actions" title="Corrective actions" summary={actSummary} open={!isFolded("actions")} onToggle={toggle}>
        <Actions key={report.id} report={report} editable={editable} today={today} members={members} busy={busy} said={saidBy("actions")}
                 next={editable && ["reported", "investigating"].includes(report.status) && actions.length ? () => move("corrective_action") : null}
                 onAdd={(body) => run(() => addCorrectiveAction(report.id, body), "Action added.", { card: "actions" })}
                 onUpdate={(aid, body, text) => run(() => updateCorrectiveAction(report.id, aid, body), text, { card: "actions" })}
                 onDone={(action) => setDialog({ what: "done", action })} onEdit={(action) => setDialog({ what: "action", action })}
                 onRaise={(aid) => run(() => raiseActionWorkOrder(report.id, aid),
                   (view) => `Raised work order #${view.actions.find((x) => x.id === aid)?.work_order?.number ?? ""}, linked to this action.`, { card: "actions" })} />
        <ReportPlanChanges report={report} editable={editable} busy={busy} onSaved={(view, text) => run(async () => view, text)} />
      </Fold>
      <Fold id="verification" title="Verification" summary={verSummary} open={!isFolded("verification")} onToggle={toggle}>
        <Verification key={report.id} report={report} editable={editable} today={today} busy={busy} said={saidBy("verification")}
                      onPlan={() => setDialog({ what: "check" })}
                      onSave={(body) => run(() => verifyFailureReport(report.id, body), "Verification saved.", { card: "verification" })} />
      </Fold>
      {open && (
        <Fold id="close" title="Close" summary={closeSummary(report)} open={!isFolded("close")} onToggle={toggle}>
          {editable ? (
            <Ends key={report.id} report={report} user={user} today={today} busy={busy} onGive={() => setDialog({ what: "give" })}
                  onEnd={(body) => run(() => setFailureReportStatus(report.id, body), ENDED[body.status](report.label))} />
          ) : <p className="text-muted">{viewOnly}</p>}
        </Fold>
      )}

      {explorerCmms() && <MaintenancePhotos targetId={report.id} targetName={report.label} targetKind="FailureReport" photos={report.photos || []} onChanged={load}
                         related={[
                           p.id ? { id: p.id, kind: "Position", name: p.name } : null,
                           report.item?.id && report.item.exists !== false ? { id: report.item.id, kind: "Item", name: report.item.name } : null,
                         ].filter(Boolean)} />}

      <Panel.Section title="History" count={history.length || null} fold={false} className="fr-card">
        <ul className="fr-history">
          {(allHistory ? history : history.slice(0, HISTORY_ROWS)).map((h, i) => (
            <li key={i}><span className="text-muted sm">{fmtWhen(h.at)}{h.by ? ` · ${h.by}` : ""} · </span>{h.change}</li>
          ))}
        </ul>
        {!allHistory && history.length > HISTORY_ROWS && (
          <Button variant="link" size="sm" onClick={() => setAllHistory(true)}>Show all {history.length}</Button>
        )}
      </Panel.Section>

      {dialog?.what === "edit" && (
        <NewFailureReportModal positionId={p.id} positionName={positionPath(p)} today={today} report={report}
                               onMove={() => setDialog({ what: "move" })}
                               onClose={() => setDialog(null)} onDone={(view) => saved(view, "Saved.")} />
      )}
      {dialog?.what === "stop" && (
        <StopDialog of={{ report_id: report.id }} stop={dialog.stop} starts={report.stop_starts} onClose={() => setDialog(null)}
                    onDone={() => { setDialog(null); load(); }} />
      )}
      {dialog?.what === "give" && <GiveModal report={report} user={user} today={today} members={members} onClose={() => setDialog(null)} onDone={saved} />}
      {dialog?.what === "move" && (
        <MoveModal report={report} onClose={() => setDialog(null)} onDone={(view, text) => { saved(view, text); onStatusChanged?.(); }} />
      )}
      {dialog?.what === "attach" && <AttachModal report={report} onClose={() => setDialog(null)} onDone={(view, text) => saved(view, text, "links")} />}
      {dialog?.what === "check" && <CheckModal report={report} onClose={() => setDialog(null)} onDone={(view, text) => saved(view, text, "verification")} />}
      {dialog?.what === "done" && (
        <DoneModal report={report} action={dialog.action} today={today} onClose={() => setDialog(null)} onDone={(view, text) => saved(view, text, "actions")} />
      )}
      {dialog?.what === "action" && (
        <EditActionModal report={report} action={dialog.action} members={members} onClose={() => setDialog(null)} onDone={(view, text) => saved(view, text, "actions")} />
      )}
    </Panel>
  );
}
