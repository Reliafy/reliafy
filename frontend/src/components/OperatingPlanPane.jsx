import { useEffect, useMemo, useRef, useState } from "react";
import { endOperatingPlan, getOperatingPlan, setOperatingPlan } from "../api.js";
import { saveErrorText } from "../confirm.js";
import { formatDate, formatMonth } from "../dates.js";
import {
  PLAN_KINDS, RATE_PER, WEEKDAYS, bookedRuns, bookedWords, dailyRuns, dayAfter, dutyWords, formFromPlan, hoursByDay, hoursByMonth, hoursShort, hoursWords,
  monthsOfUse, onlyByUse, otherUseWords, overnightTimes, parseRuns, planFromForm, planWords, ratesOfUse, runsBefore, stripStart, typicalWeek,
} from "../operatingPlan.js";
import Plot from "./Plot.jsx";
import { ACCENT } from "../plotTheme.js";
import { today as workspaceToday } from "./MaintenanceParts.jsx";
import { timeZoneOptions, workspaceTimeZone } from "../workspaceDate.js";
import { useConfirm } from "./ConfirmProvider.jsx";
import { ShowMe } from "./SectionPage.jsx";
import MonthHours from "./MonthHours.jsx";
import TablePane from "./TablePane.jsx";
import ChoiceChips from "./ui/ChoiceChips.jsx";
import { Checkbox, Select, TextArea, TextInput } from "./ui/Controls.jsx";
import { DateInput, TimeInput } from "./ui/DateTimeInput.jsx";
import { ReadsAs } from "./ui/InputGroup.jsx";
import { ResultDetails } from "./ui/ResultSummary.jsx";
import "./OperatingPlanPane.css";
import LoadFailed from "./LoadFailed.jsx";
import Loading from "./ui/Loading.jsx";
import { formatCount, formatNumber } from "../format.js";
import Callout from "./ui/Callout.jsx";
import EmptyState from "./ui/EmptyState.jsx";
import { CardHeader } from "./ui/Card.jsx";
import Legend from "./ui/Legend.jsx";
import Reason from "./ui/Reason.jsx";
import IconButton from "./ui/IconButton.jsx";

// A position's operating plan, in the Explorer's table area beside the tree (?plan=<position id>,
// from the Measurements tab's row menu and the Summary's "Operating plan" line; no modal): how it
// runs. A background (a repeating week, a roster, a rate, runs only, or all the time) with set
// runs on top if wanted (typed, pasted or imported from a spreadsheet: on, off). It shows at once
// "about 80 hours a week", the hours each month (this one whole, so a campaign that has passed still
// counts) and a strip of two weeks, stepped earlier or later. A position with no plan of its own
// runs to the nearest above it inside the asset opened ("From Pump station 1"), with "Give this its
// own plan". Saved as events (operating_plan.set / ended): a new plan from a date ends the one
// before it there; nothing earlier is rewritten. Once saved, its hours (the strip, hours a week) are
// RePyability's, in the plan's time zone; with an hours counter here, plan against actual over the
// last 90 days offers a utilisation, saved only on "Use 82%".
//
//   position {id, name}   root: the asset opened (?root=), so a plan above it is never used
//   phone, headingRef, onClose, onDirty: TablePane's      onChanged(text): saved or ended

const STRIP_DAYS = 14;

// The strip's heading: which two weeks, their hours, and the steps to the two before or after (`onFrom`
// takes the first day, or null for today).
function StripHead({ days, today, onFrom }) {
  const [first, last] = [days[0].date, days[days.length - 1].date];
  const span = first === today ? "The next two weeks" : `${formatDate(first, { year: first.slice(0, 4) !== last.slice(0, 4) })} to ${formatDate(last)}`;
  return (
    <CardHeader level={3} spaced title={<>{span} · {hoursShort(days.reduce((t, d) => t + d.hours, 0))}</>}
                actions={(
                  <div className="cluster gap-1" role="group" aria-label="Which two weeks">
                    {first !== today && <button type="button" className="ghost sm" onClick={() => onFrom(null)}>Today</button>}
                    <IconButton size="sm" label="Two weeks earlier" onClick={() => onFrom(dayAfter(first, -STRIP_DAYS))}>‹</IconButton>
                    <IconButton size="sm" label="Two weeks later" onClick={() => onFrom(dayAfter(first, STRIP_DAYS))}>›</IconButton>
                  </div>
                )} />
  );
}

