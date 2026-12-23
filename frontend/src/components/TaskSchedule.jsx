import { useEffect, useState } from "react";
import { scheduleDates } from "../api.js";
import { formatDate } from "../dates.js";
import { MONTH_NAMES, WINDOW_MONTHS, changeType, datesCsv, daysInMonth, isCalendar, moreScheduleSummary, seasonFrom, seasonSpan, takesAlso, takesFirstDue, takesSeason, unitWord, windowRequest, withUnit } from "../howOften.js";
import { DateInput } from "./ui/DateTimeInput.jsx";
import { Select as FormSelect } from "./ui/Controls.jsx";
import { RuleLine, usePreview } from "./HowOften.jsx";
import Field from "./ui/Field.jsx";
import Fold from "./ui/Fold.jsx";
import Button from "./ui/Button.jsx";
import { InlineError } from "./ui/Callout.jsx";
import QuantityInput from "./ui/QuantityInput.jsx";
import TriggerFields from "./TriggerFields.jsx";
import Select from "./Select.jsx";
import "./HowOften.css";

// A task's "How often" in the Explorer's task panel (MaintenanceTask; Derryn, 23 Nov 2026: "way too
// confusing"). One line, "Every [N] [unit]" (a QuantityInput: operating hours, the calendar, and
// cycles, starts or km where the position counts them), the next dates under it, and everything
// else folded under "More scheduling options": the second limit (whichever comes first), set
// calendar dates (a rule: "the first Saturday of every month"), at planned shutdowns, and when the
// item is replaced (`replace`, the caller's field). Folded with something set, its summary line
// says what. The form and what it saves are howOften.js's, as for a work package's HowOften.
//
//   value / onChange   the form (howOften.js formFromTask)
//   units              the units offered (howOften.js taskUnitChoices)
//   shutdowns          offer "At planned shutdowns" (a position's task)
//   counts             { node, value, onPlan }: The next one counts from: its field, its value (done or
//                      plan; "" with no choice) and whether it's on the plan's dates
//   replace            { node, value }: the When the item is replaced field and its value ("" = default)
//   preview            howOften.js previewFor: the next dates, from the server
//   trigger            { task, state, set }: what raises it besides (or instead of) its interval
//                      (taskTrigger.js: a reading past a limit, an event someone logs); a saved
//                      task's only. Raised only by its event, the Every line gives way to a word.
//   First due          a calendar task's first date (howOften.js takesFirstDue; saved as its start):
//                      a rule's dates count from it.
//   seasons            offer "Only in" (the months it's done in) and "Except" (dates it isn't done on) on
//                      a saved calendar task (task_season.py): its dates out of them are skipped.
//   allDates           offer "All dates in a window" (operators only, the caller's check): every date
//                      the preview's rule gives over a window, listed and copied as CSV (SUP-SCH-01).
const WHEN = [
  { value: "count", label: "At its interval (default)" },
  { value: "rule", label: "On set calendar dates" },
  { value: "shutdowns", label: "At planned shutdowns" },
  { value: "event", label: "When an event happens" },
];

