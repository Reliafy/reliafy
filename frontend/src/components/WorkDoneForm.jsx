import { useState } from "react";
import { Link } from "react-router-dom";
import { Field, today } from "./MaintenanceParts.jsx";
import { closeBlocker, closePayload, unanswered } from "../packageLines.js";
import { defaultCloseKind, defaultFailed, subjectPath } from "../maintenanceSubjects.js";
import { DateInput } from "./ui/DateTimeInput.jsx";
import { TextArea } from "./ui/Controls.jsx";
import Panel from "./Panel.jsx";
import Callout from "./ui/Callout.jsx";
import CloseRestarts from "./CloseRestarts.jsx";
import WorkActions, { actionBodies, actionsBlocker } from "./WorkActions.jsx";
import ReportProblem from "./ReportProblem.jsx";
import { unansweredLines } from "../checklistAnswers.js";
import { NO_RESTARTS, closeRestarts } from "../restarts.js";
import AfterClosing from "./AfterClosing.jsx";
import { LegalClosing } from "./LegalParts.jsx";
import { NO_ANSWERS, againOf, askedOf, legalBlocker, legalBody } from "../legalWork.js";

// What was done, as a work order's close records it: each action (checked, replaced,
// repaired, inspected, other; a replacement's failure mode, the part and the new
// item), the day and notes: a work order's close (onSubmit closes it). Work
// management only: with it turned off (workManagement.js) nothing records work done.
// `wo`: the work order; `onFile`: a file or link was added to it from here.

export default function WorkDoneForm({
  wo, readings = [], onSubmit, onDone, heading = "Close it", submitLabel = "Close work order", busyLabel = "Closing…",
  back = true, onFile,
}) {
  const [on, setOn] = useState(today());
  const [notes, setNotes] = useState("");
  const [instead, setInstead] = useState([]); // tasks to count from the day they're done (AfterClosing.jsx)
  // A replacement can only be recorded at a position (an item's: where it's fitted now).
  const atPosition = wo.can_replace !== false;
  // Starts from what the work order most likely records (closes_as): a replacement only where its task replaces the item.
  // A work package's work order: its lines say what was done (a problem is recorded at its line's
  // position), so it starts with no action of its own.
  const lines = wo.package ? wo.lines || [] : null;
  // A breakdown (a corrective work order) starts at nothing: the person picks what was
  // done and, for a replacement, whether it failed (the Close button says what's missing).
  // Where each action is recorded: the work order's own position, or one inside it (the
  // seal inside the pump); the task's failure mode, when it's inside, is the starting point.
  const inside = lines ? [] : wo.inside_positions || [];
  const startWhere = wo.suggested_position_id || "";
  const [actions, setActions] = useState(lines ? [] : [{ kind: defaultCloseKind(wo), failed: defaultFailed(wo), where: startWhere }]);
  // Why Close can't be pressed yet, in words on the button: the package's lines, then each action.
  const [legal, setLegal] = useState(NO_ANSWERS); // who inspected the work a law requires, the result, the certificate
  const [alsoLegal, setAlsoLegal] = useState([]); // the ones a law requires, of those ticked under "This also did"
  const asked = askedOf(wo, alsoLegal);
  const again = againOf(wo);
  const answered = [...asked, ...again.filter((r) => legal.again.includes(r.task_id))];
  const blocker = (lines && closeBlocker(lines)) || actionsBlocker(wo, actions) || legalBlocker(answered, legal, on);
  const left = lines ? unanswered(lines) : [];
  const blank = unansweredLines(wo); // checklist lines that ask for more than a tick, still without an answer
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);
  const [restarts, setRestarts] = useState(NO_RESTARTS); // what's ticked under "This also did", and chosen for what it restarts

  const submit = async () => {
    setBusy(true);
    setError(null);
    try {
      onDone(await onSubmit({
        ...closePayload({ actions: actionBodies(wo, actions), on, notes, readings, lines, restarts: closeRestarts(restarts) }),
        ...(answered.length ? { legal: legalBody(answered, legal) } : {}),
        ...(instead.length + restarts.from_done.length ? { count_from_done: [...instead, ...restarts.from_done] } : {}),
      }));
    } catch (e) {
      setError(e.message);
      setBusy(false);
    }
  };

  return (
    <Panel.Section title={heading} headingLevel={2} page>
      {error && <Callout tone="danger">{error}</Callout>}
      {atPosition && !lines && (
        <p className="text-muted">
          Fitted now{wo.position && wo.subject?.kind !== "position" ? ` at ${wo.position.name}` : ""}:{" "}
          {wo.fitted ? <strong>{wo.fitted.item?.name}</strong> : "nothing"}
          {wo.fitted?.item?.serial && ` (${wo.fitted.item.serial})`}
        </p>
      )}
      <WorkActions wo={wo} actions={actions} onActions={setActions} startWhere={startWhere} />
      {/* The report opens over this form, so nothing typed here is lost. */}
      {!lines && wo.subject && (
        <p className="text-muted m-0">
          This records work on {wo.subject.name}{inside.length > 0 ? " and what's inside it" : ""}. Found something on another asset?{" "}
          <ReportProblem variant="link" className="quiet" />
        </p>
      )}
      <div className="rcm-form">
        <Field label="Done on"><DateInput value={on} onChange={(e) => { setOn(e.target.value); setInstead([]); }} /></Field>
        {readings.length > 0 && (
          <p className="text-muted">Closing also records {readings.length === 1 ? "the value" : `the ${readings.length} values`} filled in under Readings and settings.</p>
        )}
        <Field label="Closing notes" optional help="The notes above are kept."><TextArea rows={2} value={notes} onChange={(e) => setNotes(e.target.value)} /></Field>
      </div>
      <LegalClosing wo={wo} rows={asked} again={again} form={legal} onChange={setLegal} on={on} onFile={onFile} />
      <AfterClosing wo={wo} on={on} instead={instead} onInstead={setInstead} disabled={busy} />
      <CloseRestarts wo={wo} value={restarts} onChange={setRestarts} busy={busy} onTicked={setAlsoLegal}
                     body={closePayload({ actions: actionBodies(wo, actions.filter((a) => a.kind)), on, lines })} />
      <div className="maint-row">
        <button onClick={submit} disabled={busy || !!blocker}>
          {busy ? busyLabel : blocker || submitLabel}
        </button>
        {back && wo.subject && <Link to={subjectPath(wo.subject)} className="text-muted">Back to {wo.subject.name}</Link>}
      </div>
      {blank.length > 0 && (
        <p className="text-muted" role="status">No answer yet on the checklist: {blank.slice(0, 5).join("; ")}{blank.length > 5 ? ` and ${blank.length - 5} more` : ""}. You can still close it.</p>
      )}
      {left.length > 0 && (
        <p className="text-muted">Still to answer under Lines: {left.slice(0, 5).join("; ")}{left.length > 5 ? ` and ${left.length - 5} more` : ""}.</p>
      )}
    </Panel.Section>
  );
}
