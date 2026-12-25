import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { addFailureReportNote, createFailureReport, getMaintenancePosition, giveFailureReport, listFailureReports, updateFailureReport } from "../api.js";
import { failureModeBody, failureModeMissing } from "../maintenanceModes.js";
import { SHORT_TEXT, lengthMissing } from "../maintenanceText.js";
import { CONSEQUENCES, defaultFoundBy, itemOn, itemText, reportLink } from "../failureReports.js";
import { openNear, positionPath } from "../reportHandover.js";
import { LONG_TEXT, PersonField, useTeamMembers } from "./FailureReportForms.jsx";
import { useAuth } from "../AuthProvider.jsx";
import { FailureModePicker, Field, PositionPicker, fmtDate } from "./MaintenanceParts.jsx";
import Button from "./ui/Button.jsx";
import FormModal from "./ui/FormModal.jsx";
import { DateInput } from "./ui/DateTimeInput.jsx";
import Loading from "./ui/Loading.jsx";
import { Checkbox, Radio, Select, TextArea, TextInput } from "./ui/Controls.jsx";
import Callout, { InlineError } from "./ui/Callout.jsx";

// A new failure report at a position (the tree's row menu "Add failure
// report…", or the Failure reports tab's button), or the same fields on one
// already filed (Edit…). What happened, the detail, when, who found it, the
// item fitted there (shown: the server keeps a copy of it with the report),
// the consequence, and the failure mode: one of the position's, or words for
// a new one. `today` is the workspace's day (the tree's); `known` what's
// recorded already of a failure in the history nobody reported ({on, failure_mode, failure_mode_id, by}): the form
// starts from it, and names the item that was there that day. `user` the person signed in, whose name is
// who found it unless changed; `inside` the positions here and inside it ({id, name, path}), so the
// part that failed can be named without starting again from its row. What's already open on it, on what
// it's in and on what's inside it is named first: the same failure is often half reported already, and what's
// written here can go on that report instead, as a dated note under the writer's name.
const DESCRIPTION_HINT = "put the detail below";