export default function TaskSchedule({ value, onChange, units, shutdowns = false, counts = null, replace = null, preview = null, problem = null,
  disabled = false, startOpen = false, trigger = null, fromToday = false, seasons = false, allDates = false }) {
  const trig = trigger?.state || null;
  const onEvent = trig?.mode === "event";
  const eventOnly = onEvent && !trig.withInterval;
  const summary = [onEvent ? (eventOnly ? "Raised by an event only" : "Or when an event happens, whichever first") : "",
    moreScheduleSummary(value, { counts: counts?.value || "", replace: replace?.value || "" })].filter(Boolean).join(" · ");
  const [open, setOpen] = useState(startOpen);
  const shown = usePreview(problem ? null : preview);
  const n = Number(value.every);
  const set = (key) => (e) => onChange({ ...value, [key]: e.target.value });
  const calUnits = units.filter(isCalendar);
  const when = onEvent ? "event" : value.type === "rule" || value.type === "shutdowns" ? value.type : "count";
  const setWhen = (w) => {
    if (w === "event") { trigger.set({ ...trig, mode: "event" }); return; }
    if (onEvent) trigger.set({ ...trig, mode: "interval" });
    const t = w === "count" ? (isCalendar(value.unit) ? "interval" : "hours") : w;
    onChange(changeType(value, t, units));
  };
  const options = units.map((u) => ({ value: u, label: unitWord(u, n || 2) }));
  const list = preview ? shown.dates : null;
  // Running hours dated only by a calendar second limit: its dates are the second limit's, shown
  // with it inside the fold, not under the Every line (Derryn, 23 Nov 2026).
  const byLimit = value.type === "hours" && Number(value.also) > 0 && isCalendar(value.alsoUnit);
  // A saved task with no record of being done: the dates are counted as if done today, and say so.
  const lead = fromToday && when === "count" && shown.lead ? `If done today, ${shown.lead.charAt(0).toLowerCase()}${shown.lead.slice(1)}` : shown.lead;
  const dates = (
    <p className="ho-dates field-help" aria-live="polite">
      {preview && shown.words && when !== "count" && <>{shown.words[0].toUpperCase() + shown.words.slice(1)}. </>}
      {list && list.length > 0
        ? <>{lead}: {list.map((d) => formatDate(d, { weekday: true })).join(" · ")}{shown.after ? `, ${shown.after}` : ""}</>
        : (preview && shown.busy ? "Working out the dates…" : shown.note || "")}
    </p>
  );
  return (
    <div className="how-often task-schedule" role="group" aria-label="How often">
      {eventOnly ? (
        <p className="ho-line mt-fixed">Raised by an event: see More scheduling options.</p>
      ) : value.type === "rule" ? (
        <RuleLine value={value} onChange={onChange} set={set} disabled={disabled} stepUnit={String(value.step || "").split(":")[0]} />
      ) : value.type === "shutdowns" ? (
        <div className="ho-line">
          <span className="ho-word">At the first planned shutdown</span>
          <QuantityInput label="How long after it was last done" value={value.every} onChange={(v) => onChange({ ...value, every: v })}
                         units={calUnits.map((u) => ({ value: u, label: unitWord(u, n || 2) }))} unit={value.unit}
                         onUnitChange={(u) => onChange({ ...value, unit: u })} unitLabel="Unit" chars={4} inputMode="numeric" disabled={disabled} />
          <span className="ho-word">after it was last done</span>
        </div>
      ) : (
        <div className="ho-line">
          <span className="ho-word">Every</span>
          <QuantityInput label="How many" value={value.every} onChange={(v) => onChange({ ...value, every: v })} units={options}
                         unit={value.unit} onUnitChange={(u) => onChange(withUnit(value, u))} unitLabel="Unit" chars={6} disabled={disabled} />
        </div>
      )}
      {eventOnly ? null : problem ? <p className="field-error" role="alert">{problem}</p> : !byLimit && dates}
      <Fold title="More scheduling options" summary={summary} open={open} onToggle={setOpen} className="mt-more-sched">
        <Field label="When it falls due">
          <Select value={when} onChange={setWhen} disabled={disabled} ariaLabel="When it falls due" className="mt-when"
                  options={WHEN.filter((w) => (w.value !== "shutdowns" || shutdowns || value.type === "shutdowns") && (w.value !== "event" || trigger))} />
        </Field>
        {onEvent && (
          <TriggerFields task={trigger.task} trig={trig} setTrig={(fn) => trigger.set(typeof fn === "function" ? fn(trig) : fn)} busy={disabled}
                         backLabel="Back to every interval" onBack={() => trigger.set({ ...trig, mode: "interval" })} />
        )}
        {takesAlso(value) && !eventOnly && (
          <Field label="Or every" optional help="Whichever comes first.">
            <QuantityInput label="Second limit" value={value.also} placeholder="—" onChange={(v) => onChange({ ...value, also: v })}
                           units={units.map((u) => ({ value: u, label: unitWord(u, Number(value.also) || 2) }))} unit={value.alsoUnit}
                           onUnitChange={(u) => onChange({ ...value, alsoUnit: u })} unitLabel="Second limit's unit" chars={6} disabled={disabled} />
          </Field>
        )}
        {takesFirstDue(value) && !eventOnly && (
          <Field label="First due" optional
                 help={value.type === "rule" ? "The first of its dates; the weeks, months or years count from it." : counts?.onPlan ? "The plan's dates go on from it." : "Later dates count from the day it was done."}>
            <DateInput value={value.firstDue || ""} onChange={(e) => onChange({ ...value, firstDue: e.target.value })}
                       disabled={disabled} aria-label="First due" />
          </Field>
        )}
        {!eventOnly && counts?.node}
        {seasons && takesSeason(value) && !eventOnly && <SeasonFields value={value} onChange={onChange} disabled={disabled} />}
        {/* The second limit's dates (by hours, dated by the calendar limit) sit with it. */}
        {byLimit && !problem && dates}
        {replace?.node}
      </Fold>
      {allDates && !eventOnly && !problem && preview?.request && <AllDates request={preview.request} />}
    </div>
  );
}

