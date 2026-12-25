import { useState } from "react";
import { Link } from "react-router-dom";
import { markWorkOrderLine } from "../api.js";
import ChoiceChips from "./ui/ChoiceChips.jsx";
import { subjectPath } from "../maintenanceSubjects.js";
import { progressText } from "../workOrderReadings.js";
import {
  LINE_CHOICES, PROBLEM_FINDINGS, asksCause, asksMode, choiceAsks, draftOf, draftReady, groupLines, lineChoice, lineSaid, markBody, takenOffText,
} from "../packageLines.js";
import { needsOf } from "../jobNeeds.js";
import { byText } from "../jobRecord.js";
import { TextInput } from "./ui/Controls.jsx";
import Chip from "./ui/Chip.jsx";
import ClampLines from "./ui/ClampLines.jsx";
import { FailureModePicker, Field } from "./MaintenanceParts.jsx";
import { LineNeeds } from "./JobNeeds.jsx";
import ChecklistLine from "./ChecklistLine.jsx";
import CauseField from "./CauseField.jsx";
import Panel from "./Panel.jsx";
import { useViewOnly } from "./MaintenanceDoor.jsx";

// A work package's work order: its lines grouped by position, each with its permits and isolation,
// its instructions and what it needs, and answered Done, Done with a problem (what was found, and a
// note) or Not done (a reason), saved at once.
export default function PackageLines({ wo, onChanged }) {
  const viewOnly = useViewOnly();
  const open = !viewOnly && !["closed", "cancelled"].includes(wo.status);
  const lines = wo.lines || [];
  return (
    <Panel.Section title="Lines" headingLevel={2} page aside={<><span className="text-muted sm">{lines.filter(lineChoice).length} of {lines.length} answered</span></>}>
      {groupLines(lines).map((g) => (
        <div key={g.key} className="maint-group">
          <h3>{g.subject ? <Link to={subjectPath(g.subject)}>{g.subject.name}</Link> : "Elsewhere"}</h3>
          <ul className="pkg-lines">
            {g.lines.map((line) => <Line key={line.task_id} wo={wo} line={line} open={open} onChanged={onChanged} />)}
          </ul>
        </div>
      ))}
      {(wo.taken_off || []).map((x) => <p key={x.task_id} className="field-help m-0 wrap-anywhere">{takenOffText(x)}</p>)}
    </Panel.Section>
  );
}

function Line({ wo, line, open, onChanged }) {
  // A choice that needs words, being written: {choice, text, found, mode}.
  const [draft, setDraft] = useState(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);
  const saved = lineChoice(line);
  const save = async (choice, text, finding) => {
    setBusy(true);
    setError(null);
    try {
      onChanged(await markWorkOrderLine(wo.id, line.task_id, markBody(choice, text, finding)));
      setDraft(null);
    } catch (e) {
      setError(e.message);
    }
    setBusy(false);
  };
  const choose = (choice) => {
    if (choiceAsks(choice)) setDraft(draftOf(line, choice));
    else { setDraft(null); save(choice); }
  };
  const ask = draft && choiceAsks(draft.choice);
  const progress = progressText(wo.readings_by_task?.[line.task_id]);
  const safety = needsOf(wo, line.task_id);
  return (
    <li className="pkg-line">
      <div className="pkg-line-name">
        <strong>{line.name}</strong>
        {progress && <span className="text-muted sm maint-line-readings">{progress}</span>}
      </div>
      {/* Words beside the chip, not in it: an isolation can be a sentence, and must never be cut short. */}
      {safety?.permits?.length > 0 && (
        <p className="m-0 wrap-anywhere"><Chip tone={open ? "warning" : "neutral"}>Permits</Chip> {safety.permits.join(", ")}</p>
      )}
      {safety?.isolation && (
        <p className="m-0 wrap-anywhere"><Chip tone={open ? "warning" : "neutral"}>Isolation</Chip> {safety.isolation}</p>
      )}
      <ClampLines text={line.instructions} lines={4} what="the instructions" />
      {(line.steps || []).map((i) => <ChecklistLine key={i} className="pkg-step" wo={wo} index={i} open={open} onChanged={onChanged} />)}
      <ChoiceChips label={`${line.name}: was it done?`} options={LINE_CHOICES} value={draft ? draft.choice : saved}
                   onChange={(v) => (v ? choose(v) : save(""))} clearable disabled={!open || busy} />
      {ask ? (
        <form className="stack" onSubmit={(e) => { e.preventDefault(); save(draft.choice, draft.text, draft); }}>
          {draft.choice === "problem" && (
            <>
              <Field label="What did you find?">
                <ChoiceChips label={`${line.name}: what did you find?`} options={PROBLEM_FINDINGS} value={draft.found} autoFocus
                             onChange={(found) => setDraft({ ...draft, found })} disabled={busy} />
              </Field>
              {asksMode(line, draft.found) && (
                <Field label="Failure mode (optional)">
                  <FailureModePicker modes={line.failure_modes} value={draft.mode} onChange={(mode) => setDraft({ ...draft, mode })} />
                </Field>
              )}
              {asksCause(draft.found) && <CauseField value={draft.cause} onChange={(cause) => setDraft({ ...draft, cause })} />}
              {draft.found === "found_failed" && line.failure_modes && (
                <p className="text-muted sm m-0">Life data counts what&apos;s fitted here as failed, some time since its last good check.</p>
              )}
            </>
          )}
          <div className="maint-row pkg-ask">
            <TextInput autoFocus={draft.choice !== "problem"} aria-label={ask} placeholder={ask} value={draft.text}
                       onChange={(e) => setDraft({ ...draft, text: e.target.value })} />
            <button type="submit" disabled={busy || !draftReady(draft)}>Save</button>
            <button type="button" className="secondary" onClick={() => setDraft(null)}>Cancel</button>
          </div>
        </form>
      ) : lineSaid(line) && <p className="text-muted pkg-said">{lineSaid(line)}</p>}
      {!draft && saved && line.by_name && <span className="text-muted sm wrap-anywhere">{byText(line.by_name, line.on)}</span>}
      {error && <p className="field-error" role="alert">{error}</p>}
      <LineNeeds wo={wo} taskId={line.task_id} />
    </li>
  );
}
