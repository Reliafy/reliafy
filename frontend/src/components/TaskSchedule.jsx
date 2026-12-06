import { useState } from "react";
import { formatDate } from "../dates.js";
import { MONTH_NAMES, changeType, isCalendar, monthsBetween, moreScheduleSummary, seasonEnds, takesAlso, takesFirstDue, takesSeason, unitWord, withUnit } from "../howOften.js";
import { DateInput } from "./ui/DateTimeInput.jsx";
import { Select as FormSelect } from "./ui/Controls.jsx";
import { RuleLine, usePreview } from "./HowOften.jsx";
import Field from "./ui/Field.jsx";
import Fold from "./ui/Fold.jsx";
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
//   replace            { node, value }: the When the item is replaced field and its value ("" = default)
//   preview            howOften.js previewFor: the next dates, from the server
//   trigger            { task, state, set }: what raises it besides (or instead of) its interval
//                      (taskTrigger.js: a reading past a limit, an event someone logs); a saved
//                      task's only. Raised only by its event, the Every line gives way to a word.
//   First due          a calendar task's first date (howOften.js takesFirstDue; saved as its start):
//                      a rule's dates count from it.
//   seasons            offer "Only in" (the months it's done in) and "Except" (dates it isn't done on) on
//                      a saved calendar task (task_season.py): its dates out of them are skipped.
const WHEN = [
  { value: "count", label: "From when it was last done (default)" },
  { value: "rule", label: "On set calendar dates" },
  { value: "shutdowns", label: "At planned shutdowns" },
  { value: "event", label: "When an event happens" },
];

export default function TaskSchedule({ value, onChange, units, shutdowns = false, replace = null, preview = null, problem = null,
  disabled = false, startOpen = false, trigger = null, fromToday = false, seasons = false }) {
  const trig = trigger?.state || null;
  const onEvent = trig?.mode === "event";
  const eventOnly = onEvent && !trig.withInterval;
  const summary = [onEvent ? (eventOnly ? "Raised by an event only" : "Or when an event happens, whichever first") : "",
    moreScheduleSummary(value, { replace: replace?.value || "" })].filter(Boolean).join(" · ");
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
                 help={value.type === "rule" ? "The first of its dates; the weeks, months or years count from it." : "Later dates count from when it was last done."}>
            <DateInput value={value.firstDue || ""} onChange={(e) => onChange({ ...value, firstDue: e.target.value })}
                       disabled={disabled} aria-label="First due" />
          </Field>
        )}
        {seasons && takesSeason(value) && !eventOnly && <SeasonFields value={value} onChange={onChange} disabled={disabled} />}
        {/* The second limit's dates (by hours, dated by the calendar limit) sit with it. */}
        {byLimit && !problem && dates}
        {replace?.node}
      </Fold>
    </div>
  );
}

// "Only in [October] to [March]" and "Except [date] to [date]": a calendar task's season and excluded
// dates (task_season.py; howOften.js seasonBody). The preview under Every shows the dates with them.
function SeasonFields({ value, onChange, disabled }) {
  const ends = seasonEnds(value.season);
  const custom = value.season && !ends;
  const setEnds = (from, to) => {
    if (!from) { onChange({ ...value, season: null }); return; }
    const months = monthsBetween(from, to || from);
    onChange({ ...value, season: months ? { months } : null });
  };
  const rows = value.excluding || [];
  const setRows = (next) => onChange({ ...value, excluding: next });
  return (
    <>
      <Field label="Only in" optional help={custom ? "Saved as a span of days; choosing months replaces it." : "The months it's done in; its dates outside them are skipped."}>
        <div className="ho-line">
          <FormSelect value={ends?.from || ""} onChange={(e) => setEnds(e.target.value, ends?.to)} disabled={disabled} aria-label="First month it's done in">
            <option value="">Any time of year</option>
            {MONTH_NAMES.map((m, i) => <option key={m} value={String(i + 1)}>{m}</option>)}
          </FormSelect>
          {ends && (
            <>
              <span className="ho-word">to</span>
              <FormSelect value={ends.to} onChange={(e) => setEnds(ends.from, e.target.value)} disabled={disabled} aria-label="Last month it's done in">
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
