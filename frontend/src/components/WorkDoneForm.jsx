import { useState } from "react";
import { Link } from "react-router-dom";
import { FailureModePicker, Field, today } from "./MaintenanceParts.jsx";
import { failureModeBody, failureModeReady } from "../maintenanceModes.js";
import { closeBlocker, closePayload, unanswered } from "../packageLines.js";
import { partChoices, stockText } from "../maintenanceSpares.js";
import {
  actionKinds, closeActionKind, closeTarget, defaultCloseKind, defaultFailed, foundFailedText, newItemBody,
  replaceReason, replaceRecordText, subjectPath, causeAsked, closeActionBlocker,
} from "../maintenanceSubjects.js";
import { DateInput } from "./ui/DateTimeInput.jsx";
import { Select, TextArea, TextInput } from "./ui/Controls.jsx";
import Panel from "./Panel.jsx";
import Callout from "./ui/Callout.jsx";
import CloseRestarts from "./CloseRestarts.jsx";
import CauseField from "./CauseField.jsx";
import ReportProblem from "./ReportProblem.jsx";
import { unansweredLines } from "../checklistAnswers.js";
import { NO_RESTARTS, closeRestarts } from "../restarts.js";
import AfterClosing from "./AfterClosing.jsx";

import Card from "./ui/Card.jsx";
// What was done, as a work order's close records it: each action (checked, replaced,
// repaired, inspected, other; a replacement's failure mode, the part and the new
// item), the day and notes: a work order's close (onSubmit closes it). Work
// management only: with it turned off (workManagement.js) nothing records work done.
// `wo`: the work order.

export const KINDS = [
  // A check that found nothing to do: sent as an inspection that found it OK.
  { id: "checked", label: "Checked, nothing done" },
  { id: "replace", label: "Replaced it" },
  { id: "repair", label: "Repaired it" },
  { id: "inspect", label: "Inspected it" },
  { id: "other", label: "Other work" },
];

// The failure mode a picker's value names, in words ("" when none).
function modeName(target, mode) {
  const choice = mode?.choice || "";
  if (choice.startsWith("id:")) return (target.failure_modes || []).find((m) => m.id === choice.slice(3))?.text || "";
  if (choice.startsWith("text:")) return choice.slice(5);
  return choice === "new" ? (mode.typed || "").trim() : "";
}

