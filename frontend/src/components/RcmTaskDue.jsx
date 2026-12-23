import { useEffect, useState } from "react";
import { getTaskLsa } from "../api.js";
import { useWorkManagementOn } from "../ConfigProvider.jsx";
import { dueText, startWhy } from "../taskStart.js";
import LastWork from "./LastWork.jsx";
import { TextInput } from "./ui/Controls.jsx";
import { InlineError } from "./ui/Callout.jsx";
import Loading from "./ui/Loading.jsx";

// "First due 1 Oct 2027 · Change…" (a date set for it) or "Next due 9 Nov 2027 · Change…": when
// a calendar task falls due. Change… puts a date box in place (Save, Cancel; a date set can go
// back to one interval from when it was last done). A summer task made in November can first
// fall due in October, then every interval after.
//
// The RCM's own read is light: its date is one interval from when the task was last done or added,
// whatever was fitted since, its package or its pattern. So the date is read from the task itself
// (`getTaskLsa`), as Maintenance and Orders have it; the light one stands only if that can't be read.
// Read again when what it counts from changes, the date on show kept until the new one is in.
// Under it, the last work order that did it and what it came to; for a task by use alone (`dated` false:
// it falls due on its counter), only that.
export default function RcmTaskDue({ task: light, can, busy, onSave, dated = true }) {
  const [view, setView] = useState(null); // the task's whole record; {} when it can't be read
  const [work, setWork] = useState(null);
  useEffect(() => {
    let on = true;
    getTaskLsa(light.id).then((d) => {
      if (!on) return;
      setView(d.task || {});
      setWork(d.last_work || null);
    }, () => on && setView({}));
    return () => { on = false; };
  }, [light.id, light.interval, light.unit, light.rule_text, light.also_interval, light.season_text, light.first_due, light.next_due]);
  const task = view?.id ? view : light;
  const [open, setOpen] = useState(false);
  const [value, setValue] = useState("");
  const [tried, setTried] = useState(false);
  const why = startWhy(value);
  // Work management off (workManagement.js): the plan's planned date, not a due date.
  const plan = !useWorkManagementOn();
  const text = view ? dueText(task, { plan }) : "";
  if (!dated) return <LastWork work={work} />;
  if (!open) {
    if (!view) return <Loading inline label="Reading when it's due…" />;
    if (!text && !can) return <LastWork work={work} />;
    return (
      <>
        <p className="text-muted sm rim-tdue wrap-anywhere">
          {text ? text.charAt(0).toUpperCase() + text.slice(1) : plan ? "No planned date yet" : "No due date yet"}
          {can && <> · <button type="button" className="link" disabled={busy} onClick={() => { setValue(task.first_due || task.next_due || ""); setOpen(true); }}>Change…</button></>}
        </p>
        <LastWork work={work} />
      </>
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
          Count from last done instead
        </button>
      )}
      {tried && why && <InlineError as="span" className="rim-why">{why}</InlineError>}
    </form>
  );
}
