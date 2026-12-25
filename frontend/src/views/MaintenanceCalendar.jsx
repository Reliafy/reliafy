import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useNavigate, useSearchParams } from "react-router-dom";
import { getMaintenanceTree, listMaintenanceLocations, updateWorkOrder } from "../api.js";
import CalendarDays from "../components/calendar/CalendarDays.jsx";
import { PlanJobDialog, WholeDay, wholeDay } from "../components/calendar/CalendarDialogs.jsx";
import CalendarEntry from "../components/calendar/CalendarEntry.jsx";
import WorkAhead from "../components/calendar/WorkAhead.jsx";
import { useCalendarDays, useMoving, useNarrow } from "../components/calendar/useCalendar.js";
import LoadFailed from "../components/LoadFailed.jsx";
import { ViewOnlyNote, useViewOnly } from "../components/MaintenanceDoor.jsx";
import { today as workspaceToday } from "../components/MaintenanceParts.jsx";
import { usePeople } from "../components/PeopleParts.jsx";
import { ListFilter, SectionHeader, SectionToolbar } from "../components/SectionPage.jsx";
import { MoveVisitDialog } from "../components/VisitMoves.jsx";
import Button from "../components/ui/Button.jsx";
import IconButton from "../components/ui/IconButton.jsx";
import { Cluster } from "../components/ui/Layout.jsx";
import Section from "../components/ui/Section.jsx";
import SegmentedControl from "../components/ui/SegmentedControl.jsx";
import Tabs, { panelId, tabId } from "../components/ui/Tabs.jsx";
import Toast from "../components/ui/Toast.jsx";
import { saveErrorText } from "../confirm.js";
import { formatDate } from "../dates.js";
import { sheetsPath } from "../jobSheet.js";
import {
  CARRY_HELP, FILTERS, PER_DAY, PER_STRIP, TABS, VIEWS, canMove, canStepBack, carriedTo, carryText, countLine, entryKey, entryName, moreText, plannedText,
  plusDays, rangeOf, rangeTitle, readCalendar, stepOf, stripsOf, withJobOn,
} from "../maintenanceCalendar.js";
import { planChoices } from "../maintenancePlans.js";
import { CALENDAR_LABEL } from "../navigation.js";
import "./Maintenance.css";
import "../components/calendar/Calendar.css";

const HELP = { guide: "maintenance-calendar" };
// Seven days side by side, each wide enough for a name.
const GRID_WIDTH = 700;

// Maintenance › Calendar: the open jobs and coming visits on their days, and (Work ahead) the hours each week
// needs. A job is moved by planning it for another day, a visit by deferring it: dragged, picked up from the
// keyboard, or from its menu. The dates are the plan's own; nothing here works one out.
export default function MaintenanceCalendar() {
  const [params, setParams] = useSearchParams();
  const today = workspaceToday();
  const { tab, view, day, narrow: asked } = readCalendar(params, today);
  const narrowKey = JSON.stringify(asked);
  const narrow = useMemo(() => JSON.parse(narrowKey), [narrowKey]);
  const viewOnly = useViewOnly();
  const [said, setSaid] = useState(null); // {text, tone?, action?}
  const [has, setHas] = useState({}); // what the work there can be narrowed to: {trades, people, priorities}
  const [subjects, setSubjects] = useState([]);
  const team = usePeople();
  useEffect(() => {
    let live = true;
    Promise.all([getMaintenanceTree(), listMaintenanceLocations()])
      .then(([t, l]) => live && setSubjects(planChoices(t.positions.filter((p) => !p.parent_id), l.locations)))
      .catch(() => {}); // the page works without the asset filter's choices
    return () => { live = false; };
  }, []);
  const go = useCallback((change) => setParams((was) => {
    const next = new URLSearchParams(was);
    Object.entries(change).forEach(([k, v]) => (v ? next.set(k, v) : next.delete(k)));
    return next;
  }, { replace: true }), [setParams]);
  const filters = <CalendarFilters narrow={narrow} choices={{ ...has, subjects, team }} onChange={(key, value) => go({ [key]: value })} />;
  const shared = { narrow, filters, viewOnly, onChoices: setHas };
  return (
    <div className="app">
      <SectionHeader section="maintenance" title={CALENDAR_LABEL} help={HELP}
        purpose="The jobs and visits on each day, and the hours each week needs." />
      <ViewOnlyNote />
      <Tabs tabs={TABS} value={tab} onChange={(t) => go({ tab: t === "ahead" ? t : "" })} label="The calendar and the weeks ahead" idPrefix="calendar" />
      <div role="tabpanel" id={panelId("calendar")} aria-labelledby={tabId("calendar", tab)}>
        {tab === "ahead" ? <WorkAhead {...shared} onSaid={(text) => setSaid({ text })} />
          : <Days {...shared} view={view} day={day} today={today} go={go} onSaid={setSaid} />}
      </div>
      {said && <Toast key={said.text} message={said.text} tone={said.tone} action={said.action} onClose={() => setSaid(null)} />}
    </div>
  );
}