// "All dates in a window" (SUP-SCH-01): every date the preview's rule gives over a window from the
// preview's start (12 months by default), by the same rule, season and excluded dates (the server's schedule/dates with
// until; RePyability's dates), listed with a CSV copy for a spreadsheet.
function AllDates({ request }) {
  const [open, setOpen] = useState(false);
  const [months, setMonths] = useState("12");
  const [got, setGot] = useState({ key: null, dates: null, until: null, truncated: false, error: "" });
  const [copied, setCopied] = useState(false);
  const body = windowRequest(request, Number(months));
  const key = open && body ? JSON.stringify(body) : null;
  useEffect(() => {
    if (!key) return undefined;
    let live = true;
    const t = setTimeout(() => {
      scheduleDates(JSON.parse(key)).then(
        (out) => live && setGot({ key, dates: out.dates || [], until: out.until, truncated: !!out.truncated, error: "" }),
        (err) => live && setGot({ key, dates: [], until: null, truncated: false, error: err?.message || "Couldn't work out the dates." }));
    }, 250);
    return () => { live = false; clearTimeout(t); };
  }, [key]);
  const ready = got.key === key;
  const dates = ready ? got.dates : null;
  const copy = () => {
    try {
      navigator.clipboard.writeText(datesCsv(dates)).then(() => { setCopied(true); setTimeout(() => setCopied(false), 2000); }, () => {});
    } catch { /* no clipboard: nothing to do */ }
  };
  return (
    <Fold title="All dates in a window" summary="" open={open} onToggle={setOpen} className="mt-all-dates">
      <div className="ho-line ho-window">
        <Field label="Window">
          <FormSelect value={months} onChange={(e) => setMonths(e.target.value)} aria-label="Window">
            {WINDOW_MONTHS.map((m) => <option key={m} value={String(m)}>{m} months</option>)}
          </FormSelect>
        </Field>
        {dates && dates.length > 0 && <Button variant="secondary" size="sm" onClick={copy}>{copied ? "Copied" : "Copy as CSV"}</Button>}
      </div>
      {ready && got.error && <InlineError>{got.error}</InlineError>}
      {!ready && <p className="field-help">Working out the dates…</p>}
      {dates && !got.error && (
        <>
          <p className="field-help" aria-live="polite">
            {dates.length} {dates.length === 1 ? "date" : "dates"}, {formatDate(body.start)} to {formatDate(got.until)}
            {got.truncated ? ` (the first ${dates.length} listed)` : ""}.
          </p>
          {dates.length > 0 && (
            <div className="table-scroll ho-all-dates">
              <table className="table table-compact table-sticky">
                <thead><tr><th>Date</th></tr></thead>
                <tbody>{dates.map((d) => <tr key={d}><td>{formatDate(d, { weekday: true })}</td></tr>)}</tbody>
              </table>
            </div>
          )}
        </>
      )}
    </Fold>
  );
}

