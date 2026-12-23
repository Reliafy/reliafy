import { useEffect, useState } from "react";
import { createFailureReport, getMaintenancePosition, updateFailureReport } from "../api.js";
import { failureModeBody, failureModeReady } from "../maintenanceModes.js";
import { SHORT_TEXT, tooLong } from "../maintenanceText.js";
import { CONSEQUENCES, defaultFoundBy, itemOn, itemText } from "../failureReports.js";
import { positionPath } from "../reportHandover.js";
import { LONG_TEXT } from "./FailureReportForms.jsx";
import { useAuth } from "../AuthProvider.jsx";
import { FailureModePicker, Field } from "./MaintenanceParts.jsx";
import Button from "./ui/Button.jsx";
import FormModal from "./ui/FormModal.jsx";
import { DateInput } from "./ui/DateTimeInput.jsx";
import Loading from "./ui/Loading.jsx";
import { Radio, TextArea, TextInput } from "./ui/Controls.jsx";
import { InlineError } from "./ui/Callout.jsx";

// A new failure report at a position (the tree's row menu "Add failure
// report…", or the Failure reports tab's button), or the same fields on one
// already filed (Edit…). What happened, the detail, when, who found it, the
// item fitted there (shown: the server keeps a copy of it with the report),
// the consequence, and the failure mode: one of the position's, or words for
// a new one. `today` is the workspace's day (the tree's); `on` the day it happened, when that's
// known (a failure in the history nobody reported); `user` the person signed in, whose name is
// who found it unless changed.
const DESCRIPTION_HINT = "put the detail below";