function Strip({ days }) {
  return (
    <ol className="op-strip" aria-label="Two weeks, day by day">
      {days.map((d) => (
        <li key={d.date} className="op-day">
          <span className="op-day-name text-muted sm">{formatDate(d.date, { weekday: true, year: false })}</span>
          <span className="op-bar" role="img" aria-label={`${hoursShort(d.hours)} on ${formatDate(d.date, { weekday: true })}`}>
            {d.runs.map((r, i) => (
              <span key={i} className={`op-run op-l-${r.layer}`} style={{ left: `${(r.from / 24) * 100}%`, width: `${((r.to - r.from) / 24) * 100}%` }} />
            ))}
            {d.spread > 0 && <span className="op-spread" style={{ width: `${Math.min(100, (d.spread / 24) * 100)}%` }} />}
          </span>
          <span className="op-day-hours">{hoursShort(d.hours)}</span>
        </li>
      ))}
    </ol>
  );
}

// What a plan's km (or cycles) come to: at a day, a week, a month and a year, to check it against what you know,
// and in each of the next 12 months, as the forecast by month will count it.
function UsePicture({ meter, today, name }) {
  const months = monthsOfUse(meter, today);
  const text = months.map((m) => formatNumber(m.amount, { sig: 3 }));
  const years = new Set(months.map((m) => m.month.slice(0, 4))).size;
  return (
    <figure className="m-0">
      <p className="op-text mt-0">{ratesOfUse(meter)}</p>
      <Plot label={`${meter.meter} in each of the next 12 months`} download={`${name}: ${meter.meter} a month`}
            data={[{ type: "bar", x: months.map((_, k) => k), y: months.map((m) => m.amount), marker: { color: ACCENT },
              text, textposition: "outside", cliponaxis: false,
              customdata: months.map((m, k) => `${formatMonth(m.month)}: ${text[k]} ${meter.meter}`), hovertemplate: "%{customdata}<extra></extra>" }]}
            layout={{ height: 220, bargap: 0.35, showlegend: false, uniformtext: { mode: "hide", minsize: 9 },
              xaxis: { tickmode: "array", tickvals: months.map((_, k) => k), ticktext: months.map((m) => formatMonth(m.month).split(" ")[0]),
                title: { text: years > 1 ? `${formatMonth(months[0].month)} to ${formatMonth(months[11].month)}` : `Month of ${months[0].month.slice(0, 4)}` } },
              yaxis: { title: { text: `${meter.meter} a month` }, rangemode: "tozero" } }} />
    </figure>
  );
}

function RunsBox({ label, hint, value, onChange, disabled }) {
  const file = useRef(null);
  const parsed = useMemo(() => parseRuns(value), [value]);
  const read = (e) => {
    const f = e.target.files?.[0];
    if (!f) return;
    f.text().then((text) => onChange(value.trim() ? `${value.trim()}\n${text}` : text));
    e.target.value = "";
  };
  return (
    <div className="op-runs">
      <label className="op-label" htmlFor="op-runs-text">{label}</label>
      <p className="text-muted op-hint">{hint}</p>
      <TextArea id="op-runs-text" rows={4} value={value} disabled={disabled} spellCheck={false} className="op-runs-text"
                placeholder={"For example:\n2026-11-14 12:31, 2026-11-15 03:27\n2026-11-15 12:30, 2026-11-16 03:30"}
                onChange={(e) => onChange(e.target.value)} />
      <div className="actions flex-nowrap gap-3">
        <button type="button" className="link" onClick={() => file.current?.click()} disabled={disabled}>Import a CSV…</button>
        <input ref={file} type="file" accept=".csv,.txt,text/csv,text/plain" hidden onChange={read} />
        <span className="text-muted sm">{parsed.runs.length ? `${parsed.runs.length} run${parsed.runs.length === 1 ? "" : "s"}` : ""}</span>
      </div>
    </div>
  );
}

