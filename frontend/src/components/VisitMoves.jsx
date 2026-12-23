import { useCallback, useEffect, useState } from "react";
import { deferVisit, getVisit, putVisitBack, setVisitSettings, skipVisit } from "../api.js";
import { saveErrorText } from "../confirm.js";
import { formatDate } from "../dates.js";
import { useWorkManagementOn } from "../ConfigProvider.jsx";
import { useCmms } from "../RolesProvider.jsx";
import { useWorkspace } from "../WorkspaceProvider.jsx";
import { viewOnlyReason } from "../treeRowMenu.js";
import {
  NON_WORKING, deferBody, deferEffect, deferMissing, deferralRows, deferredText, dueText, lastSkipText, lawTasks,
  moveRange, movedText, movesText, newMove, settingsBody, settingsForm, settingsLaw, settingsProblem, settingsText, skipBlocked, skipBody,
  skipEffect, skipMissing, skippedText, undoLabel,
} from "../visitMoves.js";
import { today as workspaceToday } from "./MaintenanceParts.jsx";
import LoadFailed from "./LoadFailed.jsx";
import Panel from "./Panel.jsx";
import Button from "./ui/Button.jsx";
import Callout, { InlineError } from "./ui/Callout.jsx";
import ChoiceChips from "./ui/ChoiceChips.jsx";
import { Checkbox, TextInput } from "./ui/Controls.jsx";
import { DateInput } from "./ui/DateTimeInput.jsx";
import Field from "./ui/Field.jsx";
import FormModal from "./ui/FormModal.jsx";
import { Actions, Stack } from "./ui/Layout.jsx";
import Loading from "./ui/Loading.jsx";
import QuantityInput from "./ui/QuantityInput.jsx";
import Reason from "./ui/Reason.jsx";
import Section from "./ui/Section.jsx";
import "../views/Maintenance.css";

// Deferring and skipping a visit: one pair of buttons and one dialog, wherever a visit shows (a job's
// page, a package's next visit, a task). Guideline: docs/design-system/components/VisitMoves.md; the words
// and checks are visitMoves.js's, the rules the server's (backend/maintenance/visit_moves.py).

