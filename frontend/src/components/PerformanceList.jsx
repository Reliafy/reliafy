// Maintenance › Performance: what's behind one figure. The rows are the ones the figure counts, so what they come
// to at the bottom is the figure.
import { useCallback, useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { getPerformanceRows } from "../api.js";
import { formatCount } from "../format.js";
import { OUTCOMES, amountColumns, listCount, rowText } from "../maintenancePerformance.js";
import { packagePath, workOrderPath } from "../maintenanceOrders.js";
import { sayFailedPath } from "../whatFailed.js";
import { reportLink } from "../failureReports.js";
import usePhone from "../usePhone.js";
import { subjectPath } from "../maintenanceSubjects.js";
import { explorerPath } from "../assetTree.js";
import { RowLink } from "./LibRows.jsx";
import LoadFailed from "./LoadFailed.jsx";
import { fmtDate } from "./MaintenanceParts.jsx";
import { SectionToolbar } from "./SectionPage.jsx";
import Button from "./ui/Button.jsx";
import Chip from "./ui/Chip.jsx";
import EmptyState from "./ui/EmptyState.jsx";
import Loading from "./ui/Loading.jsx";

const PAGE = 100;

const DATE = { visits: "Due", overdue: "Due", deferred: "Due", cost: "Finished", parts: "Finished", work: "Closed", repair: "Closed", people: "Finished", availability: "Day" };

// The page a row's name opens: its work order, else the task or package it's owed for. A repair that named no failure
// mode opens asking for it.
function rowPath(r, part) {
  if (r.work_order && part === "unnamed") return sayFailedPath(r.work_order.id, r.id);
  if (r.work_order) return workOrderPath(r.work_order.id);
  if (r.report) return reportLink({ ...r.report, position_id: r.at.id });
  if (r.plan?.kind === "package") return packagePath(r.plan.id);
  if (r.plan && r.at.kind === "position") return explorerPath("positions", { sel: r.at.id, tab: "maintenance", mtask: r.plan.id });
  return subjectPath(r.at);
}
const rowName = (r) => (r.work_order ? `#${r.work_order.number} ${r.work_order.title}` : r.report ? `${r.report.label} ${r.report.title}` : r.plan?.name || r.at.name);

//   query    the period and the place, as the summary was asked
//   list     { figure, part, month, asset_id, key, person }
//   figures  the summary's, for the names of the parts
export default function PerformanceList({ query, list, figures }) {
  const [found, setFound] = useState(null);
  const [error, setError] = useState(null);
  const [busy, setBusy] = useState(false);
  const seq = useRef(0);
  const phone = usePhone();
  const wanted = JSON.stringify({ ...query, ...list });
  const load = useCallback((offset = 0) => {
    const n = ++seq.current;
    setError(null);
    setBusy(true);
    getPerformanceRows({ ...JSON.parse(wanted), limit: PAGE, offset }).then((d) => {
      if (n === seq.current) setFound((was) => (offset && was ? { ...d, rows: [...was.rows, ...d.rows] } : d));
    }, (e) => n === seq.current && setError(e.message)).finally(() => n === seq.current && setBusy(false));
  }, [wanted]);
  useEffect(() => { setFound(null); load(); }, [load]);
  if (error && !found) return <LoadFailed error={error} what="Couldn't load the list." onRetry={() => load()} />;
  if (!found) return <Loading card label="Finding them…" />;
  if (!found.rows.length) return <EmptyState title="Nothing here" body="Nothing was counted here in this period." />;
  const amounts = amountColumns(found, figures[found.figure]);
  const outcomes = found.rows.some((r) => r.outcome);
  const dated = found.figure !== "downtime"; // a stop's own words say when
  const words = found.rows.some((r) => rowText(r));
  // A part used and an hour worked are named themselves, with their work order beside them; one person's hours aren't:
  // the page has said whose they are.
  const named = { parts: "Part", people: !list.person && "Person" }[found.figure];
  return (
    <>
      <SectionToolbar count={listCount(found, figures[found.figure])} />
      <div className="lib list-rows">
        <table className="table">
          <thead><tr>
            <th>{named || (found.figure === "availability" ? "Recorded on" : "Work order")}</th>
            {named && <th>Work order</th>}
            <th>On</th>{dated && <th>{DATE[found.figure]}</th>}
            {outcomes && <th>Outcome</th>}
            {amounts.map((c) => <th key={c.key} className="num">{c.label}</th>)}
            {words && <th>{dated ? "What happened" : "Stopped"}</th>}
          </tr></thead>
          <tbody>
            {found.rows.map((r) => (
              <tr key={r.id}>
                <td>{named ? <span className="lib-name">{r.name || "Nobody named"}{r.number ? ` ${r.number}` : ""}</span> : <RowLink to={rowPath(r, list.part)}>{rowName(r)}</RowLink>}</td>
                {named && <td><Link to={rowPath(r)}>{rowName(r)}</Link></td>}
                <td title={r.at.path}>{subjectPath(r.at) ? <Link to={subjectPath(r.at)}>{r.at.name}</Link> : r.at.name}</td>
                {dated && <td className="perf-date" data-label={DATE[found.figure]}>{r.date_text}</td>}
                {outcomes && <td>{r.outcome && <Chip tone={OUTCOMES[r.outcome].tone}>{OUTCOMES[r.outcome].label}</Chip>}</td>}
                {amounts.map((c) => <td key={c.key} className="num" data-label={amounts.length > 1 ? c.label : undefined}>{c.text(r.adds[c.key])}</td>)}
                {words && <td className="perf-words text-muted sm">{rowText(r, fmtDate)}</td>}
              </tr>
            ))}
          </tbody>
          {amounts.length > 0 && !phone && ( // on a phone the count line says it
            <tfoot><tr>
              <td colSpan={2 + (named ? 1 : 0) + (dated ? 1 : 0) + (outcomes ? 1 : 0)}>In all{found.total > found.rows.length ? `, ${formatCount(found.total)} of them` : ""}</td>
              {amounts.map((c) => <td key={c.key} className="num">{c.text(found.adds[c.key] || 0)}</td>)}
              {words && <td />}
            </tr></tfoot>
          )}
        </table>
      </div>
      {error && <LoadFailed error={error} what="Couldn't load the rest." onRetry={() => load(found.rows.length)} />}
      {found.total > found.rows.length && !error && (
        <Button variant="secondary" size="sm" disabled={busy} onClick={() => load(found.rows.length)}>
          {busy ? "Loading…" : `Show ${formatCount(Math.min(PAGE, found.total - found.rows.length))} more of ${formatCount(found.total)}`}
        </Button>
      )}
    </>
  );
}
