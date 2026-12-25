import { useEffect, useState } from "react";
import { useWorkManagementOn } from "../ConfigProvider.jsx";
import { Link, useNavigate } from "react-router-dom";
import { changePackage, getMaintenanceOverview, listPackages, raisePackageVisit } from "../api.js";
import { SectionHeader, SectionToolbar, ListFilter } from "../components/SectionPage.jsx";
import Select from "../components/Select.jsx";
import { RowActions, RowLink, rowOpen } from "../components/LibRows.jsx";
import Chip from "../components/ui/Chip.jsx";
import Toast from "../components/ui/Toast.jsx";
import { useConfirm } from "../components/ConfirmProvider.jsx";
import { Proposals, fmtDate } from "../components/MaintenanceParts.jsx";
import { planWords } from "../workManagement.js";
import { SubjectCell } from "./MaintenanceHome.jsx";
import { explorerPath } from "../assetTree.js";
import {
  packageMatches, packageNextVisit, packagePath, packageStatusText, packageStatusTone, packageTasksOn, packagesSummary, workOrderPath,
} from "../maintenanceOrders.js";
import { lateBy } from "../visitLate.js";
import { PACKAGES_LABEL } from "../navigation.js";
import { visitHeldOn } from "../visitMoves.js";
import { tabPlace } from "../explorerTabs.js";
import "./Maintenance.css";
import LoadFailed from "../components/LoadFailed.jsx";
import EmptyState from "../components/ui/EmptyState.jsx";
import { useViewOnly, ViewOnlyNote } from "../components/MaintenanceDoor.jsx";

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
  const viewOnly = useViewOnly();
  const navigate = useNavigate();
  const [status, setStatus] = useState("");
  const [query, setQuery] = useState("");
  const [data, setData] = useState(null);
  const [error, setError] = useState(null);
  const [roots, setRoots] = useState(null);
  // The plan changes the records propose (shown on Orders while work management is on).
  const [proposals, setProposals] = useState([]);
  const [read, setRead] = useState(0);
  // A row's ⋯ changed something: the list reads again and a toast says what happened.
  const [reload, setReload] = useState(0);
  const [said, setSaid] = useState(null);
  const confirm = useConfirm();
  useEffect(() => {
    getMaintenanceOverview().then((d) => {
      setRoots((d.tree || []).map((n) => ({ id: n.id, name: n.name })));
      setProposals(d.proposals || []);
    }).catch(() => setRoots([]));
  }, [read]);
  useEffect(() => {
    let live = true;
    setData(null);
    setError(null);
    listPackages(status ? { status } : {}).then((d) => live && setData(d)).catch((e) => live && setError(e.message));
    return () => { live = false; };
  }, [status, reload]);
  const rows = data?.packages;
  // Work management off (workManagement.js): packages are groupings of tasks and dates
  // in a hypothetical plan, for the forecasts; nothing is raised or done.
  const workOrders = useWorkManagementOn();
  const shown = (rows || []).filter((p) => packageMatches(p, query));
  const changed = (text, tone = null) => {
    setSaid({ text, tone, at: Date.now() });
    if (!tone) setReload((n) => n + 1);
  };
  // A row's ⋯: the package page's own actions (Raise this visit, Resume, Restore), then Retire… last.
  const rowActions = (p) => {
    const wo = p.open_work_order;
    const run = (work, text) => work().then(() => changed(text)).catch((e) => changed(e.message, "danger"));
    return {
      to: packagePath(p.id),
      actions: [
        workOrders && p.status === "active" && (wo || !viewOnly) && (wo
          ? { id: "visit", label: `Open work order #${wo.number}`, onSelect: () => navigate(workOrderPath(wo.id)) }
          : { id: "raise", label: "Raise this visit", onSelect: () => run(() => raisePackageVisit(p.id), `Raised a visit for ${p.name}.`) }),
        !viewOnly && p.status === "paused" && { id: "resume", label: "Resume", onSelect: () => run(() => changePackage(p.id, "resume"), `Resumed ${p.name}.`) },
        !viewOnly && p.status === "retired" && { id: "restore", label: "Restore", onSelect: () => run(() => changePackage(p.id, "restore"), `Restored ${p.name}.`) },
      ],
      onDelete: viewOnly || p.status === "retired" ? null : async () => {
        const ok = await confirm({
          title: `Retire ${p.name}?`, body: "Its tasks go back to being raised on their own. It stays in the history and can be restored.",
          confirmLabel: "Retire the package", pendingLabel: "Retiring…", failedWhat: "retire it",
          run: () => changePackage(p.id, "retire", { reason: "" }).then(() => true),
        });
        if (ok) changed(`Retired ${p.name}.`);
      },
      deleteLabel: "Retire…",
      deleteReason: wo ? `Close or cancel work order #${wo.number} first.` : null,
    };
  };
  return (
    <div className="app">
      <SectionHeader
        section="maintenance"
        title={PACKAGES_LABEL}
        purpose={workOrders ? "Tasks done together on one visit, with one work order for each visit."
          : "Tasks planned together on one visit: groupings and dates the forecasts and simulations use."}
        help={HELP}
        primary={roots && roots.length > 1 ? (
          <Select ariaLabel="Package tasks on" value="" disabled={!!viewOnly} onChange={(id) => id && navigate(lsaOn(id))}
                  options={[{ value: "", label: "Package tasks on…" }, ...roots.map((r) => ({ value: r.id, label: r.name }))]} />
        ) : (
          <button disabled={!!viewOnly} onClick={() => navigate(roots?.length === 1 ? lsaOn(roots[0].id) : LSA_PATH)}>Package tasks</button>
        )}
      />
      <ViewOnlyNote />
      {!workOrders && <Proposals proposals={proposals} onDecided={() => setRead((n) => n + 1)} />}
      {data && (
        <p className="maint-answer">
          {packagesSummary({ count: rows.length, open: data.open_work_orders, late: data.late, workOrders })}
        </p>
      )}
      <SectionToolbar
        className="maint-filters"
        count={rows == null ? (error ? null : "Loading…") : shown.length === rows.length
          ? `${rows.length} ${rows.length === 1 ? "package" : "packages"}` : `${shown.length} of ${rows.length} packages`}
        search={{ value: query, onChange: setQuery, placeholder: "Search packages…" }}
      >
        <ListFilter label="Status" value={status} onChange={setStatus} options={STATUSES} />
      </SectionToolbar>
        {error ? <LoadFailed what="Couldn't load the packages." error={error} onRetry={() => setReload((n) => n + 1)} />
          : rows == null ? null : rows.length === 0 ? (
          <EmptyState body={status ? "No packages with that status." : <>No packages yet. Pick tasks on the Explorer&apos;s <Link to={LSA_PATH}>{tabPlace("maintenance")}</Link> tab and package them into visits.</>} />
        ) : shown.length === 0 ? (
          <EmptyState inline>No package matches.</EmptyState>
        ) : (
          <div className="lib list-rows maint-scroll"><table className="table">
            <thead><tr><th>Name</th><th>On</th><th>Timing</th><th>{planWords(workOrders).next}</th><th>Tasks</th><th>Status</th>
              <th><span className="sr-only">Actions</span></th></tr></thead>
            <tbody>
              {shown.map((p) => <PackageRow key={p.id} p={p} navigate={navigate} actions={rowActions(p)} />)}
            </tbody>
          </table></div>
        )}
      {said && <Toast key={said.at} message={said.text} tone={said.tone} onClose={() => setSaid(null)} />}
    </div>
  );
}

function PackageRow({ p, navigate, actions }) {
  const wo = p.open_work_order;
  const owed = p.owed_visit;
  const next = packageNextVisit(p);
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
            <span className="text-muted sm">#{wo.number} · {fmtDate(visitHeldOn(wo))}</span>
            {wo.late && <> <span className="chip chip-danger">{lateBy(wo) ? `${lateBy(wo)} late` : "late"}</span></>}
          </>
        ) : owed ? (
          <>
            <span className="text-muted sm" title="Its day has passed and no work order was raised for it">{fmtDate(visitHeldOn(owed))}, still to do</span>
            {owed.late && <> <span className="chip chip-danger">{lateBy(owed) ? `${lateBy(owed)} late` : "late"}</span></>}
          </>
        ) : next?.afterPause ? (
          <span className="text-muted sm" title="The first visit once it's back from its pause">{fmtDate(next.on)}, after the pause</span>
        ) : <span className="text-muted sm">{fmtDate(next?.on)}</span>}
      </td>
      <td className="num" data-label="Tasks">{p.task_count}</td>
      <td><Chip tone={packageStatusTone(p)}>{packageStatusText(p)}</Chip></td>
      <RowActions item={p} {...actions} />
    </tr>
  );
}