// The page's filters: one drop-down for each of FILTERS (maintenanceCalendar.js), where a new one is added.
function CalendarFilters({ narrow, choices, onChange }) {
  return FILTERS.map((f) => {
    const options = f.choices(choices, narrow[f.key]);
    // A filter in the address shows even before its choices are read, so it can be taken off.
    if (!options.length && !narrow[f.key]) return null;
    const known = options.some((o) => o.value === narrow[f.key]);
    const shown = known ? options : [...(options.length ? options : [{ value: "", label: "Everything" }]), { value: narrow[f.key], label: f.key === "on" ? "One asset or place" : narrow[f.key] }];
    return <ListFilter key={f.key} label={f.label} searchable={f.searchable} value={narrow[f.key]} onChange={(v) => onChange(f.key, v)} options={shown} />;
  });
}

function Days({ view, day, today, narrow, filters, viewOnly, go, onChoices, onSaid }) {
  const navigate = useNavigate();
  const box = useRef(null);
  const list = useNarrow(box, GRID_WIDTH);
  const range = rangeOf(view, day, { list, today });
  const { read, error, busy, reload, setRead } = useCalendarDays({ ...range, perDay: PER_DAY[list ? "list" : view], ...narrow });
  const [modal, setModal] = useState(null); // {plan: entry} | {visit: entry, what, to?} | {whole}
  const [spoken, say] = useState("");
  useEffect(() => { if (read) onChoices({ trades: read.trades, people: read.people, priorities: read.priorities }); }, [read, onChoices]);

  const done = (text) => { setModal(null); onSaid({ text }); reload(); };
  // A job is planned as it lands; a refusal, or a change sent for approval, puts it back where it was.
  const plan = async (e, to) => {
    if (to && read) setRead(withJobOn(read, e, to));
    try {
      await updateWorkOrder(e.id, { planned_for: to });
      onSaid({ text: plannedText(e, to), action: { label: "Undo", onSelect: () => plan({ ...e, on: to, planned_for: to }, e.planned_for || "") } });
    } catch (err) {
      onSaid({ text: err?.sentForApproval ? err.message : `Couldn't plan ${entryName(e)}: ${saveErrorText(err, { offline: navigator.onLine === false })}`,
               tone: err?.sentForApproval ? null : "danger" });
    }
    reload();
  };
  const moving = useMoving({
    today, range, next: carriedTo, say, refuse: (why) => onSaid({ text: why }), words: (e, to) => carryText(e, to, today),
    canMove: (e, to) => canMove(e, to, today),
    put: (e, to) => (e.kind === "job" ? plan(e, to) : setModal({ visit: e, what: "defer", to })),
  });
  const board = {
    today, viewOnly, open: navigate, skip: (e) => setModal({ visit: e, what: "skip" }),
    move: (e) => setModal(e.kind === "job" ? { plan: e } : { visit: e, what: "defer" }),
    drag: list || viewOnly ? null : moving.drag, carry: list || viewOnly ? null : { ...moving.carry, help: "calendar-carry" },
  };
  // The days on show, empty until their answer comes, so stepping through months doesn't move the page.
  const known = new Map((read?.days || []).map((d) => [d.on, d]));
  const days = [];
  for (let on = range.start; on <= range.end; on = plusDays(on, 1)) days.push(known.get(on) || { on, off: null, shutdowns: [], count: 0, entries: [] });
  const fresh = known.has(range.start) && known.has(range.end);
  const steps = (
    <Cluster gap={2} className="cal-steps">
      <IconButton label={`The ${view} before`} variant="secondary" disabled={!canStepBack(view, day, today)} onClick={() => go({ day: stepOf(view, day, -1) })}>‹</IconButton>
      <Button variant="secondary" onClick={() => go({ day: "" })}>Today</Button>
      <IconButton label={`The ${view} after`} variant="secondary" onClick={() => go({ day: stepOf(view, day, 1) })}>›</IconButton>
      <SegmentedControl label="Show" options={VIEWS} value={view} onChange={(v) => go({ view: v === "week" ? v : "" })} />
      {view === "week" && (
        <Button variant="secondary" onClick={() => navigate(sheetsPath({ ...range, ...narrow }), { state: { back: `${window.location.pathname}${window.location.search}` } })}>Print…</Button>
      )}
    </Cluster>
  );
  return (
    <div ref={box} className="cal">
      <SectionToolbar className="maint-filters" count={error ? null : fresh ? countLine(read) : "Loading…"}>{filters}</SectionToolbar>
      {error ? <LoadFailed what="Couldn't load the calendar." error={error} onRetry={reload} /> : (
        <>
          {read && stripsOf(read).map((s) => <Strip key={s.id} strip={s} board={board} list={list} onMore={() => setModal({ whole: { title: s.title, strip: s.id } })} />)}
          <Section className="ruled" title={rangeTitle(view, day)} headingLevel={2} aside={steps}>
            <CalendarDays days={days} view={view} list={list} board={board} busy={busy || !fresh} onMore={(d) => setModal({ whole: wholeDay(d) })} />
          </Section>
          {read?.until && range.end > read.until && <p className="text-muted sm">Visits are worked out to {formatDate(read.until)}, a year ahead.</p>}
          <p className="text-muted sm cal-key"><span className="cal-job">Job</span> <span className="cal-visit">Visit with no job yet</span>{board.drag && " Drag a job to plan it, or a visit to defer it."}</p>
        </>
      )}
      <span id="calendar-carry" hidden>{CARRY_HELP}</span>
      <span className="sr-only" role="status">{spoken}</span>
      {modal?.plan && <PlanJobDialog entry={modal.plan} today={today} save={(to) => updateWorkOrder(modal.plan.id, { planned_for: to })} onClose={() => setModal(null)} onDone={done} />}
      {modal?.visit && <MoveVisitDialog targetId={modal.visit.id} name={modal.visit.name} what={modal.what} to={modal.to} onClose={() => setModal(null)} onDone={done} />}
      {modal?.whole && <WholeDay what={modal.whole} narrow={narrow} board={board} onClose={() => setModal(null)} />}
    </div>
  );
}

// Work on no day of the calendar: late, or with no date. The first few, then the rest in a dialog.
function Strip({ strip, board, list, onMore }) {
  const entries = strip.entries.slice(0, PER_STRIP);
  const more = moreText(strip.count, entries.length);
  return (
    <Section className="ruled cal-strip" title={strip.id === "late" ? <span className="maint-overdue">{strip.title}</span> : strip.title} label={strip.title}
             count={strip.count} headingLevel={2}>
      <ul className={list ? "cal-entries" : "cal-entries cal-row"}>{entries.map((e) => <CalendarEntry key={entryKey(e)} entry={e} board={board} line={list} />)}</ul>
      {more && <Button variant="link" size="sm" className="quiet" onClick={onMore}>{more}</Button>}
    </Section>
  );
}
