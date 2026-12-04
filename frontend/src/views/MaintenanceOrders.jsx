import { Fragment, useCallback, useEffect, useMemo, useState } from "react";
import Switch from "../components/ui/Switch.jsx";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import {
  generateWorkOrders,
  getMaintenanceOverview,
  getMaintenanceSettings,
  listDueTasks,
  listMaintenanceLocations,
  listMaintenanceWorkOrders,
  raisePackageVisit,
  setMaintenanceSettings,
} from "../api.js";
import { SectionHeader } from "../components/SectionPage.jsx";
import Section from "../components/ui/Section.jsx";
import ListSearch, { matches } from "../components/ListSearch.jsx";
import NewWorkOrderModal from "../components/NewWorkOrderModal.jsx";
import Select from "../components/Select.jsx";
import Tabs, { panelId, tabId } from "../components/ui/Tabs.jsx";
import { PlusIcon, RowLink, rowOpen } from "../components/LibRows.jsx";
import { DueChip, LocationPicker, Proposals, flatten, fmtDate } from "../components/MaintenanceParts.jsx";
import { ImportModal, NewPositionModal, SubjectCell, TimeZoneNudge } from "./MaintenanceHome.jsx";
import {
  DUE_HORIZON_KEY, ORDER_TABS, createDetail, createLabel, createPlan, daysLate, doneText, dueDays, dueHorizon, dueHorizonParams,
  dueSearchText, groupDue,
  inArea, lateText, linesText, orderCardMeta, orderKind, orderTab, ordersSummary, packagePath, splitOpen, workOrderPath,
} from "../maintenanceOrders.js";
import { horizonText, rememberHorizon, rememberedHorizon } from "../horizon.js";
import DueHorizon from "../components/DueHorizon.jsx";
import usePhone from "../usePhone.js";
import { ORDERS_LABEL } from "../navigation.js";
import "./Maintenance.css";
import LoadFailed from "../components/LoadFailed.jsx";
import { plainLoadError } from "../components/loadFailed.js";
import Loading from "../components/ui/Loading.jsx";
import Panel from "../components/Panel.jsx";
import Callout from "../components/ui/Callout.jsx";
import EmptyState from "../components/ui/EmptyState.jsx";

const HELP = { guide: "maintenance-work-orders" };

const KINDS = [
  { value: "", label: "Every kind" },
  { value: "task", label: "From a task" },
  { value: "package", label: "From a package" },
  { value: "hand", label: "Added by hand" },
];

// How many closed work orders a search shows at once (the newest first).
const CLOSED_LIMIT = 200;