// "Only in [October] to [March]" and "Except [date] to [date]": a calendar task's season and excluded
// dates (task_season.py; howOften.js seasonBody). The preview under Every shows the dates with them.
// Each month takes a day too (SUP-SCH-01: 12 June to 4 October); left blank, the season starts on the
// month's first and ends on its last.
function DaySelect({ month, value, onChange, disabled, label, blank }) {
  return (
    <FormSelect value={value} onChange={(e) => onChange(e.target.value)} disabled={disabled} aria-label={label}>
      <option value="">{blank}</option>
      {Array.from({ length: daysInMonth(month) }, (_, i) => <option key={i + 1} value={String(i + 1)}>{i + 1}</option>)}
    </FormSelect>
  );
}

export function SeasonFields({ value, onChange, disabled }) {
  const span = seasonSpan(value.season);
  const custom = value.season && !span;
  const setSpan = (next) => onChange({ ...value, season: seasonFrom(next) });
  const rows = value.excluding || [];
  const setRows = (next) => onChange({ ...value, excluding: next });
  return (
    <>
      <Field label="Only in" optional help={custom ? "Saved as months that aren't one run; choosing here replaces it." : "When in the year it's done; its dates outside that are skipped. Leave a day blank for the whole month."}>
        <div className="ho-line">
          {span && (
            <DaySelect month={span.from} value={span.fromDay} disabled={disabled} label="First day it's done on" blank="Day"
                       onChange={(d) => setSpan({ ...span, fromDay: d })} />
          )}
          <FormSelect value={span?.from || ""} disabled={disabled} aria-label="First month it's done in"
                      onChange={(e) => (e.target.value ? setSpan({ ...(span || { fromDay: "", toDay: "" }), from: e.target.value, to: span?.to || e.target.value }) : setSpan({ from: "" }))}>
            <option value="">Any time of year</option>
            {MONTH_NAMES.map((m, i) => <option key={m} value={String(i + 1)}>{m}</option>)}
          </FormSelect>
          {span && (
            <>
              <span className="ho-word">to</span>
              <DaySelect month={span.to} value={span.toDay} disabled={disabled} label="Last day it's done on" blank="Day"
                         onChange={(d) => setSpan({ ...span, toDay: d })} />
              <FormSelect value={span.to} onChange={(e) => setSpan({ ...span, to: e.target.value })} disabled={disabled} aria-label="Last month it's done in">
                {MONTH_NAMES.map((m, i) => <option key={m} value={String(i + 1)}>{m}</option>)}
              </FormSelect>
            </>
          )}
        </div>
      </Field>
      <Field label="Except" optional help="Dates it isn't done on (a holiday, a shut): a date on one is skipped." as="fieldset">
        {rows.map((r, i) => (
          <div className="ho-line" key={i}>
            <DateInput value={r.from} onChange={(e) => setRows(rows.map((x, k) => (k === i ? { ...x, from: e.target.value } : x)))}
                       disabled={disabled} aria-label={`Excluded from, ${i + 1}`} />
            <span className="ho-word">to</span>
            <DateInput value={r.to} onChange={(e) => setRows(rows.map((x, k) => (k === i ? { ...x, to: e.target.value } : x)))}
                       disabled={disabled} aria-label={`Excluded to (optional), ${i + 1}`} />
            <button type="button" className="link" onClick={() => setRows(rows.filter((_, k) => k !== i))} disabled={disabled}>Remove</button>
          </div>
        ))}
        <button type="button" className="link" onClick={() => setRows([...rows, { from: "", to: "" }])} disabled={disabled}>Add a date or range</button>
      </Field>
    </>
  );
}
