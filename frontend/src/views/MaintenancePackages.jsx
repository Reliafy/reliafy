import { useEffect, useState } from "react";
import { useWorkManagementOn } from "../ConfigProvider.jsx";
import { Link, useNavigate } from "react-router-dom";
import { getMaintenanceOverview, listPackages } from "../api.js";
import { SectionHeader } from "../components/SectionPage.jsx";
import ListSearch from "../components/ListSearch.jsx";
import Select from "../components/Select.jsx";
import { RowLink, rowOpen } from "../components/LibRows.jsx";
import { Proposals, fmtDate } from "../components/MaintenanceParts.jsx";
import { planWords } from "../workManagement.js";
import { SubjectCell } from "./MaintenanceHome.jsx";
import { explorerPath } from "../assetTree.js";
import {
  lateText, packageMatches, packagePath, packageStatusText, packageTasksOn,
} from "../maintenanceOrders.js";
import { PACKAGES_LABEL } from "../navigation.js";
import { tabPlace } from "../explorerTabs.js";
import "./Maintenance.css";
import LoadFailed from "../components/LoadFailed.jsx";
import EmptyState from "../components/ui/EmptyState.jsx";

const HELP = { guide: "maintenance-work-orders" };
// Packages are made where the tasks are: the Explorer's LSA tab (tick tasks, then package them),
// opened on the tree picked (not whichever tree comes first: another team's asset).
const LSA_PATH = explorerPath("positions", { tab: "maintenance" });
const lsaOn = packageTasksOn;

const STATUSES = [
  { value: "", label: "Active and paused" },
  { value: "active", label: "Active" },
  { value: "paused", label: "Paused" },
  { value: "retired", label: "Retired" },
  { value: "all", label: "All" },
];

// Maintenance › Packages: every work package (tasks done together on one visit,
// one work order per visit), with what it's on, its timing, next visit and status.
export default function MaintenancePackages() {
  const navigate = useNavigate();
  const [status, setStatus] = useState("");
  const [query, setQuery] = useState("");
  const [data, setData] = useState(null);
  const [error, setError] = useState(null);
  const [roots, setRoots] = useState(null);
  // The plan changes the records propose (shown on Orders while work management is on).
  const [proposals, setProposals] = useState([]);
  const [read, setRead] = useState(0);
  useEffect(() => {
    getMaintenanceOverview().then((d) => {
      setRoots((d.tree || []).map((n) => ({ id: n.id, name: n.name })));
      setProposals(d.proposals || []);
    }).catch(() => setRoots([]));
  }, [read]);
  useEffect(() => {
    let live = true;
    setData(null);
    listPackages(status ? { status } : {}).then((d) => live && setData(d)).catch((e) => live && setError(e.message));
    return () => { live = false; };
  }, [status]);
  const rows = data?.packages;
  // Work management off (workManagement.js): packages are groupings of tasks and dates
  // in a hypothetical plan, for the forecasts; nothing is raised or done.
  const workOrders = useWorkManagementOn();
  const shown = (rows || []).filter((p) => packageMatches(p, query));
  return (
    <div className="app">
      <SectionHeader
        section="maintenance"
        title={PACKAGES_LABEL}
        purpose={workOrders ? "Tasks done together on one visit, with one work order for each visit."
          : "Tasks planned together on one visit: groupings and dates the forecasts and simulations use."}
        help={HELP}
        primary={roots && roots.length > 1 ? (
          <Select ariaLabel="Package tasks on" value="" onChange={(id) => id && navigate(lsaOn(id))}
                  options={[{ value: "", label: "Package tasks on…" }, ...roots.map((r) => ({ value: r.id, label: r.name }))]} />
        ) : (
          <button onClick={() => navigate(roots?.length === 1 ? lsaOn(roots[0].id) : LSA_PATH)}>Package tasks</button>
        )}
      />
      {error && <LoadFailed what="Couldn't load the packages." error={error} />}
      {!workOrders && <Proposals proposals={proposals} onDecided={() => setRead((n) => n + 1)} />}
      {data && (
        <p className="maint-answer">
          {rows.length === 0 ? "No packages here."
            : `${rows.length} ${rows.length === 1 ? "package" : "packages"}.`
              + (!workOrders ? "" : data.open_work_orders ? ` ${data.open_work_orders} with a visit open${data.late ? `, ${data.late} late` : ""}.` : " No visit open.")}
        </p>
      )}
      <section className="card">
        <div className="tablebar section-tablebar maint-filters">
          <span className="count">
            {rows == null ? "Loading…" : shown.length === rows.length
              ? `${rows.length} ${rows.length === 1 ? "package" : "packages"}` : `${shown.length} of ${rows.length} packages`}
          </span>
          <span className="grow" />
          <Select className="section-type-filter" ariaLabel="Status" value={status} onChange={setStatus} options={STATUSES} />
          <ListSearch value={query} onChange={setQuery} placeholder="Search packages…" />
        </div>
        {rows == null ? null : rows.length === 0 ? (
          <EmptyState body={status ? "No packages with that status." : <>No packages yet. Pick tasks on the Explorer&apos;s <Link to={LSA_PATH}>{tabPlace("maintenance")}</Link> tab and package them into visits.</>} />
        ) : shown.length === 0 ? (
          <EmptyState inline>No package matches.</EmptyState>
        ) : (
          <div className="maint-scroll"><table className="table">
            <thead><tr><th>Name</th><th>On</th><th>Timing</th><th>{planWords(workOrders).next}</th><th>Tasks</th><th>Status</th></tr></thead>
            <tbody>
              {shown.map((p) => <PackageRow key={p.id} p={p} navigate={navigate} />)}
            </tbody>
          </table></div>
        )}
      </section>
    </div>
  );
}

function PackageRow({ p, navigate }) {
  const wo = p.open_work_order;
  return (
    <tr className="is-clickable" onClick={rowOpen(navigate, packagePath(p.id))}>
      <td>
        <RowLink to={packagePath(p.id)}>{p.name}</RowLink>
        {p.parent && <div className="text-muted sm">a layer on {p.parent.name}</div>}
      </td>
      <td><SubjectCell subject={p.subject} link={false} /></td>
      <td className="text-muted sm">{p.cadence?.text}{p.season?.text ? `, ${p.season.text}` : ""}</td>
      <td className="maint-nowrap">
        {wo ? (
          <>
            <span className="text-muted sm">#{wo.number} · {fmtDate(wo.visit_on)}</span>
            {wo.late && <> <span className="chip chip-danger">{lateText(wo.days_late) || "late"}</span></>}
          </>
        ) : <span className="text-muted sm">{fmtDate(p.next_visit)}</span>}
      </td>
      <td>{p.task_count}</td>
      <td className={p.status === "active" && !wo?.late ? "text-muted sm" : undefined}>{packageStatusText(p)}</td>
    </tr>
  );
}