function KindForm({ form, set, disabled }) {
  if (!form.kind) return null;
  if (form.kind === "continuous") return <p className="text-muted">It runs around the clock, every day.</p>;
  if (form.kind === "use") {
    return (
      <div className="op-col">
        <UseRow form={form} set={set} disabled={disabled} />
        <p className="text-muted op-hint">Every life and task in that unit goes on dates by this. Anything here that goes by hours is taken to run around the clock: if it doesn&apos;t, pick when it runs above and give the km under Other use.</p>
      </div>
    );
  }
  if (form.kind === "rate") {
    return (
      <div className="op-row">
        <span>About</span>
        <TextInput className="op-num" type="number" min="0" step="any" inputMode="decimal" value={form.rate.amount} disabled={disabled}
                   aria-label="Hours" onChange={(e) => set({ rate: { ...form.rate, amount: e.target.value } })} />
        <span>hours a</span>
        <Select className="op-per" value={form.rate.per} disabled={disabled} aria-label="Per"
                onChange={(e) => set({ rate: { ...form.rate, per: e.target.value } })}>
          {Object.keys(RATE_PER).map((p) => <option key={p} value={p}>{p}</option>)}
        </Select>
      </div>
    );
  }
  if (form.kind === "roster") {
    const r = form.roster;
    const put = (k) => (e) => set({ roster: { ...r, [k]: e.target.value } });
    return (
      <div className="op-col">
        <div className="op-row">
          <TextInput className="op-num" type="number" min="1" step="1" inputMode="numeric" value={r.on} onChange={put("on")} disabled={disabled} aria-label="Days on" />
          <span>days on,</span>
          <TextInput className="op-num" type="number" min="0" step="1" inputMode="numeric" value={r.off} onChange={put("off")} disabled={disabled} aria-label="Days off" />
          <span>days off,</span>
          <span>from</span>
          <TimeInput value={r.start} onChange={put("start")} disabled={disabled} aria-label="Start" />
          <span>to</span>
          <TimeInput value={r.stop} onChange={put("stop")} disabled={disabled} aria-label="Stop" />
        </div>
        <div className="op-row">
          <label htmlFor="op-anchor">First day on</label>
          <DateInput id="op-anchor" value={r.anchor} onChange={put("anchor")} disabled={disabled} />
        </div>
        <Overnight form={form} />
      </div>
    );
  }
  if (form.kind === "runs") {
    return <RunsBox label="Runs" hint="One run a line: when it goes on, then off. Paste from a spreadsheet (two columns) or import a CSV. It's off between them."
                    value={form.runs} onChange={(v) => set({ runs: v })} disabled={disabled} />;
  }
  const shifts = form.shifts;
  const put = (i, patch) => set({ shifts: shifts.map((s, j) => (j === i ? { ...s, ...patch } : s)) });
  return (
    <div className="op-col">
      {shifts.map((s, i) => (
        <fieldset key={i} className="op-shift">
          <legend className="sr-only">Shift {i + 1}</legend>
          <div className="cluster items-stretch gap-1" role="group" aria-label={`Shift ${i + 1}: days`}>
            {WEEKDAYS.map((d) => (
              <Checkbox key={d} className={"op-daybox" + (s.days.includes(d) ? " on" : "")} checked={s.days.includes(d)} disabled={disabled}
                        onChange={(e) => put(i, { days: e.target.checked ? [...s.days, d] : s.days.filter((x) => x !== d) })}
                        label={d.slice(0, 3)} />
            ))}
          </div>
          <div className="op-row">
            <TimeInput value={s.start} onChange={(e) => put(i, { start: e.target.value })} disabled={disabled} aria-label={`Shift ${i + 1}: start`} />
            <span>to</span>
            <TimeInput value={s.stop} onChange={(e) => put(i, { stop: e.target.value })} disabled={disabled} aria-label={`Shift ${i + 1}: stop`} />
            {shifts.length > 1 && (
              <button type="button" className="link" disabled={disabled} onClick={() => set({ shifts: shifts.filter((_, j) => j !== i) })}>Remove</button>
            )}
          </div>
        </fieldset>
      ))}
      <button type="button" className="link op-add" disabled={disabled}
              onClick={() => set({ shifts: [...shifts, { days: ["Saturday"], start: "08:00", stop: "12:00" }] })}>+ Add a shift</button>
      <Overnight form={form} />
    </div>
  );
}