// What moved the next visit of `targetId` (a task, a package or an open job), with Defer…, Skip… and Undo.
// Nothing shows where there's no visit to move (a corrective job, a task done on its package's visits).
//
//   stamp      anything that changes when the visit may have (the job's due date): it's read again
//   settings   also its notice and what it does on a non-working day, with Change…
//   title      drawn as a page's section with this heading
//   onChanged  (text) after a change: read the page again; text says what was done
export default function VisitActions({ targetId, stamp = "", settings = false, title = null, onChanged = null }) {
  const cmms = useCmms();
  const on = useWorkManagementOn() && cmms;
  const viewOnly = viewOnlyReason(useWorkspace()?.activeTeam);
  const [read, setRead] = useState({ id: null, visit: null, error: null });
  const [open, setOpen] = useState(null); // "defer" | "skip" | "settings"
  const [busy, setBusy] = useState(false);
  const [failed, setFailed] = useState(null);
  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    if (!on || !targetId) return undefined;
    let live = true;
    getVisit(targetId).then((visit) => live && setRead({ id: targetId, visit, error: null }),
      (error) => live && setRead({ id: targetId, visit: null, error }));
    return () => { live = false; };
  }, [on, targetId, stamp, attempt]);
  const v = read.id === targetId ? read.visit : null;

  const done = (text) => {
    setOpen(null);
    setFailed(null);
    setAttempt((n) => n + 1);
    onChanged?.(text);
  };
  const undo = async () => {
    setBusy(true);
    setFailed(null);
    try {
      const after = await putVisitBack(v.id);
      done(`${v.name} is due ${formatDate(after.due)} again.`);
    } catch (e) {
      setFailed(saveErrorText(e, { offline: navigator.onLine === false }));
    }
    setBusy(false);
  };

  if (!on) return null;
  const framed = (body) => (title ? <Panel.Section title={title} headingLevel={2} page>{body}</Panel.Section> : body);
  if (read.id === targetId && read.error) {
    return framed(<LoadFailed what="Couldn't load its next visit." error={read.error} onRetry={() => setAttempt((n) => n + 1)} />);
  }
  if (!v) return null;
  const text = v.can ? [movedText(v), lastSkipText(v)].filter(Boolean).join(" ") : movedText(v.record);
  const set = settings ? v.settings : null;
  if (!v.can && !text && !set) return null;
  const why = viewOnly || (v.can ? skipBlocked(v) : null);
  const undoes = v.can ? undoLabel(v) : null;
  return framed(
    <Stack className="visit-moves">
      {text && <p className="m-0" role="status">{text}</p>}
      {v.can && title && !text && <p className="m-0">{dueText(v)}</p>}
      {v.can && (
        <Actions>
          <Button variant="secondary" size="sm" disabled={!!viewOnly || busy} onClick={() => setOpen("defer")}>Defer…</Button>
          <Button variant="secondary" size="sm" disabled={!!why || busy} onClick={() => setOpen("skip")}>Skip…</Button>
          {undoes && <Button variant="ghost" size="sm" disabled={!!viewOnly || busy} onClick={undo}>{busy ? "Undoing…" : undoes}</Button>}
          {why && <Reason>{why}</Reason>}
        </Actions>
      )}
      {failed && <InlineError>{failed}</InlineError>}
      {set && (
        <p className="text-muted sm m-0">{settingsText(set)}{!viewOnly && <> <Button variant="link" size="sm" onClick={() => setOpen("settings")}
          aria-label={`Change when ${set.name} is raised`}>Change…</Button></>}</p>
      )}
      {(open === "defer" || open === "skip") && <VisitDialog visit={v} what={open} onClose={() => setOpen(null)} onDone={done} />}
      {open === "settings" && <VisitSettingsDialog settings={set} onClose={() => setOpen(null)} onDone={done} />}
    </Stack>,
  );
}

// The same dialog opened from a row's menu, or from the Edit form of a planned visit's job: it reads the visit
// first, and says why when there's none to move. onDone(text, visit): what was done, and the visit now.
export function MoveVisitDialog({ targetId, name, what, onClose, onDone }) {
  const [read, setRead] = useState({ visit: null, error: null });
  const load = useCallback(() => {
    setRead({ visit: null, error: null });
    getVisit(targetId).then((visit) => setRead({ visit, error: null }), (error) => setRead({ visit: null, error }));
  }, [targetId]);
  useEffect(() => { load(); }, [load]);
  const v = read.visit;
  if (v?.can && !(what === "skip" && skipBlocked(v))) return <VisitDialog visit={v} what={what} onClose={onClose} onDone={onDone} />;
  const skip = what === "skip";
  return (
    <FormModal title={`${skip ? "Skip" : "Defer"} ${name}`} submitLabel={skip ? "Skip it" : "Defer it"} canSubmit={false} onClose={onClose}
               onSubmit={() => {}}>
      {read.error ? <LoadFailed what="Couldn't load its next visit." error={read.error} onRetry={load} />
        : v ? <p className="m-0">{v.can ? `${skipBlocked(v)}.` : v.why}</p> : <Loading shape="fields" rows={2} />}
    </FormModal>
  );
}

