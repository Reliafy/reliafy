import { useState } from "react";
import { previewFor, previewStart, takesSeason } from "../howOften.js";
import { rcmHowProblem, rcmTaskBody, rcmUnits, seasonSummary, timingWords } from "../rcmHowOften.js";
import { formFromTask, taskAnchor } from "../howOften.js";
import { workspaceToday } from "../workspaceDate.js";
import HowOften from "./HowOften.jsx";
import { SeasonFields } from "./TaskSchedule.jsx";
import Button from "./ui/Button.jsx";
import Fold from "./ui/Fold.jsx";
import "./RcmHowOften.css";

// How often a failure mode's task is done, in RCM: the shared How often control (HowOften.jsx) with a
// season under it, so a decision holds any timing its task can. `RcmHowOftenFields` is the control in a
// form (a new task, a task being changed); the default export is a saved task's Interval row: its timing
// in words, and Change… puts the control in its place.
//
//   value / onChange   the form (rcmHowOften.js newRcmHow, howOften.js formFromTask)
//   task               the saved task, for the dates it counts from (none: from today)
//   first              the date typed for when it's first due
//   problem            what's wrong, shown in place of the dates
export function RcmHowOftenFields({ value, onChange, task = null, first = "", positionId = null, disabled = false, problem = null }) {
  const today = workspaceToday();
  const counted = previewStart(task?.last_done, today);
  const due = first || value.firstDue || "";
  const preview = previewFor(value, {
    from: due || counted.from, after: !due && counted.after, anchor: taskAnchor(task, today, { ...value, firstDue: due }),
    fixed: !!due, positionId, count: 3,
  });
  return (
    <div className="rim-how">
      <HowOften value={value} onChange={onChange} units={rcmUnits(value)} withAlso shutdowns={!!positionId}
                preview={preview} problem={problem} disabled={disabled} />
      {takesSeason(value) && (
        <Fold title="Only part of the year" summary={seasonSummary(value)}>
          <SeasonFields value={value} onChange={onChange} disabled={disabled} />
        </Fold>
      )}
    </div>
  );
}

// A saved task's timing on its row. onSave(body) resolves true once it's kept; a refusal shows on the
// row, with the form as typed.
export default function RcmHowOften({ task, positionId = null, can, busy = false, onSave }) {
  const [how, setHow] = useState(null); // the form while it's being changed
  const words = timingWords(task);
  if (!how) {
    return (
      <span className="wrap-anywhere">
        <span className="rim-tevery">{words ? words[0].toUpperCase() + words.slice(1) : "No interval yet"}</span>
        {can && (
          <> · <button type="button" className="link" disabled={busy} aria-label={`Change how often to do “${task.name}”`}
                       onClick={() => setHow(formFromTask(task))}>{words ? "Change…" : "Set how often…"}</button></>
        )}
      </span>
    );
  }
  const problem = rcmHowProblem(how);
  const submit = (e) => {
    e.preventDefault();
    if (problem || busy) return;
    onSave(rcmTaskBody(how, task, workspaceToday())).then((ok) => { if (ok) setHow(null); });
  };
  return (
    <form className="rim-howform" aria-label={`How often to do “${task.name}”`} onSubmit={submit}
          onKeyDown={(e) => { if (e.key === "Escape" && !busy) { e.preventDefault(); e.stopPropagation(); setHow(null); } }}>
      <RcmHowOftenFields value={how} onChange={setHow} task={task} positionId={positionId} disabled={busy} problem={problem} />
      <div className="cluster items-stretch justify-end">
        <Button variant="secondary" size="sm" disabled={busy} onClick={() => setHow(null)}>Cancel</Button>
        <Button type="submit" size="sm" disabled={busy || !!problem} aria-busy={busy || undefined}>{busy ? "Saving…" : "Save"}</Button>
      </div>
    </form>
  );
}