// Maintenance › Orders: the open work orders (overdue first), what's due soon
// (grouped by package, with "Create N work orders"), and the closed ones.
export default function MaintenanceOrders() {
  const navigate = useNavigate();
  const [params, setParams] = useSearchParams();
  const tab = orderTab(params.get("tab"));
  // How far ahead Due soon looks: the address's, else this viewer's last choice, else 30 days.
  const [remembered] = useState(() => rememberedHorizon(DUE_HORIZON_KEY));
  const horizon = dueHorizon(params, remembered);
  const days = dueDays(horizon);
  const locationId = params.get("location") || "";

  const [data, setData] = useState(null);
  const [error, setError] = useState(null);
  const [modal, setModal] = useState(null); // "position" | "import" | "wo"
  const [due, setDue] = useState(null);
  const [locations, setLocations] = useState(null);
  const [inArea, setInArea] = useState(null);
  const [digest, setDigest] = useState(null);

  const [loadError, setLoadError] = useState(null);
  const refresh = useCallback(() => {
    setLoadError(null);
    getMaintenanceOverview().then(setData).catch(setLoadError);
  }, []);
  useEffect(() => refresh(), [refresh]);
  useEffect(() => {
    setDue(null);
    listDueTasks(days).then((d) => setDue(d.due || [])).catch((e) => setError(e.message));
  }, [days, data]);
  useEffect(() => {
    listMaintenanceLocations().then((d) => setLocations(d.locations || [])).catch(() => setLocations([]));
    getMaintenanceSettings().then((s) => setDigest(s.digest)).catch(() => {});
  }, []);
  useEffect(() => {
    setInArea(null);
    if (!locationId) return;
    listMaintenanceWorkOrders({ status: "open", locationId })
      .then((d) => setInArea(d.work_orders)).catch((e) => setError(e.message));
  }, [locationId, data]);

  // One query key changed, the others kept (the tab, the window, the area).
  const setParam = (key, value) => {
    const next = new URLSearchParams(params);
    if (value) next.set(key, value);
    else next.delete(key);
    setParams(next, { replace: true });
  };
  // A new horizon: in the address (?days= or ?weeks=) and remembered for Home and Assets.
  const setHorizon = (h) => {
    rememberHorizon(DUE_HORIZON_KEY, h);
    const next = new URLSearchParams(params);
    for (const [k, v] of Object.entries(dueHorizonParams(h))) {
      if (v) next.set(k, v);
      else next.delete(k);
    }
    setParams(next, { replace: true });
  };
  const toggleDigest = async (on) => {
    setDigest(on);
    await setMaintenanceSettings({ digest: on }).catch(() => setDigest(!on));
  };

  const positions = flatten(data?.tree);
  const openWork = locationId ? inArea : data?.open_work_orders;

  return (
    <div className="app">
      <SectionHeader
        section="maintenance"
        title={ORDERS_LABEL}
        purpose="Work orders raised by your tasks and packages, and the ones added by hand."
        help={HELP}
        primary={data?.tree?.length > 0 ? <button onClick={() => setModal("wo")}><PlusIcon /> New work order</button> : null}
        actions={<button className="secondary" onClick={() => setModal("import")}>Import from a spreadsheet</button>}
      />
      {error && !loadError && <Callout tone="danger">{plainLoadError(error)}</Callout>}
      {data && <TimeZoneNudge zone={data.time_zone} onSet={refresh} />}
      {data === null ? (
        loadError ? <LoadFailed what="Couldn't load your work orders." error={loadError} onRetry={refresh} />
          : <Loading card />
      ) : data.tree.length === 0 ? (
        <EmptyState level={2} title="Nothing here yet"
                    body={<>Add a position by hand, or build the tree on an asset in <Link to="/asset-register">Assets</Link>, where
                      each position&apos;s RCM gives it its tasks.</>}
                    action={<button onClick={() => setModal("position")}><PlusIcon /> New position</button>} />
      ) : (
        <>
          <Proposals proposals={data.proposals} onDecided={refresh} />
          <p className="maint-answer">
            {ordersSummary({ open: data.open_work_orders || [], due, horizon, today: data.today, late: data.late })}
          </p>
          <Tabs tabs={ORDER_TABS} value={tab} onChange={(id) => setParam("tab", id === "open" ? "" : id)}
                label="Work orders" idPrefix="orders" />
          <div role="tabpanel" id={panelId("orders")} aria-labelledby={tabId("orders", tab)}>
            {tab === "open" && (
              <OpenTab rows={openWork} today={data.today} locations={locations} locationId={locationId}
                       onLocation={(v) => setParam("location", v)} navigate={navigate} />
            )}
            {tab === "due" && (
              <DueTab rows={due} horizon={horizon} days={days} onHorizon={setHorizon}
                      locations={locations} locationId={locationId} onLocation={(v) => setParam("location", v)}
                      onCreated={refresh} onError={setError} />
            )}
            {tab === "closed" && <ClosedTab navigate={navigate} />}
          </div>

          {digest !== null && (
            <Switch checked={digest} onChange={toggleDigest} label="Email me when new work orders are raised for tasks coming due" />
          )}
        </>
      )}

      {modal === "position" && (
        <NewPositionModal
          positions={positions}
          onClose={() => setModal(null)}
          onCreated={(p) => navigate(`/asset-register/positions/${p.id}`)}
        />
      )}
      {modal === "wo" && (
        <NewWorkOrderModal positions={positions} onClose={() => setModal(null)}
                           onDone={(wo) => navigate(workOrderPath(wo.id))} />
      )}
      {modal === "import" && <ImportModal onClose={() => setModal(null)} onDone={() => { setModal(null); refresh(); }} />}
    </div>
  );
}