export default function WorkDoneForm({
  wo, readings = [], onSubmit, onDone, heading = "Close it", submitLabel = "Close work order", busyLabel = "Closing…",
  back = true,
}) {
  const [on, setOn] = useState(today());
  const [notes, setNotes] = useState("");
  const [instead, setInstead] = useState([]); // tasks to count from the day they're done (AfterClosing.jsx)
  const kinds = actionKinds(KINDS, wo);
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
  const blocker = (lines && closeBlocker(lines))
    || actions.map((a) => closeActionBlocker(a, {
      atPosition, modeReady: a.kind === "checked" || a.kind === "other" || (a.kind === "replace" && !a.failed) || failureModeReady(a.mode),
    })).find(Boolean) || "";
  const left = lines ? unanswered(lines) : [];
  const blank = unansweredLines(wo); // checklist lines that ask for more than a tick, still without an answer
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);
  const [restarts, setRestarts] = useState(NO_RESTARTS); // what's ticked under "This also did", and chosen for what it restarts

  const update = (i, patch) => setActions((as) => as.map((a, j) => (j === i ? { ...a, ...patch } : a)));
  // The parts the action's position lists, replacement first: what a replacement is picked from.
  const listedAt = (a) => partChoices(closeTarget(wo, a.where).suggested_parts).listed;
  const pickPart = (i, id) => {
    const pt = listedAt(actions[i]).find((x) => x.id === id);
    update(i, { part_id: id, from: pt ? mostStock(pt) : "" });
  };
  const removeAt = (i) => setActions((as) => as.filter((_, j) => j !== i));

  // The actions as sent: the same for the close and for the preview of what it moves.
  const actionBodies = (list) => list.map((a) => ({
    ...(a.kind === "other" || a.kind === "checked" || (a.kind === "replace" && !a.failed) ? {} : failureModeBody(a.mode)),
    ...(a.kind === "replace" ? { reason: replaceReason(a) } : {}),
    finding: a.kind === "inspect" ? a.finding || null : null,
    ...closeActionKind(a.kind),
    ...(a.cause && causeAsked(a) ? { cause: a.cause } : {}),
    notes: a.notes || "",
    new_item: newItemBody(a, closeTarget(wo, a.where).fitted),
    ...(a.where ? { position_id: a.where } : {}),
    ...(a.kind === "replace" && a.part_id ? { part_id: a.part_id, from_location_id: a.from || null } : {}),
  }));
  const submit = async () => {
    setBusy(true);
    setError(null);
    try {
      onDone(await onSubmit({
        ...closePayload({ actions: actionBodies(actions), on, notes, readings, lines, restarts: closeRestarts(restarts) }),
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
      {actions.map((a, i) => {
        const target = closeTarget(wo, a.where);
        const listed = listedAt(a);
        return (
        <Card size="inner" pad="sm" key={i} className="maint-action">
          <div className="rcm-form">
            {inside.length > 0 && (
              <Field label="On">
                <Select value={a.where || ""} onChange={(e) => update(i, { where: e.target.value, mode: null, part_id: "", from: "" })}>
                  <option value="">{wo.position?.name || wo.subject?.name} (this work order's)</option>
                  <optgroup label="Inside it">
                    {inside.map((p) => (
                      <option key={p.id} value={p.id}>{p.label}{p.fitted?.item ? `: ${p.fitted.item.name}${p.fitted.item.serial ? ` (${p.fitted.item.serial})` : ""}` : ""}</option>
                    ))}
                  </optgroup>
                </Select>
              </Field>
            )}
            <Field label="What was done">
              <Select value={a.kind} onChange={(e) => update(i, { kind: e.target.value })}>
                {!a.kind && <option value="">Choose…</option>}
                {kinds.map((k) => <option key={k.id} value={k.id}>{k.label}</option>)}
              </Select>
            </Field>
            {a.kind === "inspect" && (
              <Field label="Finding">
                <Select value={a.finding || ""} onChange={(e) => update(i, { finding: e.target.value })}>
                  <option value="">Choose…</option>
                  <option value="ok">OK</option>
                  <option value="degraded">Degraded</option>
                  <option value="found_failed">Found failed</option>
                </Select>
              </Field>
            )}
            {a.kind === "replace" && atPosition && (
              <Field label="Did it fail?">
                <Select value={a.failed == null ? "" : a.failed ? "yes" : "no"} onChange={(e) => update(i, { failed: e.target.value === "yes" })}>
                  {a.failed == null && <option value="">Choose…</option>}
                  <option value="yes">Yes, it failed</option>
                  <option value="no">No, a planned replacement</option>
                </Select>
              </Field>
            )}
            {a.kind && a.kind !== "other" && a.kind !== "checked" && atPosition && (a.kind !== "replace" || a.failed) && (
              <Field label={a.kind === "replace" ? "Which way did it fail?" : "Failure mode"} optional={a.kind !== "replace"}>
                <FailureModePicker modes={target.failure_modes} classModes={target.class_failure_modes} value={a.mode}
                                   onChange={(mode) => update(i, { mode })}
                                   noneLabel={a.kind === "replace" ? "Not known" : "None"} />
              </Field>
            )}
            {atPosition && causeAsked(a) && <CauseField value={a.cause} onChange={(cause) => update(i, { cause })} />}
            {a.kind === "replace" && listed.length > 0 && (
              <>
                <Field label="Part fitted (from the parts list)">
                  <Select value={a.part_id || ""} onChange={(e) => pickPart(i, e.target.value)}>
                    <option value="">Not from the parts list</option>
                    {listed.map((pt) => <option key={pt.id} value={pt.id}>{partLabel(pt)}</option>)}
                  </Select>
                </Field>
                {a.part_id && (
                  <Field label="Take it from stock at">
                    <StockPicker part={listed.find((x) => x.id === a.part_id)} value={a.from || ""}
                                 onChange={(from) => update(i, { from })} />
                  </Field>
                )}
              </>
            )}
            {a.kind === "replace" && (
              <>
                <Field label="New item" optional={!!(a.part_id || target.fitted)}
                       help={a.part_id || target.fitted ? "Left empty, it's named after the part or what it replaces." : null}>
                  <TextInput value={a.new_name || ""}
                         placeholder={listed.find((x) => x.id === a.part_id)?.name || target.fitted?.item?.name || "e.g. Rheem 315 L"}
                         onChange={(e) => update(i, { new_name: e.target.value })} />
                </Field>
                <Field label="New item's serial" optional>
                  <TextInput value={a.new_serial || ""} onChange={(e) => update(i, { new_serial: e.target.value })} />
                </Field>
              </>
            )}
            <Field label="Notes" optional>
              <TextInput value={a.notes || ""} onChange={(e) => update(i, { notes: e.target.value })} />
            </Field>
          </div>
          {a.kind === "replace" && atPosition && (
            <p className="text-muted" role="status">{replaceRecordText(a, target, modeName(target, a.mode))}</p>
          )}
          {a.kind === "inspect" && a.finding === "found_failed" && atPosition && (
            <p className="text-muted" role="status">{foundFailedText(target)}</p>
          )}
          {actions.length > 1 && <button className="secondary" onClick={() => removeAt(i)}>Remove this action</button>}
        </Card>
        );
      })}
      <div className="maint-row">
        <button className="secondary" onClick={() => setActions((as) => [...as, { kind: "", failed: defaultFailed(wo), where: as[as.length - 1]?.where || startWhere }])}>{actions.length ? "Add another action" : "Add an action"}</button>
      </div>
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
      <AfterClosing wo={wo} on={on} instead={instead} onInstead={setInstead} disabled={busy} />
      <CloseRestarts wo={wo} value={restarts} onChange={setRestarts} busy={busy}
                     body={closePayload({ actions: actionBodies(actions.filter((a) => a.kind)), on, lines })} />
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

export function partLabel(pt) {
  return `${pt.part_number}: ${pt.name}${pt.note ? `, ${pt.note}` : ""} · ${stockText(pt)}`;
}

// The store holding the most of a part, if any: where a part is taken from by default.
export function mostStock(pt) {
  const best = [...(pt.stock || [])].sort((a, b) => b.quantity - a.quantity)[0];
  return best && best.quantity > 0 ? best.location.id : "";
}

// Where to take a part from: the stores holding it (with how many), then any other
// location; or leave stock as it is.
export function StockPicker({ part, places = [], value, onChange }) {
  const held = (part?.stock || []).filter((s) => s.quantity > 0);
  const heldIds = new Set(held.map((s) => s.location.id));
  return (
    <Select value={value} onChange={(e) => onChange(e.target.value)}>
      <option value="">Don't change stock</option>
      {held.map((s) => <option key={s.location.id} value={s.location.id}>{s.location.name} ({s.quantity} there)</option>)}
      {places.filter((l) => !heldIds.has(l.id)).map((l) => <option key={l.id} value={l.id}>{l.name} (none there)</option>)}
    </Select>
  );
}
