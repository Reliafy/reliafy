import { useCallback, useEffect, useRef, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import {
  addCorrectiveAction, addFailureReportNote, confirmFailureReport, detachFromFailureReport, getFailureReport, raiseActionWorkOrder,
  saveFailureReportInvestigation, setFailureReportStatus, updateCorrectiveAction, verifyFailureReport,
} from "../api.js";
import {
  OPEN_STATUSES, fmtWhen, historyRows, isOpen, lifeDataText, reportLink, rootCauseLabel, signOffText, stageOf, statusLabel,
} from "../failureReports.js";
import { closeSummary, withoutCheckText } from "../reportEnds.js";
import { shortened } from "../changes.js";
import { conversation, isMe, keepRecorder, positionPath, shortPath, standing, whoDidWhat, withFact } from "../reportHandover.js";
import { useAuth } from "../AuthProvider.jsx";
import { useConfirm } from "./ConfirmProvider.jsx";
import MaintenancePhotos from "./MaintenancePhotos.jsx";
import { explorerCmms } from "../explorerTabs.js";
import { explorerPath } from "../assetTree.js";
import { fmtDate } from "./MaintenanceParts.jsx";
import { Actions, Attached, Investigation, Notes, ReportFacts, Said, Standing, Verification, WhoDidWhat } from "./FailureReportCards.jsx";
import Ends from "./FailureReportEnds.jsx";
import { StopDialog, StopList } from "./AssetStops.jsx";
import { stopsSummary } from "../assetStops.js";
import { AttachModal, CheckModal, DoneModal, DropModal, EditActionModal, GiveModal, MoveModal, useTeamMembers } from "./FailureReportForms.jsx";
import NewFailureReportModal from "./NewFailureReportModal.jsx";
import ReportPlanChanges from "./ReportPlanChanges.jsx";
import Button from "./ui/Button.jsx";
import { Select } from "./ui/Controls.jsx";
import Loading from "./ui/Loading.jsx";
import Panel from "./Panel.jsx";
import { panelMode } from "./panel.js";
import usePhone from "../usePhone.js";
import LoadFailed from "./LoadFailed.jsx";

// One failure report, in the Failure reports tab in place of the list. In order: who has it and the stage
// it's at (a drop-down moves it, or opens a closed one again, asked first); what you're asked and your own
// actions; where it stands, one step of the loop at a time (Standing: each opens its card); what happened, with
// the facts; then the loop's cards, the one for the stage it's at open: Investigation (what was found, the
// cause, the analyses behind it), Corrective actions (what, who, by when, done or dropped; what they change in the
// plan), Verification (did it work?), the notes and questions, the asset's stops, and Finish, its three ends in one
// card: closed (its sign-off), no fault found (kept as a removal) or rejected. The cards are in
// FailureReportCards.jsx and FailureReportEnds.jsx, the dialogs in FailureReportForms.jsx. Last, who did what and every
// change; then the photos.
// Every save shows a short message and the report as the server now has it;
// a refusal shows the server's words. `onStatusChanged`: the tree's roll-up
// counts open reports, so it's read again when a report opens or closes.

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

// The stage it's at, and the way to change it. One that has ended shows its stage as a status, so this
// is only the way to open it again.
function Stage({ report, onMove, busy }) {
  const open = isOpen(report.status);
  const value = open ? report.status : "";
  return (
    <Select className="fr-stage" size="compact" value={value} aria-label={open ? "Stage" : "Reopen at"} disabled={busy}
            onChange={(e) => e.target.value && e.target.value !== value && onMove(e.target.value)}>
      {!open && <option value="">Reopen at…</option>}
      {OPEN_STATUSES.map((s) => <option key={s} value={s}>{statusLabel(s)}</option>)}
    </Select>
  );
}

// The parts opened or folded on each report, while the app is open: back from an analysis attached to it, they
// were all as they started.
const FOLDED = new Map();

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
  // The dialog open: {what: "edit" | "give" | "attach" | "check" | "move" | "done" | "drop" | "action" | "stop", action?, stop?}.
  const [dialog, setDialog] = useState(null);
  const members = useTeamMembers();
  const navigate = useNavigate();
  const [folds, setFolds] = useState(() => FOLDED.get(id) || {});
  const heading = useRef(null);
  const phone = usePhone();

  const load = useCallback(() => {
    setError(null);
    return getFailureReport(id).then((r) => { setYou(r.you || ""); setReport(r); }).catch((e) => setError(e.message));
  }, [id]);
  useEffect(() => {
    setReport(null);
    setFolds(FOLDED.get(id) || {});
    setDialog(null);
    load();
  }, [load, id]);
  useEffect(() => { FOLDED.set(id, folds); }, [id, folds]);
  useEffect(() => {
    if (report && heading.current) heading.current.focus({ preventScroll: true });
  }, [report?.id]); // eslint-disable-line react-hooks/exhaustive-deps

  const say = (text, tone = "ok", card = null) => setMessage({ text, tone, card, at: Date.now() });
  useEffect(() => {
    if (!message || message.tone === "error") return undefined;
    const t = setTimeout(() => setMessage((m) => (m === message ? null : m)), Math.max(6000, message.text.length * 90));
    return () => clearTimeout(t);
  }, [message]);

  // Said in the head, whose button may be screens below it (closed, rejected) or gone (your own action): show the head.
  const showHead = () => requestAnimationFrame(() => heading.current?.scrollIntoView({ block: "center" }));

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
      setReport((was) => keepRecorder(was, view));
      say(typeof text === "function" ? text(view) : text, "ok", card);
      if (tree || view.status !== before) onStatusChanged?.();
      if (!card) showHead();
      return true;
    } catch (e) {
      say(failText(e), "error", card);
      return false;
    } finally {
      setBusy(false);
    }
  };
  // Work done at a stage moves the report on to it, never back: a cause recorded under "Reported"
  // read as though nobody had looked.
  const along = async (save, to) => {
    const view = await save();
    return isOpen(view.status) && OPEN_STATUSES.indexOf(view.status) < OPEN_STATUSES.indexOf(to) ? setFailureReportStatus(view.id, { status: to }) : view;
  };
  const movedTo = (text) => (view) => (view.status === report.status ? text : `${text} Now ${statusLabel(view.status).toLowerCase()}.`);
  // A dialog's own save (its error shows in it): the report as it now is, and what happened.
  const saved = (view, text, card = null) => {
    setDialog(null);
    setReport((was) => keepRecorder(was, view));
    say(text, "ok", card);
    if (!card) showHead();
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
  // What it's with somebody for is at the top of the page: not here a second time. Once they've done it, it's
  // with the notes.
  const asked = open && !report.with?.answered && report.with?.note;
  const talk = conversation(report).filter((n) => !(asked && n.to === report.with.name && n.text === report.with.note));
  const byDefault = (key) => key === stageCard || (key === "notes" && talk.length > 0) || (key === "close" && (report.to_look_at || stage === "verifying")) || (key === "history" && !open);
  const isFolded = (key) => !(folds[key] ?? byDefault(key));
  const toggle = (key) => setFolds((f) => ({ ...f, [key]: isFolded(key) }));
  // From where it stands to that card: open, and in view.
  const goTo = (key) => {
    setFolds((f) => ({ ...f, [key]: true }));
    requestAnimationFrame(() => document.getElementById(`fr-${key}`)?.scrollIntoView({ block: "start" }));
  };
  const steps = standing(report, today, fmtDate);
  // Just filed, read on a phone: the row of steps is mostly "Not recorded", and what happened was below it.
  const whatFirst = phone && report.status === "reported";
  const said = Object.fromEntries(steps.map((x) => [x.key, [x.value, x.bound].filter(Boolean).join(" · ")]));
  const actions = report.actions || [];
  const inv = report.investigation;
  const links = report.links || [];
  const invSummary = [inv ? [rootCauseLabel(inv.root_cause_category), inv.root_cause].filter(Boolean).join(": ") || "Recorded" : "Not recorded",
    links.length && `${links.length} ${links.length === 1 ? "analysis" : "analyses"} attached`].filter(Boolean).join(" · ");
  const p = report.position || {};
  // (One to look at says it isn't counted on its own card.)
  const lifeText = report.to_look_at ? "" : lifeDataText(report.life_data, fmtDate);
  const given = withFact(report.with, user, fmtDate, today);
  const duplicate = report.rejected?.duplicate_report;
  const history = historyRows(report.history, fmtDate, report.actions);
  const last = history[0];
  const did = whoDidWhat(report, today).filter((r) => r.on).at(-1);
  const more = [
    { id: "print", label: "Print or save as PDF…", onSelect: () => navigate(`/asset-register/failure-reports/${report.id}/print`) },
    editable && { id: "move", label: "Move to another position…", onSelect: () => setDialog({ what: "move" }) },
  ].filter(Boolean);

  const signoff = report.status === "rejected" && report.rejected ? (
    <span className="fr-signoff">
      {signOffText("Rejected", report.rejected, fmtDate)}
      {duplicate && <> · the same failure as <Link to={reportLink(duplicate)} state={{ treeDetail: duplicate.position_id }}>{duplicate.label} {duplicate.title}</Link></>}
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
  // What's yours to do comes first, not three screens down among everyone's: before what somebody else is asked.
  const ownActions = actions.filter((a) => a.status === "open" && isMe(a.owner, user, a.owner_uid));
  const askedMe = isMe(report.with?.name, user, report.with?.uid);
  const askedCard = asked && (
    <Panel.Section className="fr-card" title={askedMe ? "What you're asked" : `What ${report.with.name} is asked`} fold={false}>
      <p className="fr-pre m-0" data-testid="fr-asked">{report.with.note}</p>
    </Panel.Section>
  );
  // The stage the actions bring it to: written, then all done (or dropped).
  const allDone = actions.some((a) => a.status === "done") && !actions.some((a) => a.status === "open");
  const next = allDone ? "verifying" : actions.length ? "corrective_action" : null;
  const nextStage = next && OPEN_STATUSES.indexOf(stage) < OPEN_STATUSES.indexOf(next) ? { name: statusLabel(next).toLowerCase(), go: () => move(next) } : null;

  return (
    <Panel {...frame} busy={busy} ariaLabel={`Failure report ${report.label}`} where={positionPath(p)}
           title={<><span className="fr-label">{report.label}</span> {report.title}</>} headingRef={heading}
           status={open && !viewOnly ? null : <span className={`td-pill st-${report.status}`}>{statusLabel(report.status)}</span>}
           sub={message && !message.card ? <Said message={message} /> : null}
           answer={signoff || (report.with?.name ? <>With <strong>{given.value}</strong>{given.bound ? ` · ${given.bound}` : ""}</> : "With nobody yet")}
           more={more} moreLabel="More for this report"
           actions={viewOnly ? null : (
             <>
               <Stage report={report} onMove={move} busy={busy} />
               {open && <Button variant="secondary" size="sm" onClick={() => setDialog({ what: "give" })}>Give to…</Button>}
               {open && <Button variant="secondary" size="sm" onClick={() => setDialog({ what: "edit" })}>Edit…</Button>}
             </>
           )}>
      {viewOnly && <p className="text-muted">{viewOnly}</p>}
      {askedMe && askedCard}
      {editable && ownActions.length > 0 && (
        <Panel.Section className="fr-card" title={ownActions.length === 1 ? "Your action" : "Your actions"} fold={false}>
          <ul className="fr-links" data-testid="fr-own">
            {ownActions.map((a) => (
              <li key={a.id} className="cluster flex-nowrap items-baseline justify-between gap-3">
                <div className="fr-ref">
                  <span className="fr-pre">{a.what}</span>
                  {a.due && <div className={a.due < today ? "maint-overdue sm" : "text-muted sm"}>by {fmtDate(a.due)}</div>}
                </div>
                <Button variant="secondary" size="sm" disabled={busy} onClick={() => setDialog({ what: "done", action: a, own: true })}>Done…</Button>
              </li>
            ))}
          </ul>
        </Panel.Section>
      )}
      {!askedMe && askedCard}
      {report.to_look_at ? (
        <Panel.Section className="fr-card">
          <p className="m-0"><strong>Something to look at.</strong> {open ? "It isn't counted as a failure unless it's confirmed as one." : "It isn't counted as a failure."}</p>
          {editable && (
            <div className="actions justify-end">
              <Button variant="secondary" disabled={busy} onClick={() => run(() => confirmFailureReport(report.id), "It counts as a failure now.", { tree: true })}>It was a failure</Button>
            </div>
          )}
        </Panel.Section>
      ) : !whatFirst && <Standing steps={steps} onGo={goTo} />}
      <Panel.Section className="fr-card" title="What happened" fold={false}>
        {report.description && <p className="fr-pre m-0">{report.description}</p>}
        <ReportFacts report={report} />
        {lifeText && <p className="text-muted sm m-0">{lifeText}</p>}
        {/* A changed part is recorded on the part's own page, and nothing here said so. */}
        {editable && !report.to_look_at && !report.fitted_since && p.id && report.item && (
          <p className="text-muted sm m-0">
            Changed it? Record that with Replace… on <Link to={explorerPath("positions", { sel: p.id })} state={{ treeDetail: p.id }}>{shortPath(p)}</Link>.
          </p>
        )}
      </Panel.Section>
      {whatFirst && <Standing steps={steps} onGo={goTo} />}

      <div className="fr-loop">
        {/* First, not last: who has done what so far is what each new person reads before they add to it. */}
        {!report.to_look_at && (
          <Fold id="history" title="Who did what, and when" summary={did ? [`${did.step} ${did.who}`, fmtDate(did.on)].join(", ") : ""}
                open={!isFolded("history")} onToggle={toggle}>
            <WhoDidWhat report={report} today={today} />
          </Fold>
        )}
        <Fold id="notes" title="Notes and questions" summary={talk.length ? `${talk.length}, the last by ${talk.at(-1).by || "somebody"}` : "None yet"}
              open={!isFolded("notes")} onToggle={toggle}>
          <Notes notes={talk} canAdd={!viewOnly} busy={busy} said={saidBy("notes")}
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
                         onSave={(body) => run(() => along(() => saveFailureReportInvestigation(report.id, body), "investigating"), movedTo("Investigation saved."), { card: "investigation" })} />
          <Attached report={report} editable={editable} busy={busy} said={saidBy("links")} onAttach={() => setDialog({ what: "attach" })}
                    onDetach={(linkId) => run(() => detachFromFailureReport(report.id, linkId), "Taken off.", { card: "links" })} />
        </Fold>
        <Fold id="actions" title="Corrective actions" summary={said.actions} open={!isFolded("actions")} onToggle={toggle}>
          <Actions key={report.id} report={report} editable={editable} today={today} members={members} busy={busy} said={saidBy("actions")}
                   next={editable ? nextStage : null}
                   onAdd={(body) => run(() => along(() => addCorrectiveAction(report.id, body), "corrective_action"), movedTo("Action added."), { card: "actions" })}
                   onUpdate={(aid, body, text) => run(() => updateCorrectiveAction(report.id, aid, body), text, { card: "actions" })}
                   onDone={(action) => setDialog({ what: "done", action })} onDrop={(action) => setDialog({ what: "drop", action })} onEdit={(action) => setDialog({ what: "action", action })}
                   onRaise={(aid) => run(() => raiseActionWorkOrder(report.id, aid),
                     (view) => `Raised work order #${view.actions.find((x) => x.id === aid)?.work_order?.number ?? ""}, linked to this action.`, { card: "actions" })} />
          {/* A change proposed is a corrective action too, so it moves the report on as one does. */}
          <ReportPlanChanges report={report} editable={editable} busy={busy}
                             onSaved={(view, text, added) => (added ? run(() => along(async () => view, "corrective_action"), movedTo(text)) : run(async () => view, text))} />
        </Fold>
        <Fold id="verification" title="Verification" summary={said.verification} open={!isFolded("verification")} onToggle={toggle}>
          <Verification key={report.id} report={report} editable={editable} today={today} busy={busy} said={saidBy("verification")}
                        onPlan={() => setDialog({ what: "check" })}
                        onSave={(body) => run(() => verifyFailureReport(report.id, body), "Verification saved.", { card: "verification" })} />
        </Fold>
        {editable && (
          <Fold id="close" title="Finish" summary={closeSummary(report)} open={!isFolded("close")} onToggle={toggle}>
            <Ends key={report.status} report={report} user={user} today={today} busy={busy} onGive={() => setDialog({ what: "give" })}
                  onEnd={(body) => run(() => setFailureReportStatus(report.id, body), ENDED[body.status](report.label))} />
          </Fold>
        )}
        <Fold id="changes" title="Every change" summary={last ? `${history.length} ${history.length === 1 ? "change" : "changes"}, the last by ${last.by || "somebody"}, ${fmtWhen(last.at)}` : "None yet"}
              open={!isFolded("changes")} onToggle={toggle}>
          <ul className="fr-history">
            {history.map((h, i) => (
              <li key={i}><span className="text-muted sm">{fmtWhen(h.at)}{h.by ? ` · ${h.by}` : ""} · </span>{h.change}</li>
            ))}
          </ul>
        </Fold>
      </div>

      {explorerCmms() && <MaintenancePhotos targetId={report.id} targetName={report.label} targetKind="FailureReport" photos={report.photos || []} onChanged={load}
                         related={[
                           p.id ? { id: p.id, kind: "Position", name: p.name } : null,
                           report.item?.id && report.item.exists !== false ? { id: report.item.id, kind: "Item", name: report.item.name } : null,
                         ].filter(Boolean)} />}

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
        <DoneModal report={report} action={dialog.action} today={today} onClose={() => setDialog(null)} onDone={(view, text, note) => saved(view, dialog.own && note ? text.replace(/\.$/, `: “${shortened(note, 160)}”`) : text, dialog.own ? null : "actions")} />
      )}
      {dialog?.what === "drop" && (
        <DropModal report={report} action={dialog.action} onClose={() => setDialog(null)} onDone={(view, text) => saved(view, text, "actions")} />
      )}
      {dialog?.what === "action" && (
        <EditActionModal report={report} action={dialog.action} members={members} onClose={() => setDialog(null)} onDone={(view, text) => saved(view, text, "actions")} />
      )}
    </Panel>
  );
}