// How it runs: the kind ("It runs": a repeating week, a roster, a rate, runs only, all the time) and its
// fields. The one way a plan's running is entered: Operations' plan pane and the forecast's unsaved
// what-if (ForecastTool) both use it, with SetRunsFirst. ``form`` is operatingPlan.js's formFromPlan.
// ``fresh``: no plan saved yet, so a picked kind's values are a starting point, said so.
export function PlanKind({ form, set, disabled, fresh = false }) {
  return (
    <>
      <div className="op-kinds" role="group" aria-labelledby="op-kinds-label">
        <span className="op-label" id="op-kinds-label">It runs</span>
        <ChoiceChips label="It runs" value={form.kind} disabled={disabled} className="op-kind-list"
                     options={PLAN_KINDS.map(([value, label, title]) => ({ value, label, title }))}
                     onChange={(k) => k && set({ kind: k, ...(k === "use" && !form.use.meter && !form.use.amount ? { use: { ...form.use, meter: "km" } } : {}) })} />
        {form.kind ? (
          <p className="text-muted op-hint">
            {PLAN_KINDS.find(([k]) => k === form.kind)?.[2]}.
            {fresh && form.kind !== "continuous" && form.kind !== "use" ? " The values below are a starting point: change them to how it runs." : ""}
          </p>
        ) : <p className="text-muted op-hint">Pick one to start.</p>}
      </div>
      <KindForm form={form} set={set} disabled={disabled} />
    </>
  );
}

// "About [3,220] [km] a [week]".
function UseRow({ form, set, disabled }) {
  const put = (patch) => set({ use: { ...form.use, ...patch } });
  return (
    <div className="op-row">
      <span>About</span>
      <TextInput className="op-num" type="number" min="0" step="any" inputMode="decimal" value={form.use.amount}
                 disabled={disabled} aria-label="How much" placeholder="e.g. 400"
                 onChange={(e) => put({ amount: e.target.value })} />
      <TextInput className="op-unit" value={form.use.meter} maxLength={24} disabled={disabled}
                 aria-label="Unit, such as km or cycles" placeholder="unit, e.g. km"
                 onChange={(e) => put({ meter: e.target.value })} />
      <span>a</span>
      <Select className="op-per" value={form.use.per} disabled={disabled} aria-label="Per"
              onChange={(e) => put({ per: e.target.value })}>
        {Object.keys(RATE_PER).map((p) => <option key={p} value={p}>{p}</option>)}
      </Select>
    </div>
  );
}

// Use that isn't time, at a rate (about 3,220 km a week): what lays a life in km or landings on dates. Entered
// here for the saved plan and for the forecast's unsaved what-if, as the rest of the plan is. With "Km or cycles"
// picked under It runs, that's where it's entered, so not again here.
export function OtherUse({ form, set, disabled }) {
  if (form.kind === "use") return null;
  return (
    <div className="op-kinds op-use" role="group" aria-labelledby="op-use-label">
      <span className="op-label" id="op-use-label">Other use <span className="field-opt">optional</span></span>
      <p className="text-muted op-hint op-text">Distance or counts it does in a day, week, month or year, so a life in km or cycles goes on dates: its forecasts, spares and ages.</p>
      <UseRow form={form} set={set} disabled={disabled} />
    </div>
  );
}

// Add runs on top (optional): runs known about (a campaign, a restart), laid over the plan above for
// their span; the plan runs before and after them.
export function SetRunsFirst({ form, set, disabled }) {
  if (form.kind === "runs" || form.kind === "use") return null;
  const add = (lines) => set({ specific: [form.specific.trim(), ...lines].filter(Boolean).join("\n") });
  return (
    <ResultDetails summary="Add runs on top (optional): a campaign or runs you know about" open={!!form.specific.trim()}>
      <EveryDay onAdd={add} disabled={disabled} />
      <RunsBox label="Runs on top of the plan" value={form.specific} onChange={(v) => set({ specific: v })} disabled={disabled}
               hint="A week of nights over the usual shifts, say: one run a line. From the start of the first run's day to the end of the last, they're all the running there is; before and after, the plan you picked above runs as usual, with no gap." />
    </ResultDetails>
  );
}