export default function NewFailureReportModal({ positionId, positionName, today, known = null, report = null, inside = [], onMove = null, onClose, onDone }) {
  const { user } = useAuth();
  const editing = !!report;
  const [title, setTitle] = useState(report?.title || "");
  const [description, setDescription] = useState(report?.description || "");
  const [occurredOn, setOccurredOn] = useState(report?.occurred_on || known?.on || today || "");
  const [foundBy, setFoundBy] = useState(editing ? (report.found_by || "") : known?.by || defaultFoundBy(user));
  const [consequence, setConsequence] = useState(report?.consequence || "");
  // Something noticed that may not be a failure (a rattle, a smell): a report all the same, counted as none.
  const [look, setLook] = useState(false);
  const [mode, setMode] = useState(() => { const id = report?.failure_mode?.id || known?.failure_mode_id; return { choice: id ? `id:${id}` : "", typed: "" }; });
  const [at, setAt] = useState(positionId);
  const members = useTeamMembers();
  const [to, setTo] = useState({ name: "", uid: null });
  const [ask, setAsk] = useState("");
  // The position's failure modes and what's fitted there.
  const [position, setPosition] = useState(null);
  const [positionError, setPositionError] = useState(null);
  useEffect(() => {
    let live = true;
    setPosition(null);
    setPositionError(null);
    getMaintenancePosition(at)
      .then((p) => live && setPosition(p))
      .catch((e) => live && setPositionError(e.message));
    return () => { live = false; };
  }, [at]);
  const pickAt = (id) => { setAt(id || positionId); setMode({ choice: "", typed: "" }); };
  // The open reports in the asset it's in, once; which of them are near follows the position picked.
  const [open, setOpen] = useState([]);
  const top = position ? position.path?.[0]?.id || position.id : null;
  useEffect(() => {
    if (editing || !top) return undefined;
    let live = true;
    listFailureReports({ position_id: top, status: "open", limit: 200 }).then((d) => live && setOpen(d.reports || [])).catch(() => {}); // the form works without it
    return () => { live = false; };
  }, [editing, top]);
  const near = openNear(open, position, inside);
  const [sameAs, setSameAs] = useState(null);
  const into = near.find((r) => r.id === sameAs) || null;

  const modes = position?.failure_modes || [];
  const classModes = position?.class_failure_modes || [];
  const aboveModes = position?.failure_modes_above || [];
  const listed = (id) => modes.some((m) => m.id === id) || aboveModes.some((g) => g.modes.some((m) => m.id === id));
  // A mode the report names that the position no longer lists (an ad-hoc one): kept as a choice.
  const named = editing ? report.failure_mode : known?.failure_mode_id && at === positionId ? { id: known.failure_mode_id, text: known.failure_mode } : null;
  const extraMode = named && !listed(named.id) ? [{ id: named.id, text: named.text }] : [];
  const fitted = itemOn(position?.fitments, occurredOn);
  const itemLine = editing ? itemText(report.item) : fitted ? itemText({ ...fitted, exists: true }) : "";

  const seen = [title.trim(), description.trim()].filter(Boolean).join("\n");
  const missing = into
    ? (seen ? null : `Say what you saw, to add it to ${into.label}.`) || lengthMissing(title, "what happened") || lengthMissing(seen, "the details", LONG_TEXT)
    : (title.trim() ? null : "Say what happened.") || lengthMissing(title, "what happened") || lengthMissing(description, "the details", LONG_TEXT)
      || (occurredOn ? null : "Say the day it happened.") || lengthMissing(foundBy, "who found it") || failureModeMissing(mode)
      || lengthMissing(to.name, "who it goes to") || lengthMissing(ask, "what you're asking", LONG_TEXT);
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
    if (into) return onDone(await addFailureReportNote(into.id, seen), `Added to ${into.label}, as a note.`, into.position?.id);
    if (!editing) {
      const view = await createFailureReport({
        position_id: at, title: title.trim(), description: description.trim(), occurred_on: occurredOn,
        found_by: foundBy.trim(), consequence: consequence || null, ...failureModeBody(mode), ...(look ? { to_look_at: true } : {}),
      });
      const name = to.name.trim();
      if (!name) return onDone(view);
      // Filed already: a hand-over that fails is said on the report, not as a form that never saved.
      const given = await giveFailureReport(view.id, { to: name, to_uid: to.uid, note: ask.trim() }).catch(() => null);
      onDone(given || view, given ? `Reported ${view.label} and gave it to ${name}.` : `Reported ${view.label}, but it couldn't be given to ${name}: use Give to… on it.`);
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
    <FormModal title={editing ? `Edit ${report.label}` : "New failure report"} submitLabel={editing ? "Save" : into ? `Add to ${into.label}` : "Report it"}
               pendingLabel={editing || into ? "Saving…" : "Reporting…"} canSubmit={!missing} missing={missing} onClose={onClose} onSubmit={submit}>
      <p className="text-muted fr-modal-where">At <strong>{positionPath(position) || positionName || "this position"}</strong>
        {editing && onMove && !Object.keys(edits()).length && <>{" "}<Button variant="link" size="sm" onClick={onMove}>Move it to another position…</Button></>}
      </p>
      {!editing && inside.length > 1 && (
        <Field label="Which part">
          <PositionPicker positions={inside.map((p) => (p.id === positionId ? { ...p, name: `${p.name} (the whole item)`, path: [] } : p))}
                          value={at} onChange={pickAt} emptyLabel={null} aria-label="Which part" />
        </Field>
      )}
      {near.length > 0 && (
        <Callout tone="info">
          Already open here: {near.slice(0, 3).map((r, i) => (
            <span key={r.id}>{i > 0 && "; "}<Link to={reportLink({ id: r.id, position_id: r.position?.id })} state={{ treeDetail: r.position?.id }} onClick={onClose}>{r.label} {r.title}</Link> ({fmtDate(r.occurred_on)}{r.position?.name ? `, ${r.position.name}` : ""})</span>
          ))}{near.length > 3 ? ` and ${near.length - 3} more` : ""}.
          {near.slice(0, 3).map((r) => (
            <Checkbox key={r.id} label={`The same failure as ${r.label}: add what I write here to it, as a note`} checked={into?.id === r.id}
                      onChange={(e) => setSameAs(e.target.checked ? r.id : null)} />
          ))}
        </Callout>
      )}
      {!editing && !into && (
        <Field label="What it is" as="fieldset">
          <div role="radiogroup" aria-label="What it is">
            <Radio name="fr-look" checked={!look} onChange={() => setLook(false)} label="A failure: it stopped doing its job" />
            <Radio name="fr-look" checked={look} onChange={() => setLook(true)} label="Something to look at: it may not be a failure, so it isn't counted as one" />
          </div>
        </Field>
      )}
      <Field label="What happened" text={title} max={SHORT_TEXT} hint={DESCRIPTION_HINT}>
        <TextInput autoFocus value={title} placeholder="e.g. Fan belt snapped" onChange={(e) => setTitle(e.target.value)} />
      </Field>
      <Field label="Details" optional text={description} max={LONG_TEXT} help="What was seen, what was running, what was done at the time.">
        <TextArea rows={3} value={description} onChange={(e) => setDescription(e.target.value)} />
      </Field>
      {!into && <>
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
      <Field label="Consequence">
        <Select value={consequence} onChange={(e) => setConsequence(e.target.value)}>
          {CONSEQUENCES.map((c) => <option key={c.id || "none"} value={c.id}>{c.label}</option>)}
        </Select>
      </Field>
      <Field label="Failure mode">
        {positionError && !editing ? <InlineError as="span">Couldn't read the position's failure modes.</InlineError>
          : <FailureModePicker modes={[...extraMode, ...modes]} aboveModes={aboveModes} classModes={classModes} value={mode} onChange={setMode} />}
      </Field>
      {!editing && <PersonField label="Give it to" value={to} onChange={setTo} members={members} optional />}
      {!editing && to.name.trim() && (
        <Field label="What you're asking" optional text={ask} max={LONG_TEXT} help="It goes to the top of their Home page. Reliafy doesn't send an email.">
          <TextArea rows={2} value={ask} onChange={(e) => setAsk(e.target.value)} />
        </Field>
      )}
      </>}
    </FormModal>
  );
}