// Defer or skip the visit read (`visit`: getVisit's answer): when it's due, every deferral so far, the new
// date (or reading, by use), why, and what it does. A task a law requires says so and is ticked first.
export function VisitDialog({ visit: v, what, onClose, onDone }) {
  const [f, setF] = useState(newMove);
  const today = workspaceToday();
  const skip = what === "skip";
  const missing = skip ? skipMissing(v, f) : deferMissing(v, f, today);
  const rows = deferralRows(v);
  const law = lawTasks(v);
  const range = moveRange(v, today);
  return (
    <FormModal title={`${skip ? "Skip" : "Defer"} ${v.name}`} submitLabel={skip ? "Skip it" : "Defer it"} pendingLabel={skip ? "Skipping…" : "Deferring…"}
               canSubmit={!missing} missing={missing} onClose={onClose}
               onSubmit={async () => {
                 const after = await (skip ? skipVisit(v.id, skipBody(v, f)) : deferVisit(v.id, deferBody(v, f)));
                 onDone(skip ? skippedText(v, after) : deferredText(v, after), after);
               }}>
      <p className="m-0">{skip ? skipEffect(v) : dueText(v)}</p>
      {rows.length > 0 && (
        <Section title="Deferred so far" count={rows.length}>
          <ul className="maint-list">
            {rows.map((r) => <li key={r.key}>{r.text}<div className="text-muted sm">{r.why}</div></li>)}
          </ul>
        </Section>
      )}
      {law.length > 0 && (
        <Callout tone="warning" role={null} title="A law, a regulation or a standard requires this">
          <p className="m-0">{law.join("; ")}.</p>
        </Callout>
      )}
      {!skip && v.reading != null && (
        <Field label="Move it to">
          <ChoiceChips label="Move it to" value={f.how} onChange={(how) => setF({ ...f, how })}
                       options={[{ value: "date", label: "A date" }, { value: "reading", label: "A reading" }]} />
        </Field>
      )}
      {!skip && (f.how === "reading" ? (
        <Field label="New reading">
          <QuantityInput label="New reading" value={f.reading} suffix={v.unit === "hours" ? "h" : v.unit} chars={8}
                         onChange={(reading) => setF({ ...f, reading })} />
        </Field>
      ) : (
        <Field label="New date" help={v.before ? `Before ${formatDate(v.before)}, when the next one is due.` : null}>
          <DateInput value={f.to} min={range.min} max={range.max}
                     onChange={(e) => setF({ ...f, to: e.target.value })} />
        </Field>
      ))}
      <Field label="Why" help={skip ? "Kept on its record. For example: the unit is due out for overhaul." : "Kept with its original date. For example: waiting for the seal kit."}>
        <TextInput value={f.reason} maxLength={500} onChange={(e) => setF({ ...f, reason: e.target.value })} />
      </Field>
      {law.length > 0 && (
        <Checkbox checked={f.ok} onChange={(e) => setF({ ...f, ok: e.target.checked })}
                  label={skip ? "I've checked that it may be skipped" : "I've checked that it may be deferred"} />
      )}
      {!skip && <p className="text-muted m-0">{deferEffect(v)}</p>}
    </FormModal>
  );
}

// How early its job is raised, and where a visit that falls on a non-working day goes.
function VisitSettingsDialog({ settings: s, onClose, onDone }) {
  const [f, setF] = useState(() => settingsForm(s));
  const problem = settingsProblem(f);
  const law = settingsLaw(s);
  return (
    <FormModal title={`When ${s.name} is raised`} submitLabel="Save" canSubmit={!problem} missing={problem} onClose={onClose}
               onSubmit={async () => { await setVisitSettings(s.id, settingsBody(f)); onDone("Saved."); }}>
      <Field label="Raise its job" optional help={`Blank for the usual ${s.notice_default} days.`}>
        <QuantityInput label="Raise its job" value={f.notice} min="0" max="366" step="1" inputMode="numeric" chars={4}
                       suffix="days before it's due" onChange={(notice) => setF({ ...f, notice })} />
      </Field>
      <Field label="On a non-working day" help={s.working_days_set ? "Moving isn't late, and the next one counts from its own date."
        : "No working days are set here yet, so nothing moves until they are (Settings, or the place's page)."}>
        <ChoiceChips label="On a non-working day" value={f.moves || "place"} onChange={(moves) => setF({ ...f, moves: moves === "place" ? "" : moves })}
                     options={[{ value: "place", label: s.working_days_set ? `As its place: ${movesText(s.non_working_there)}` : "As its place says" }, ...NON_WORKING]} />
      </Field>
      {law && <Callout tone="info" role={null} title={law.title}><p className="m-0">{law.text}</p></Callout>}
    </FormModal>
  );
}