// The same run every day of a campaign ("Every day from 7 Dec to 20 Dec, 06:00 to 02:00"), added to the
// runs box as one line a day, so 14 runs aren't typed out one by one.
function EveryDay({ onAdd, disabled }) {
  const [v, setV] = useState({ from: "", to: "", start: "", stop: "" });
  const put = (k) => (e) => setV((x) => ({ ...x, [k]: e.target.value }));
  const got = dailyRuns(v);
  const ready = !!got.lines;
  const started = Object.values(v).some(Boolean);
  return (
    <div className="op-everyday stack gap-1" role="group" aria-label="The same run every day">
      <div className="op-row">
        <span>Every day from</span>
        <DateInput value={v.from} onChange={put("from")} disabled={disabled} aria-label="First day" />
        <span>to</span>
        <DateInput value={v.to} min={v.from || undefined} onChange={put("to")} disabled={disabled} aria-label="Last day" />
        <span>running</span>
        <TimeInput value={v.start} onChange={put("start")} disabled={disabled} aria-label="Each day's start" />
        <span>to</span>
        <TimeInput value={v.stop} onChange={put("stop")} disabled={disabled} aria-label="Each day's stop" />
        <button type="button" className="secondary sm" disabled={disabled || !ready}
                onClick={() => { onAdd(got.lines); setV({ from: "", to: "", start: "", stop: "" }); }}>
          {ready ? `Add ${formatCount(got.n)} run${got.n === 1 ? "" : "s"}` : "Add the runs"}
        </button>
      </div>
      {started && !ready && <p className="text-muted op-hint">{got.problem}</p>}
      {ready && v.stop < v.start && <p className="text-muted op-hint">Each run ends at {v.stop} the next morning.</p>}
    </div>
  );
}

// A stop before its start ends the next morning: said with the times entered, only when one does.
function Overnight({ form }) {
  const times = overnightTimes(form);
  if (!times.length) return <p className="text-muted op-hint">A stop time before the start time ends the next morning.</p>;
  return (
    <p className="text-muted op-hint">
      {times.map(([a, b]) => `${a} to ${b}`).join(" and ")} {times.length === 1 ? "runs" : "run"} past midnight, ending the next morning.
    </p>
  );
}

// "4,296 h in 12 months", the total of the bars under it.
const yearHours = (months) => `${hoursShort(months.reduce((t, m) => t + m.hours, 0))} in ${months.length} months`;
// "The 14 set runs", "3 of the 14 set runs".
const runsSaid = ({ n, of }) => (n === of ? `The ${of === 1 ? "set run" : `${formatCount(of)} set runs`}` : `${formatCount(n)} of the ${formatCount(of)} set runs`);

const STATUS = { current: "Running now", planned: "From", ended: "Ended" };

