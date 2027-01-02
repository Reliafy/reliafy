import { useCallback, useEffect, useState } from "react";
import { Link, useLocation, useNavigate, useParams, useSearchParams } from "react-router-dom";
import { getJobSheets } from "../api.js";
import LoadFailed from "../components/LoadFailed.jsx";
import JobSheet from "../components/jobsheet/JobSheet.jsx";
import Button from "../components/ui/Button.jsx";
import EmptyState from "../components/ui/EmptyState.jsx";
import { Checkbox } from "../components/ui/Controls.jsx";
import Loading from "../components/ui/Loading.jsx";
import PageHeader from "../components/ui/PageHeader.jsx";
import usePageTitle from "../components/usePageTitle.js";
import { assetText, byDay, leftOutText, picksJobs, pileTitle, sheetName, sheetsAsked } from "../jobSheet.js";
import { CALENDAR_PATH, ORDERS_PATH, workOrderPath } from "../maintenanceOrders.js";
import { CALENDAR_LABEL, ORDERS_LABEL } from "../navigation.js";
import { formatDate } from "../dates.js";
import { personName } from "../maintenancePeople.js";
import { useWorkspace } from "../WorkspaceProvider.jsx";
import "./Maintenance.css";
import "../components/jobsheet/JobSheet.css";

// Jobs on paper: one (/maintenance/work-orders/:id/print), or several (/maintenance/work-orders/print, the ones
// ticked on Orders or a calendar's days) with a page in front that lists them by day. Opened from the job's menu,
// Orders, the calendar and My work; Print is the browser's own, which also saves a PDF.
export default function JobSheets() {
  const { id } = useParams();
  const [params, setParams] = useSearchParams();
  const navigate = useNavigate();
  const from = useLocation().state?.back;
  const { activeTeam } = useWorkspace() || {};
  const [read, setRead] = useState(null);
  const [error, setError] = useState(null);
  const asked = JSON.stringify(sheetsAsked(id, params));
  const picked = picksJobs(JSON.parse(asked));
  const load = useCallback(() => {
    let live = true;
    setRead(null);
    setError(null);
    if (!picksJobs(JSON.parse(asked))) return undefined;
    getJobSheets(JSON.parse(asked)).then((r) => live && setRead(r), (e) => live && setError(e.message));
    return () => { live = false; };
  }, [asked]);
  useEffect(() => load(), [load]);

  const several = !id;
  const sheets = read?.sheets || [];
  const title = several ? (read ? pileTitle(read) : "Work orders to print") : sheets[0] ? sheetName(sheets[0]) : "Work order";
  usePageTitle(several ? title : `${title}, to print`);
  const left = read && leftOutText(read);
  const back = { state: { back: from } };
  const one = { printed: read?.today, workspace: activeTeam?.name };
  return (
    <div className="app jsheets-page">
      <PageHeader crumbs={[{ label: ORDERS_LABEL, to: ORDERS_PATH }]} title={several ? title : `Print ${title}`}
                  meta={several && read ? "A page that lists them, then a sheet for each." : "On paper, with room to write what was done."}
                  actions={<>
                    <Button variant="secondary" onClick={() => navigate(from || (several ? ORDERS_PATH : workOrderPath(id)))}>Back</Button>
                    <Button onClick={() => window.print()} disabled={!sheets.length}>Print</Button>
                  </>} />
      <div className="jsheets-say">
        <p className="text-muted">Print also saves a PDF. Nothing here changes {several ? "a job" : "the job"}.</p>
        {read?.from && (
          <Checkbox checked={read.late} label="With the open jobs whose day has gone"
                    onChange={(e) => setParams({ ...Object.fromEntries(params), late: String(e.target.checked) }, { replace: true, ...back })} />
        )}
      </div>
      {!picked ? <EmptyState level={2} title="Nothing to print yet"
                             body={<>Tick some work orders on <Link to={ORDERS_PATH}>{ORDERS_LABEL}</Link>, or open a week on the <Link to={CALENDAR_PATH}>{CALENDAR_LABEL}</Link>, then choose Print there.</>} />
        : error ? <LoadFailed what={several ? "Couldn't load these work orders." : "Couldn't load the work order."} error={error} onRetry={load} /> : !read ? <Loading card />
        : !sheets.length ? <EmptyState level={2} title="Nothing to print" body={left || "There are no open work orders on these days."} /> : (
          <div className="jsheets stack gap-4">
            {several && <FrontPage read={read} title={title} left={left} {...one} />}
            {sheets.map((s) => <JobSheet key={s.id} sheet={s} {...one} />)}
          </div>
        )}
    </div>
  );
}

// The page in front of several: the jobs by day, each with a box to tick as it's done.
function FrontPage({ read, title, left, printed, workspace }) {
  return (
    <article className="jsheet" data-theme="light" aria-label={title}>
      <div className="jsheet-strip"><span>{workspace || "Work orders"}</span><span>printed {formatDate(printed)}</span></div>
      <div className="jsheet-head"><h2>{title}</h2></div>
      {left && <p>{left}</p>}
      {byDay(read.sheets).map((g) => (
        <section key={g.key}>
          <h3>{g.title}</h3>
          <table className="table table-compact">
            <thead><tr><th className="jsheet-tick-col">Done</th><th>Work order</th><th>On</th><th className="jsheet-name-col">For</th></tr></thead>
            <tbody>
              {g.sheets.map((s) => (
                <tr key={s.id}>
                  <td><span className="jsheet-box" aria-hidden="true" /></td>
                  <td>{sheetName(s)}{g.key === "late" && s.day ? ` (${formatDate(s.day)})` : ""}</td>
                  <td>{assetText(s)}</td><td>{(s.people || []).map(personName).join(", ")}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </section>
      ))}
    </article>
  );
}
