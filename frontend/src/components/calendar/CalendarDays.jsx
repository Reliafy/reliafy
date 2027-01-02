import { WEEKDAYS, canMove, dayLabel, dayNote, entryKey, listedDays, moreText, shutdownText, weeksOf } from "../../maintenanceCalendar.js";
import { formatDate } from "../../dates.js";
import Button from "../ui/Button.jsx";
import Chip from "../ui/Chip.jsx";
import EmptyState from "../ui/EmptyState.jsx";
import Section from "../ui/Section.jsx";
import CalendarEntry from "./CalendarEntry.jsx";

// The days of a month or a week: a grid of whole weeks, or (`list`: a phone, a narrow page) the days with
// something on them one under another.
//
//   days    the days to draw, each {on, off, shutdowns, count, entries}
//   board   what the page does with an entry (CalendarEntry.jsx), with drag: {entry, over, enter(day), put(day)}
//           and carry: {entry, to}; both say which day an entry is over
//   onMore  (day) the whole of a day that lists only its first few
export default function CalendarDays({ days, view, list, board, busy, onMore }) {
  if (list) return <DayList days={days} board={board} busy={busy} onMore={onMore} />;
  return (
    <div className={`cal-grid cal-${view}`} aria-busy={busy || undefined}
         onDragLeave={(ev) => { if (!ev.currentTarget.contains(ev.relatedTarget)) board.drag?.enter(null); }}>
      <table>
        <thead><tr>{WEEKDAYS.map((d) => <th key={d} scope="col" className="text-muted xs">{d}</th>)}</tr></thead>
        <tbody>
          {weeksOf(days).map((week) => (
            <tr key={week[0].on}>{week.map((d) => <DayCell key={d.on} day={d} board={board} onMore={onMore} small={view === "month"} />)}</tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

// The entry over a day (dragged or carried), and whether it can go there.
function over(board, day) {
  const e = board.drag?.over === day ? board.drag.entry : board.carry?.to === day ? board.carry.entry : null;
  if (!e || e.on === day) return "";
  return canMove(e, day, board.today).ok ? "is-target" : "is-refused";
}

function DayCell({ day: d, board, onMore, small }) {
  const { drag, today } = board;
  const classes = ["cal-day", d.off && "is-off", d.on < today && "is-past", d.on === today && "is-today",
    drag?.entry && !canMove(drag.entry, d.on, today).ok && "is-shut", over(board, d.on)];
  return (
    <td className={classes.filter(Boolean).join(" ")} data-day={d.on}
        onDragOver={(ev) => {
          if (!drag?.entry) return;
          drag.enter(d.on);
          if (canMove(drag.entry, d.on, today).ok) { ev.preventDefault(); ev.dataTransfer.dropEffect = "move"; }
        }}
        onDrop={(ev) => { if (drag?.entry) { ev.preventDefault(); drag.put(d.on); } }}>
      <div className="cal-day-head">
        <span className={d.on < today ? "cal-day-number text-muted xs" : "cal-day-number"}><span aria-hidden="true">{formatDate(d.on, { year: false }).replace(/^(?!1 )(\d+) .*/, "$1")}</span>
          <span className="sr-only">{dayLabel(d.on)}</span></span>
        <span className="cal-day-note text-muted xs">{dayNote(d, today)}</span>
      </div>
      <DayBody day={d} board={board} onMore={onMore} small={small} />
    </td>
  );
}

function DayBody({ day: d, board, onMore, line = false, small = false }) {
  const more = moreText(d.count, d.entries.length);
  return (
    <>
      {d.shutdowns.map((s) => <Chip key={s.id} tone="warning" className="cal-shutdown" title={shutdownText(s)}>{shutdownText(s)}</Chip>)}
      {d.entries.length > 0 && (
        <ul className="cal-entries">{d.entries.map((e) => <CalendarEntry key={entryKey(e)} entry={e} board={board} line={line} small={small} />)}</ul>
      )}
      {more && <Button variant="link" size="sm" className="quiet" onClick={() => onMore(d)} aria-label={`${more} on ${dayLabel(d.on)}`}>{more}</Button>}
    </>
  );
}

function DayList({ days, board, busy, onMore }) {
  const shown = listedDays(days, board.today);
  if (!shown.some((d) => d.count) && !busy) return <EmptyState inline>Nothing on these days.</EmptyState>;
  return (
    <ol className="cal-list" aria-busy={busy || undefined}>
      {shown.map((d) => (
        <li key={d.on}>
          <Section title={dayLabel(d.on)} aside={<span className="text-muted sm">{dayNote(d, board.today)}</span>}>
            <DayBody day={d} board={board} onMore={onMore} line />
          </Section>
        </li>
      ))}
    </ol>
  );
}