export default function OperatingPlanPane({ position, root = null, phone = false, headingRef = null, onClose, onDirty, onChanged,
  readOnly = null, title = "Operating plan", clearText = null, children = null }) {
  const zones = useMemo(() => timeZoneOptions(), []);
  const confirm = useConfirm();
  const today = workspaceToday();
  const [data, setData] = useState(null);
  const [error, setError] = useState(null);
  const [form, setForm] = useState(null);
  const [saving, setSaving] = useState(false);
  const [failed, setFailed] = useState(null);
  const [n, setN] = useState(0);
  // The two weeks on the strip, when they aren't the ones it opens on: the saved plan's come from the
  // server (its real hours), the preview's are worked out here.
  const [stripFrom, setStripFrom] = useState(null);
  const [strip, setStrip] = useState(null);
  useEffect(() => {
    if (!stripFrom || form) return undefined;
    let live = true;
    getOperatingPlan("position", position.id, root, stripFrom).then((d) => live && setStrip({ from: stripFrom, days: d.days }), () => {});
    return () => { live = false; };
  }, [stripFrom, form === null, position.id, root, n]); // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    let live = true;
    getOperatingPlan("position", position.id, root).then((d) => {
      if (!live) return;
      setData(d);
      // No plan here or above: the form is open but empty (nothing picked), so the first plan is a
      // few clicks away and nothing looks saved before it is.
      if (!d.plan && !readOnly) setForm((f) => f || formFromPlan(null, d.today || today));
    }, (e) => live && setError(e));
    return () => { live = false; };
  }, [position.id, root, n]); // eslint-disable-line react-hooks/exhaustive-deps

  // The form opens at its first question, wherever the plan had been read down to.
  const body = useRef(null);
  useEffect(() => { body.current?.scrollTo({ top: 0 }); }, [form === null]); // eslint-disable-line react-hooks/exhaustive-deps

  const edit = (f) => { if (!f !== !form) setStripFrom(null); setForm(f); setFailed(null); onDirty?.(!!f); };
  const set = (patch) => edit({ ...form, ...patch });
  const built = form ? planFromForm(form) : null;
  const preview = built?.plan || null;
  const now = data?.today || today;
  const said = preview ? JSON.stringify([preview, form.from]) : "";
  // A rate in km or cycles alone says nothing of its hours: no months or strip of them.
  const byHours = !!preview && !onlyByUse(preview);
  const months = useMemo(() => (byHours ? hoursByMonth(preview, { from: form.from, today: now }) : null), [said, now]); // eslint-disable-line react-hooks/exhaustive-deps
  const days = byHours ? hoursByDay(preview, stripFrom || stripStart(preview, { from: form.from, today: now }), STRIP_DAYS) : null;
  const week = preview ? typicalWeek(preview) : null;
  const early = preview ? runsBefore(preview, form.from || now) : null;

  const save = async () => {
    if (!preview) return;
    setSaving(true);
    setFailed(null);
    try {
      await setOperatingPlan(position.id, { plan: preview, name: form.name.trim(), from: form.from || null, time_zone: form.timeZone || null });
      edit(null);
      setN((x) => x + 1);
      onChanged?.(`Saved how ${position.name} runs: ${dutyWords(preview)}.`);
    } catch (e) {
      setFailed(saveErrorText(e, { offline: navigator.onLine === false }));
    } finally {
      setSaving(false);
    }
  };
  // Plan against actual's proposal, saved only when asked: the same plan with that utilisation.
  const applyUtilisation = async (utilisation) => {
    setSaving(true);
    setFailed(null);
    try {
      await setOperatingPlan(position.id, { plan: { ...data.plan.plan, utilisation }, name: data.plan.name || "", time_zone: data.plan.time_zone || null });
      setN((x) => x + 1);
      onChanged?.(`${position.name}'s plan now counts ${Math.round(utilisation * 100)}% of its planned hours.`);
    } catch (e) {
      setFailed(saveErrorText(e, { offline: navigator.onLine === false }));
    } finally {
      setSaving(false);
    }
  };
  const end = async () => {
    const ok = await confirm({
      title: clearText ? `${clearText}?` : "End this plan?",
      body: `${position.name} stops running to its own plan from today, and runs to the plan above it (if any) again. Its plan stays in the history.`,
      confirmLabel: clearText || "End the plan", pendingLabel: "Ending…", failedWhat: "end it",
      run: () => endOperatingPlan(position.id).then(() => true),
    });
    if (ok) { setN((x) => x + 1); onChanged?.(`Ended ${position.name}'s own operating plan.`); }
  };

  const plan = data?.plan;
  const own = plan && !data.inherited_from;
  const booked = plan ? bookedRuns(plan.plan) : null;
  const savedDays = (stripFrom && strip?.from === stripFrom ? strip.days : null) || data?.days || [];
  return (
    <TablePane title={title} subject={position.name} phone={phone} busy={saving} headingRef={headingRef} onClose={onClose}
               className="op-pane" actions={<ShowMe help={{ guide: "operating-plans-and-how-often" }} asHelp />}>
      <div className="op-body" ref={body}>
        {error && <LoadFailed what="Couldn't load the operating plan." error={error} />}
        {!data && !error && <Loading />}
        {data && !form && (
          <section className="op-now" aria-label="How it runs now">
            {plan ? (
              <>
                <p className="op-answer">
                  {/* A fleet that counts in km reads its km first, then when it runs and its hours. */}
                  {onlyByUse(plan.plan) ? <strong>{otherUseWords(plan.plan)}</strong>
                    : otherUseWords(plan.plan) ? <><strong>{otherUseWords(plan.plan)}</strong> · {planWords(plan.plan, { use: false })}</> : <strong>{planWords(plan.plan)}</strong>}
                  {plan.hours_per_week != null && !onlyByUse(plan.plan) && <> · {hoursWords(plan.hours_per_week)}</>}
                </p>
                {data.inherited_from ? (
                  <p className="text-muted">From {data.inherited_from.name}: it has no plan of its own, so it runs as that does.</p>
                ) : (
                  <p className="text-muted">Its own plan, since {formatDate(plan.from)}{plan.name ? ` (${plan.name})` : ""}.{onlyByUse(plan.plan) ? "" : ` Times are ${plan.time_zone || "the site's"} clock times.`}</p>
                )}
                {plan.plan.meters?.length > 0 && <UsePicture meter={plan.plan.meters[0]} today={data.today || today} name={position.name} />}
                {onlyByUse(plan.plan) && <p className="text-muted">Its {plan.plan.meters.map((m) => m.meter).join(" or ")} go on dates by this rate. Anything here that goes by hours is taken to run around the clock.</p>}
                {booked && (
                  <p>Set runs: {bookedWords(plan.plan, (d) => formatDate(d))} · <button type="button" className="link" onClick={() => setStripFrom(booked.from)}>Show them</button></p>
                )}
                {data.months?.length > 0 && !onlyByUse(plan.plan) && (
                  <>
                    <CardHeader level={3} spaced title={`Hours each month · ${yearHours(data.months)}`} subtitle={`By the plan, from ${formatDate(data.months[0].start)}${data.months[0].start < now ? ", the days gone included" : ""}`} />
                    <MonthHours months={data.months} />
                  </>
                )}
                {savedDays.length > 0 && !onlyByUse(plan.plan) && (
                  <>
                    <StripHead days={savedDays} today={now} onFrom={setStripFrom} />
                    <Strip days={savedDays} />
                    <p className="text-muted">Real hours in {plan.time_zone || "the site's"} time{data.hours_basis ? `: ${data.hours_basis}` : ""}. Tasks counted in hours go on dates from these, with an hours counter there or above.{plan.plan.meters?.length ? ` A life in ${plan.plan.meters.map((m) => m.meter).join(" or ")} goes on dates by that rate instead.` : ""}</p>
                  </>
                )}
                {data.against_actual && (
                  <section className="op-actual" aria-label="Plan against actual">
                    <CardHeader level={3} spaced title="Plan against actual" />
                    <p>{data.against_actual.text}</p>
                    {data.against_actual.proposal && (
                      own && !readOnly ? (
                        <p className="op-row op-wrap">
                          <span className="text-muted">{data.against_actual.proposal.text}</span>
                          <button type="button" className="secondary sm" disabled={saving} onClick={() => applyUtilisation(data.against_actual.proposal.utilisation)}>
                            Use {Math.round(data.against_actual.proposal.utilisation * 100)}%
                          </button>
                        </p>
                      ) : (
                        <p className="text-muted">The plan is {data.inherited_from ? `${data.inherited_from.name}'s` : "not its own"}: give this its own plan to set how much of it runs here.</p>
                      )
                    )}
                  </section>
                )}
                {failed && <p className="field-error" role="alert">{failed}</p>}
                {!readOnly && (
                  <div className="op-actions">
                    <button type="button" className="secondary" onClick={() => edit({ ...formFromPlan(plan, data.today || today), name: own ? plan.name : "" })}>
                      {own ? "Change it" : "Give this its own plan"}
                    </button>
                    {own && <button type="button" className="link td-danger" onClick={end}>{clearText ? `${clearText}…` : "End this plan…"}</button>}
                  </div>
                )}
              </>
            ) : (
              <EmptyState inline>No operating plan here or above it.</EmptyState>
            )}
          </section>
        )}
        {form && (
          <form className="op-form" onSubmit={(e) => { e.preventDefault(); save(); }}>
            <div className="op-inputs">
              {!plan && (
                <>
                  <p className="op-answer op-text"><strong>No operating plan here or above it.</strong></p>
                  <p className="text-muted op-text">Say how {position.name} runs. Forecasts and lives in hours, km or cycles go on dates from it, and tasks counted in hours that have an hours counter. Nothing is saved until you press Save.</p>
                </>
              )}
              {plan && data.inherited_from && <p className="text-muted op-text">Starting from {data.inherited_from.name}&apos;s plan: change what differs here.</p>}
              <PlanKind form={form} set={set} disabled={saving} fresh={!plan} />
              <OtherUse form={form} set={set} disabled={saving} />
              <SetRunsFirst form={form} set={set} disabled={saving} />
              <div className="op-meta">
                <label htmlFor="op-from">From</label>
                <DateInput id="op-from" value={form.from} min={own ? plan.from : undefined} onChange={(e) => set({ from: e.target.value })} disabled={saving} />
                <label htmlFor="op-zone">Time zone</label>
                <Select id="op-zone" className="op-per" value={form.timeZone} disabled={saving} onChange={(e) => set({ timeZone: e.target.value })}>
                  <option value="">{`The workspace's (${workspaceTimeZone() || "UTC"})`}</option>
                  {(form.timeZone && !zones.includes(form.timeZone) ? [form.timeZone, ...zones] : zones).map((z) => <option key={z} value={z}>{z}</option>)}
                </Select>
                <label htmlFor="op-name">Name <span className="field-opt">optional</span></label>
                <TextInput id="op-name" className="op-name" value={form.name} maxLength={200} placeholder="e.g. Winter timetable" onChange={(e) => set({ name: e.target.value })} disabled={saving} />
              </div>
            </div>
            {built?.empty ? null : built?.problem ? <p className="field-error op-result" role="alert">{built.problem}</p> : (
              <section className="op-preview op-result" aria-live="polite" aria-label="What it comes to">
                {!plan && <p className="text-muted sm">Not saved yet: a preview of what you&apos;ve entered.</p>}
                <ReadsAs>{dutyWords(preview)}</ReadsAs>
                {preview.meters?.length > 0 && <UsePicture meter={preview.meters[0]} today={data?.today || today} name={position.name} />}
                {!onlyByUse(preview) && <><p className="op-answer">
                  {otherUseWords(preview) && <><strong>{otherUseWords(preview)}</strong>{" · "}</>}
                  <strong>{week != null ? hoursWords(week)[0].toUpperCase() + hoursWords(week).slice(1) : "Runs only when listed"}</strong>
                </p>
                <CardHeader level={3} spaced title={`Hours each month · ${yearHours(months)}`} subtitle={`From ${formatDate(months[0].start)}`} />
                {early && (
                  <Callout tone="warning" role="status">
                    {own ? `${runsSaid(early)} before ${formatDate(form.from)} ${early.n === 1 ? "stays" : "stay"} with the plan this one follows.`
                      : `${runsSaid(early)} ${early.n === 1 ? "starts" : "start"} before From, ${formatDate(form.from || now)}, and ${early.n === 1 ? "isn't" : "aren't"} counted.`}
                    {!own && <> <button type="button" className="link" disabled={saving} onClick={() => set({ from: early.first })}>Start from {formatDate(early.first)}</button></>}
                  </Callout>
                )}
                <MonthHours months={months} />
                <StripHead days={days} today={now} onFrom={setStripFrom} />
                <Strip days={days} />
                <Legend label="Key to the strip" items={[
                  { label: "set runs", shape: "bar", color: "var(--accent)" },
                  { label: "the plan", shape: "bar", color: "color-mix(in srgb, var(--accent) 55%, transparent)" },
                  form.kind === "rate" && { label: "a rate, spread over the day", shape: "bar", className: "op-spread-key" },
                ]} />
                <p className="text-muted op-text">A quick preview in clock hours; once saved, the hours are worked out in the site&apos;s time zone (daylight saving counted).</p></>}
              </section>
            )}
            <div className="op-actions">
              {failed && <p className="field-error" role="alert">{failed}</p>}
              <button type="submit" disabled={saving || !!built?.problem}>{saving ? "Saving…" : "Save"}</button>
              {/* Nothing picked under It runs, at the top and often out of sight: said here, where the greyed Save is. */}
              {built?.empty && <Reason>{form.kind ? built.problem : "Pick how it runs, at the top, to save."}</Reason>}
              {built?.empty && !form.kind && Number(form.use.amount) > 0 && (
                <button type="button" className="link" onClick={() => set({ kind: "continuous" })}>It runs all the time</button>
              )}
              {plan && <button type="button" className="secondary" onClick={() => edit(null)} disabled={saving}>Cancel</button>}
            </div>
          </form>
        )}
        {data?.own?.length > 0 && !form && (
          <section className="op-history" aria-label="Its plans">
            <CardHeader level={3} spaced title="Its own plans" />
            <ul className="td-rows">
              {[...data.own].reverse().map((p) => (
                <li key={p.id} className="op-hist-row">
                  <span>{dutyWords(p.plan)}</span>
                  <span className="text-muted sm">
                    {p.status === "planned" ? `From ${formatDate(p.from)}` : `${formatDate(p.from)} to ${p.until ? formatDate(p.until) : "now"}`}
                    {p.status === "current" ? ` · ${STATUS.current}` : ""}
                  </span>
                </li>
              ))}
            </ul>
          </section>
        )}
        {children}
      </div>
    </TablePane>
  );
}