export default function NewFailureReportModal({ positionId, positionName, today, on = null, report = null, onMove = null, onClose, onDone }) {
  const { user } = useAuth();
  const editing = !!report;
  const [title, setTitle] = useState(report?.title || "");
  const [description, setDescription] = useState(report?.description || "");
  const [occurredOn, setOccurredOn] = useState(report?.occurred_on || on || today || "");
  const [foundBy, setFoundBy] = useState(editing ? (report.found_by || "") : defaultFoundBy(user));
  const [consequence, setConsequence] = useState(report?.consequence || "");
  // Something noticed that may not be a failure (a rattle, a smell): a report all the same, counted as none.
  const [look, setLook] = useState(false);
  const [mode, setMode] = useState(report?.failure_mode?.id ? { choice: `id:${report.failure_mode.id}`, typed: "" } : { choice: "", typed: "" });
  // The position's failure modes and what's fitted there.
  const [position, setPosition] = useState(null);
  const [positionError, setPositionError] = useState(null);
  useEffect(() => {
    let live = true;
    getMaintenancePosition(positionId)
      .then((p) => live && setPosition(p))
      .catch((e) => live && setPositionError(e.message));
    return () => { live = false; };
  }, [positionId]);

  const modes = position?.failure_modes || [];
  const classModes = position?.class_failure_modes || [];
  const aboveModes = position?.failure_modes_above || [];
  const listed = (id) => modes.some((m) => m.id === id) || aboveModes.some((g) => g.modes.some((m) => m.id === id));
  // A mode the report names that the position no longer lists (an ad-hoc one): kept as a choice.
  const extraMode = editing && report.failure_mode && !listed(report.failure_mode.id)
    ? [{ id: report.failure_mode.id, text: report.failure_mode.text }] : [];
  const fitted = itemOn(position?.fitments, occurredOn);
  const itemLine = editing ? itemText(report.item) : fitted ? itemText({ ...fitted, exists: true }) : "";

  const canSubmit = !!title.trim() && !tooLong(title) && !!occurredOn && !tooLong(foundBy) && !tooLong(description, LONG_TEXT) && failureModeReady(mode);
  // What an edit changes ({} for nothing).
  const edits = () => {
    const modeBody = failureModeBody(mode);
    const changes = {};
    if (title.trim() !== (report.title || "")) changes.title = title.trim();
    if (description.trim() !== (report.description || "")) changes.description = description.trim();
    if (occurredOn !== (report.occurred_on || "")) changes.occurred_on = occurredOn;
    if (foundBy.trim() !== (report.found_by || "")) changes.found_by = foundBy.trim();
    if ((consequence || null) !== (report.consequence || null)) changes.consequence = consequence || null;
    const was = report.failure_mode?.id || null;
    if (modeBody.failure_mode_id !== was || modeBody.failure_mode_text) {
      if (modeBody.failure_mode_text) changes.failure_mode_text = modeBody.failure_mode_text;
      else changes.failure_mode_id = modeBody.failure_mode_id;
    }
    return changes;
  };
  const submit = async () => {
    if (!editing) {
      onDone(await createFailureReport({
        position_id: positionId, title: title.trim(), description: description.trim(), occurred_on: occurredOn,
        found_by: foundBy.trim(), consequence: consequence || null, ...failureModeBody(mode), ...(look ? { to_look_at: true } : {}),
      }));
      return;
    }
    const changes = edits();
    if (!Object.keys(changes).length) {
      onClose();
      return;
    }
    onDone(await updateFailureReport(report.id, changes));
  };

  return (
    <FormModal title={editing ? `Edit ${report.label}` : "New failure report"} submitLabel={editing ? "Save" : "Report it"}
               pendingLabel={editing ? "Saving…" : "Reporting…"} canSubmit={canSubmit} onClose={onClose} onSubmit={submit}>
      <p className="text-muted fr-modal-where">At <strong>{positionPath(position) || positionName || "this position"}</strong>
        {editing && onMove && !Object.keys(edits()).length && <>{" "}<Button variant="link" size="sm" onClick={onMove}>Move it to another position…</Button></>}
      </p>
      {!editing && (
        <Field label="What it is" as="fieldset">
          <div role="radiogroup" aria-label="What it is">
            <Radio name="fr-look" checked={!look} onChange={() => setLook(false)} label="A failure: it stopped doing its job" />
            <Radio name="fr-look" checked={look} onChange={() => setLook(true)} label="Something to look at: it may not be a failure, so it isn't counted as one" />
          </div>
        </Field>
      )}
      <Field label="What happened" text={title} max={SHORT_TEXT} hint={DESCRIPTION_HINT}>
        <TextInput autoFocus value={title} placeholder="e.g. Seal leaking at the drive end" onChange={(e) => setTitle(e.target.value)} />
      </Field>
      <Field label="Details" optional text={description} max={LONG_TEXT} help="What was seen, what was running, what was done at the time.">
        <TextArea rows={3} value={description} onChange={(e) => setDescription(e.target.value)} />
      </Field>
      <div className="fr-modal-row">
        <Field label="When">
          <DateInput value={occurredOn} max={today || undefined} onChange={(e) => setOccurredOn(e.target.value)} />
        </Field>
        <Field label="Who found it" text={foundBy} max={SHORT_TEXT}>
          <TextInput value={foundBy} placeholder="A name" onChange={(e) => setFoundBy(e.target.value)} />
        </Field>
      </div>
      <Field label="Item involved">
        <p className="fr-modal-item">
          {positionError ? <InlineError as="span">Couldn't read what's fitted: {positionError}</InlineError>
            : !position && !editing ? <Loading inline />
            : itemLine || <span className="text-muted">{occurredOn && occurredOn !== today ? "Nothing was fitted here that day." : "Nothing fitted at this position."} The report is kept at the position, with no item.</span>}
        </p>
      </Field>
      <fieldset className="fr-radios">
        <legend>Consequence</legend>
        {CONSEQUENCES.map((c) => (
          <Radio key={c.id || "none"} className="fr-radio" name="fr-consequence" value={c.id} checked={consequence === c.id}
                 onChange={() => setConsequence(c.id)} label={<span>{c.label}</span>} />
        ))}
      </fieldset>
      <Field label="Failure mode">
        {positionError && !editing ? <InlineError as="span">Couldn't read the position's failure modes.</InlineError>
          : <FailureModePicker modes={[...extraMode, ...modes]} aboveModes={aboveModes} classModes={classModes} value={mode} onChange={setMode} />}
      </Field>
    </FormModal>
  );
}