// Open: the overdue ones first (only when something is late), then the rest by due date.
function OpenTab({ rows, today, locations, locationId, onLocation, navigate }) {
  const [query, setQuery] = useState("");
  const [kind, setKind] = useState("");
  const shown = useMemo(() => (rows || []).filter((w) =>
    (!kind || orderKind(w) === kind)
    && matches(query, String(w.number), `#${w.number}`, w.title, w.subject?.name, w.location?.name, w.trade, w.package?.name)),
  [rows, query, kind]);
  const { overdue, open } = splitOpen(shown, today);
  // On a phone each work order is a card row (title, then "18 days late · place"): the
  // table's Due column fell off the side of a narrow card.
  const phone = usePhone();
  const List = phone ? OpenCards : OpenTable;
  return (
    <section className="card">
      <div className="tablebar section-tablebar maint-filters">
        <span className="count">
          {rows == null ? "Loading…" : shown.length === rows.length
            ? `${rows.length} open` : `${shown.length} of ${rows.length} open`}
        </span>
        <span className="grow" />
        {locations?.length > 0 && (
          <label className="maint-row text-muted mt-0 gap-2">
            In
            <LocationPicker locations={locations} value={locationId} emptyLabel="Every location" onChange={onLocation} />
          </label>
        )}
        <Select className="section-type-filter" ariaLabel="Kind" value={kind} onChange={setKind} options={KINDS} />
        <ListSearch value={query} onChange={setQuery} placeholder="Search open work orders…" />
      </div>
      {rows == null ? null : rows.length === 0 ? (
        <EmptyState inline>{locationId ? "None open there." : "None open."}</EmptyState>
      ) : shown.length === 0 ? (
        <EmptyState inline>Nothing open matches.</EmptyState>
      ) : (
        <>
          {overdue.length > 0 && (
            <Section className="ruled" title={<span className="maint-overdue">Late</span>} label="Late" count={overdue.length}>
              <List rows={overdue} today={today} navigate={navigate} />
            </Section>
          )}
          {open.length > 0 && (overdue.length > 0 ? (
            <Section className="ruled" title="Open" count={open.length}>
              <List rows={open} today={today} navigate={navigate} />
            </Section>
          ) : <List rows={open} today={today} navigate={navigate} />)}
        </>
      )}
    </section>
  );
}

function OpenTable({ rows, today, navigate }) {
  return (
    <div className="maint-scroll"><table className="table">
      <thead><tr><th>#</th><th>Title</th><th>On</th><th>Location</th><th>Trade</th><th>Due</th><th>Lines</th></tr></thead>
      <tbody>
        {rows.map((w) => {
          const late = daysLate(w, today);
          return (
            <tr key={w.id} className="is-clickable" onClick={rowOpen(navigate, workOrderPath(w.id))}>
              <td>{w.number}</td>
              <td>
                <RowLink to={workOrderPath(w.id)}>{w.title}</RowLink>
                {w.under_warranty && <> <span className="maint-badge">warranty</span></>}
                {w.package && <div className="text-muted sm">{w.package.name}</div>}
              </td>
              <td><SubjectCell subject={w.subject} at={w.item_at} link={false} /></td>
              <td className="text-muted sm">{w.location?.name || "—"}</td>
              <td className="text-muted sm">{w.trade || "—"}</td>
              <td className="maint-nowrap">
                <span className="text-muted sm">{fmtDate(w.due)}</span>
                {late != null
                  ? <> <span className="chip chip-danger">{lateText(late)}</span></>
                  : w.overdue && <> <span className="chip chip-danger">late</span></>}
              </td>
              <td className="text-muted sm maint-nowrap">{linesText(w) || "—"}</td>
            </tr>
          );
        })}
      </tbody>
    </table></div>
  );
}

// The open work orders on a phone: one card row each, "#12 Title", then when and where.
function OpenCards({ rows, today }) {
  return (
    <ul className="maint-cards">
      {rows.map((w) => {
        const m = orderCardMeta(w, today, fmtDate);
        return (
          <li key={w.id}>
            <Link to={workOrderPath(w.id)} className="maint-card-row">
              <span className="maint-card-title">#{w.number} {w.title}
                {w.under_warranty && <> <span className="maint-badge">warranty</span></>}</span>
              <span className="maint-card-meta text-muted sm">
                <span className={m.late ? "maint-card-late" : undefined}>{m.when}</span>
                {[m.where, w.package?.name, linesText(w)].filter(Boolean).map((t) => ` · ${t}`).join("")}
              </span>
            </Link>
          </li>
        );
      })}
    </ul>
  );
}

