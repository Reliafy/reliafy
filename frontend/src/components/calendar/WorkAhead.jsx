import { useCallback, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { getWorkAhead } from "../../api.js";
import {
  CALENDAR_PATH, WEEKS_AHEAD, cellText, daysOffText, leftOutText, loadText, noHoursText, notComparedText, overText, tradeName, weekCell, weekText,
} from "../../maintenanceCalendar.js";
import usePhone from "../../usePhone.js";
import LoadFailed from "../LoadFailed.jsx";
import { ListFilter, SectionToolbar } from "../SectionPage.jsx";
import Button from "../ui/Button.jsx";
import Chip from "../ui/Chip.jsx";
import EmptyState from "../ui/EmptyState.jsx";
import Loading from "../ui/Loading.jsx";
import { TradeHoursDialog } from "./CalendarDialogs.jsx";

// The hours each week needs, by trade, against the hours each trade has, so a week with too much on it shows.
//   narrow, filters  the page's filters: what's asked for, and their drop-downs
//   onChoices({trades, people, priorities})  what the work there can be narrowed to, for the filters
export default function WorkAhead({ narrow, filters, onChoices, viewOnly, onSaid }) {
  const [weeks, setWeeks] = useState(WEEKS_AHEAD[0]);
  const [data, setData] = useState(null);
  const [error, setError] = useState(null);
  const [setting, setSetting] = useState(false);
  const phone = usePhone();
  const load = useCallback(() => {
    let live = true;
    setError(null);
    getWorkAhead({ weeks, ...narrow }).then((d) => { if (live) { setData(d); onChoices({ ...d, trades: d.trades.map((t) => t.trade).filter(Boolean) }); } },
      (e) => live && setError(e));
    return () => { live = false; };
  }, [weeks, narrow, onChoices]);
  useEffect(() => load(), [load]);
  if (error) return <LoadFailed what="Couldn't work out the weeks ahead." error={error} onRetry={load} />;
  const trades = data ? data.trades : [];
  const Weeks = phone ? WeekCards : WeekTable;
  return (
    <>
      <SectionToolbar className="maint-filters" count={data ? null : "Adding up the weeks…"}>
        {filters}
        <ListFilter label="How far ahead" value={weeks} onChange={(v) => setWeeks(Number(v))} options={WEEKS_AHEAD.map((n) => ({ value: n, label: `${n} weeks` }))} />
        {trades.some((t) => t.trade) && <Button variant="secondary" disabled={!!viewOnly} onClick={() => setSetting(true)}>Hours available…</Button>}
      </SectionToolbar>
      {!data ? <Loading card /> : !trades.length && data.weeks.every((w) => !w.jobs && !w.visits) ? (
        <EmptyState inline>No jobs or visits in these weeks.</EmptyState>
      ) : <Weeks weeks={data.weeks} trades={trades.map((t) => t.trade)} narrow={narrow} />}
      {data && [leftOutText(data), notComparedText(data, narrow)].filter(Boolean).map((t) => <p key={t} className="text-muted sm">{t}</p>)}
      {setting && <TradeHoursDialog trades={trades} onClose={() => setSetting(false)} onDone={(text) => { setSetting(false); onSaid(text); load(); }} />}
    </>
  );
}

function weekPath(week, narrow) {
  const q = new URLSearchParams({ view: "week", day: week.from, ...Object.fromEntries(Object.entries(narrow).filter(([, v]) => v)) });
  return `${CALENDAR_PATH}?${q}`;
}
const Load = ({ week: w }) => [loadText(w), noHoursText(w), daysOffText(w)].filter(Boolean).map((t, i) => <div key={t} className={i ? "text-muted sm" : undefined}>{t}</div>);

function Need({ cell }) {
  if (!cell.need && cell.has == null) return <span className="text-muted">0 h</span>;
  return <>{cellText(cell)}{cell.over > 0 && <> <Chip tone="danger">{overText(cell)}</Chip></>}</>;
}

function WeekTable({ weeks, trades, narrow }) {
  return (
    <div className="lib maint-scroll"><table className="table">
      <thead><tr><th>Week</th><th>Work</th>{trades.map((t) => <th key={t} className="num">{tradeName(t)}</th>)}</tr></thead>
      <tbody>{weeks.map((w) => (
        <tr key={w.from}>
          <td className="maint-nowrap"><Link to={weekPath(w, narrow)}>{weekText(w)}</Link></td>
          <td><Load week={w} /></td>
          {trades.map((t) => <td key={t} className="num maint-nowrap"><Need cell={weekCell(w, t)} /></td>)}
        </tr>
      ))}</tbody>
    </table></div>
  );
}

function WeekCards({ weeks, trades, narrow }) {
  return (
    <ul className="maint-cards">{weeks.map((w) => (
      <li key={w.from} className="cal-week-card">
        <Link to={weekPath(w, narrow)} className="maint-card-title">{weekText(w)}</Link>
        <Load week={w} />
        {trades.map((t) => weekCell(w, t)).filter((c) => c.need).map((c) => <div key={c.trade}>{tradeName(c.trade)}: <Need cell={c} /></div>)}
      </li>
    ))}</ul>
  );
}
