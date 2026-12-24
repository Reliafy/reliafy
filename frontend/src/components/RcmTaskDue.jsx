import { useEffect, useState } from "react";
import { getTaskLsa } from "../api.js";
import { useWorkManagementOn } from "../ConfigProvider.jsx";
import { dueText, startWhy } from "../taskStart.js";
import LastWork from "./LastWork.jsx";
import { workspaceToday } from "../workspaceDate.js";
import { COUNTS_WORDS, countsExample, planOf } from "../countsFrom.js";
import CountsFrom, { LaterNote } from "./CountsFrom.jsx";
import { TextInput } from "./ui/Controls.jsx";
import { InlineError } from "./ui/Callout.jsx";
import Loading from "./ui/Loading.jsx";

// "First due 1 Oct 2027 · Change…" (a date set for it) or "Next due 9 Nov 2027 · Change…": when
// a calendar task falls due. Change… puts a date box in place (Save, Cancel; a date set can go
// be cleared: back to its interval). A summer task made in November can first
// fall due in October, then every interval after.
//
// The RCM's own read is light: its date is one interval from when the task was last done or added,
// whatever was fitted since, its package or its pattern. So the date is read from the task itself
// (`getTaskLsa`), as Maintenance and Orders have it; the light one stands only if that can't be read.
// Read again when what it counts from changes, the date on show kept until the new one is in.
//
// Under it, what the next one counts from (CountsFrom.jsx; `onCounts(value)` saves it), kept as you choose,
// and the last work order that did it and what it came to. `dates`: a task by the calendar, whose date can
// be set; one by use falls due on its counter, so its date is only read, once something counts it.
export default function RcmTaskDue({ task: light, can, busy, onSave, onCounts = null, dates = true }) {
  const [{ view, work }, setView] = useTaskRead(light);
  return (
    <>
      <DueLine view={view} light={light} can={can && dates} busy={busy} onSave={onSave} />
      {view?.id && <CountsRow task={view} can={can && !!onCounts} busy={busy}
                              onCounts={(value) => onCounts(value).then((ok) => ok && getTaskLsa(light.id).then(setView, () => {}))} />}
      <LastWork work={work} />
    </>
  );
}

function CountsRow({ task, can, busy, onCounts }) {
  const now = task.counts_from;
  if (!now || (task.rule && !now.package)) return null;
  // Someone who may only read it is told which it is.
  const why = !now.choice ? now.why : can ? "" : `${COUNTS_WORDS[now.value]}.`;
  return (
    <>
      <CountsFrom value={now.value} follows={now.package} why={why} disabled={busy} onChange={(v) => v !== now.value && onCounts(v)}
                  example={countsExample({ value: now.value, every: task.interval, unit: task.unit, plan: planOf(task), today: workspaceToday(),
                    law: task.source === "statutory" })} />
      {can && <LaterNote later={now.later} disabled={busy} onChoose={() => onCounts("done")} />}
    </>
  );
}

function useTaskRead(light) {
  const [got, setGot] = useState({ view: null, work: null }); // the task's whole record; {} when it can't be read
  const read = (d) => setGot({ view: d.task || {}, work: d.last_work || null });
  useEffect(() => {
    let on = true;
    getTaskLsa(light.id).then((d) => {
      if (on) read(d);
    }, () => on && setGot((x) => ({ ...x, view: {} })));
    return () => { on = false; };
  }, [light.id, light.interval, light.unit, light.rule_text, light.also_interval, light.season_text, light.first_due, light.next_due]);
  return [got, read];
}

function DueLine({ view, light, can, busy, onSave }) {
  const task = view?.id ? view : light;
  const [open, setOpen] = useState(false);
  const [value, setValue] = useState("");
  const [tried, setTried] = useState(false);
  const why = startWhy(value);
  // Work management off (workManagement.js): the plan's planned date, not a due date.
  const plan = !useWorkManagementOn();
  const text = view ? dueText(task, { plan }) : "";
  if (!open) {
    if (!view) return <Loading inline label="Reading when it's due…" />;
    if (!text && !can) return null;
    return (
      <p className="text-muted sm rim-tdue wrap-anywhere">
        {text ? text.charAt(0).toUpperCase() + text.slice(1) : plan ? "No planned date yet" : "No due date yet"}
        {can && <> · <button type="button" className="link" disabled={busy} onClick={() => { setValue(task.first_due || task.next_due || ""); setOpen(true); }}>Change…</button></>}
      </p>
    );
  }
  const submit = (e) => {
    e?.preventDefault();
    setTried(true);
    if (why || !value || busy) return;
    onSave(value).then((ok) => { if (ok) setOpen(false); });
  };
  return (
    <form className="rim-tdue rim-tdueform" aria-label="When it's first due" onSubmit={submit}
          onKeyDown={(e) => { if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); setOpen(false); } }}>
      <label className="rim-trole" htmlFor={`due-${task.id}`}>First due</label>
      <TextInput id={`due-${task.id}`} type="date" value={value} readOnly={busy} autoFocus
                 aria-invalid={tried && why ? "true" : undefined} onChange={(e) => setValue(e.target.value)} />
      <button type="submit" className="sm" disabled={busy || !value}>{busy ? "Saving…" : "Save"}</button>
      <button type="button" className="secondary sm" disabled={busy} onClick={() => setOpen(false)}>Cancel</button>
      {task.first_due && (
        <button type="button" className="link" disabled={busy}
                onClick={() => onSave("").then((ok) => { if (ok) setOpen(false); })}>
          Clear this date
        </button>
      )}
      {tried && why && <InlineError as="span" className="rim-why">{why}</InlineError>}
    </form>
  );
}