// The closed work orders on a phone: "#12 Title", then when it closed and what was done.
function ClosedCards({ rows }) {
  return (
    <ul className="maint-cards">
      {rows.map((w) => (
        <li key={w.id}>
          <Link to={workOrderPath(w.id)} className="maint-card-row">
            <span className="maint-card-title">#{w.number} {w.title}</span>
            <span className="maint-card-meta text-muted sm">
              {[`Closed ${fmtDate(w.closed)}`, doneText(w), w.subject?.name].filter(Boolean).join(" · ")}
            </span>
          </Link>
        </li>
      ))}
    </ul>
  );
}

// Due soon: the tasks coming due in the window, grouped by package, then those in none.
function DueTab({ rows, horizon, days, onHorizon, locations, locationId, onLocation, onCreated, onError }) {
  const [query, setQuery] = useState("");
  const [creating, setCreating] = useState(false);
  const [made, setMade] = useState(null);
  const [raising, setRaising] = useState(null);
  const [raised, setRaised] = useState(null);
  // One site (the same choice as the Open tab's): the tasks whose work is there; then the search.
  const here = (rows || []).filter((t) => inArea(t, locationId));
  const shown = here.filter((t) => matches(query, ...dueSearchText(t)));
  const where = locationId && locations?.find((l) => l.id === locationId)?.name;
  // One package's visit on its own: nothing else that's due is raised.
  const raise = async (pkg) => {
    setRaising(pkg.id);
    setRaised(null);
    try {
      const out = await raisePackageVisit(pkg.id);
      setRaised({ ...out, name: pkg.name });
      onCreated?.();
    } catch (e) {
      onError?.(e.message);
    } finally {
      setRaising(null);
    }
  };
  const plan = createPlan(here);
  const create = async () => {
    setCreating(true);
    setMade(null);
    try {
      const out = await generateWorkOrders(days, locationId || null);
      setMade({ n: (out.work_orders || []).length, over: horizonText(horizon) });
      onCreated?.();
    } catch (e) {
      onError?.(e.message);
    } finally {
      setCreating(false);
    }
  };
  return (
    <Panel.Section title={`Due in the next ${horizonText(horizon)}${where ? ` in ${where}` : ""}`} headingLevel={2} className="maint-card" aside={<>{plan.total > 0 && (
          <div className="maint-create">
            <button onClick={create} disabled={creating}>{creating ? "Creating…" : createLabel(plan)}</button>
            <span className="text-muted">{createDetail(plan)}</span>
          </div>
        )}</>}>
      {raised && (
        <p className="text-muted" role="status">
          {raised.raised ? "Raised " : "Already open: "}
          <Link to={workOrderPath(raised.work_order.id)}>#{raised.work_order.number}</Link> for {raised.name}
          {raised.lines_added ? `, with ${raised.lines_added} more ${raised.lines_added === 1 ? "line" : "lines"}` : ""}.
        </p>
      )}
      {made != null && (
        <p className="text-muted" role="status">
          {made.n === 0 ? `No new work orders: everything due in the next ${made.over} has one.`
            : `${made.n} work order${made.n === 1 ? "" : "s"} created for what's due in the next ${made.over}.`}
        </p>
      )}
      <div className="tablebar section-tablebar maint-filters">
        <span className="count">
          {rows == null ? "Loading…" : shown.length !== rows.length ? `${shown.length} of ${rows.length} tasks` : `${rows.length} ${rows.length === 1 ? "task" : "tasks"}`}
        </span>
        <span className="grow" />
        {locations?.length > 0 && (
          <label className="maint-row text-muted mt-0 gap-2">
            In
            <LocationPicker locations={locations} value={locationId} emptyLabel="Every location" onChange={onLocation} />
          </label>
        )}
        <DueHorizon value={horizon} onChange={onHorizon} />
        <ListSearch value={query} onChange={setQuery} placeholder="Search what's due…" />
      </div>
      {rows == null ? null : rows.length === 0 ? (
        <EmptyState inline>Nothing due.</EmptyState>
      ) : shown.length === 0 ? (
        <EmptyState inline>{here.length === 0 ? "Nothing due there." : "Nothing due matches."}</EmptyState>
      ) : (
        <div className="maint-scroll"><table className="table">
          <thead><tr><th>Task</th><th>On</th><th>Due</th><th>Work order</th></tr></thead>
          <tbody>
          {groupDue(shown).map((g) => (
            <Fragment key={g.key}>
              <tr className="lib-group">
                <th colSpan={4} scope="colgroup">
                  {g.package
                    ? <><Link to={packagePath(g.package.id)}>{g.package.name}</Link>
                      {g.package.active === false && <span> · paused</span>}</>
                    : "Not in a package"}
                  <span> · {g.tasks.length} {g.tasks.length === 1 ? "task" : "tasks"}</span>
                  {g.package && g.package.active !== false && !g.tasks.every((t) => t.open_work_order) && (
                    <button type="button" className="secondary sm maint-group-btn" disabled={raising === g.package.id}
                            onClick={() => raise(g.package)}>
                      {raising === g.package.id ? "Raising…" : "Raise this visit"}
                    </button>
                  )}
                </th>
              </tr>
              {g.tasks.map((t) => (
                <tr key={t.id}>
                  <td>{t.name}</td>
                  <td><SubjectCell subject={t.subject} at={t.at} /></td>
                  <td className="maint-nowrap"><DueChip task={t} /></td>
                  <td>{t.open_work_order
                    ? <Link to={workOrderPath(t.open_work_order.id)}>#{t.open_work_order.number}</Link>
                    : <span className="text-muted sm">none yet</span>}</td>
                </tr>
              ))}
            </Fragment>
          ))}
          </tbody>
        </table></div>
      )}
    </Panel.Section>
  );
}

// Closed: every closed and cancelled work order, newest first, searched on the server.
function ClosedTab({ navigate }) {
  const [query, setQuery] = useState("");
  const [found, setFound] = useState(null);
  const [failed, setFailed] = useState(null);
  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    let live = true;
    setFailed(null);
    const wait = setTimeout(() => {
      listMaintenanceWorkOrders({ status: "done", query, limit: CLOSED_LIMIT })
        .then((d) => { if (live) { setFound(d); setFailed(null); } })
        .catch((e) => live && setFailed(e));
    }, query ? 250 : 0);
    return () => { live = false; clearTimeout(wait); };
  }, [query, attempt]);
  const rows = found?.work_orders;
  const phone = usePhone();
  return (
    <section className="card">
      <div className="tablebar section-tablebar maint-filters">
        <span className="count">
          {rows == null ? (failed ? "" : "Loading…") : found.total > rows.length
            ? `The newest ${rows.length} of ${found.total}` : `${found.total} ${found.total === 1 ? "work order" : "work orders"}`}
        </span>
        <span className="grow" />
        <ListSearch value={query} onChange={setQuery} placeholder="Search closed work orders…" />
      </div>
      {failed && <LoadFailed what="Couldn't load the closed work orders." error={failed} onRetry={() => setAttempt((n) => n + 1)} />}
      {rows == null ? null : rows.length === 0 ? (
        <EmptyState inline>{query ? "Nothing closed matches." : "None closed yet."}</EmptyState>
      ) : phone ? <ClosedCards rows={rows} /> : (
        <div className="maint-scroll"><table className="table">
          <thead><tr><th>#</th><th>Title</th><th>On</th><th>Closed</th><th>What was done</th></tr></thead>
          <tbody>
            {rows.map((w) => (
              <tr key={w.id} className="is-clickable" onClick={rowOpen(navigate, workOrderPath(w.id))}>
                <td>{w.number}</td>
                <td>
                  <RowLink to={workOrderPath(w.id)}>{w.title}</RowLink>
                  {w.package && <div className="text-muted sm">{w.package.name}</div>}
                </td>
                <td><SubjectCell subject={w.subject} at={w.item_at} link={false} /></td>
                <td className="text-muted sm maint-nowrap">{fmtDate(w.closed)}</td>
                <td className={w.status === "cancelled" ? "text-muted sm" : undefined}>{doneText(w)}</td>
              </tr>
            ))}
          </tbody>
        </table></div>
      )}
    </section>
  );
}
