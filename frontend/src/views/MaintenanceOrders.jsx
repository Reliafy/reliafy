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
import { SectionHeader, SectionToolbar, ListFilter } from "../components/SectionPage.jsx";
import Section from "../components/ui/Section.jsx";
import { matches } from "../components/ListSearch.jsx";
import NewWorkOrderModal from "../components/NewWorkOrderModal.jsx";
import Tabs, { panelId, tabId } from "../components/ui/Tabs.jsx";
import { PlusIcon, RowActions, RowLink, RowMore, rowOpen } from "../components/LibRows.jsx";
import { CancelWorkOrder, EditWorkOrder } from "./MaintenanceWorkOrder.jsx";
import { DueChip, LocationPicker, Proposals, flatten, fmtDate } from "../components/MaintenanceParts.jsx";
import { NewPositionModal, SubjectCell, TimeZoneNudge } from "./MaintenanceHome.jsx";
import {
  DUE_HORIZON_KEY, LEGAL_MARK, ORDER_TABS, createDetail, createLabel, createPlan, doneText, dueDays, dueHorizon, dueHorizonParams,
  canRaise, dueSearchText, groupDue,
  inArea, isOfKind, isOpenOrder, linesText, orderCardMeta, orderLateText, orderPackage, orderTab, ordersSummary, packagePath, splitOpen, undatedRows, workOrderPath,
} from "../maintenanceOrders.js";
import { lateBy, missedText, owedOf } from "../visitLate.js";
import { withItText } from "../visitsMeet.js";
import Chip from "../components/ui/Chip.jsx";
import { horizonText, rememberHorizon, rememberedHorizon } from "../horizon.js";
import DueHorizon from "../components/DueHorizon.jsx";
import OrdersExport from "../components/OrdersExport.jsx";
import OrdersPickBar, { WhoLeft } from "../components/OrdersBulk.jsx";
import OrderViews from "../components/OrderViews.jsx";
import useAddressWords from "../components/useAddressWords.js";
import { waitsText } from "../relatedJobs.js";
import { PriorityChip, usePeople } from "../components/PeopleParts.jsx";
import {
  PRIORITY_FILTER, isPersons, isPriority, leadText, peopleText, personFilter, stillTicked, usesPeople, usesPriority,
} from "../maintenancePeople.js";
import { Checkbox } from "../components/ui/Controls.jsx";
import usePhone from "../usePhone.js";
import { explorerPath } from "../assetTree.js";
import { ORDERS_LABEL } from "../navigation.js";
import { subjectPath } from "../maintenanceSubjects.js";
import "./Maintenance.css";
import LoadFailed from "../components/LoadFailed.jsx";
import { plainLoadError } from "../components/loadFailed.js";
import Loading from "../components/ui/Loading.jsx";
import Callout from "../components/ui/Callout.jsx";
import SheetImportPane from "../components/SheetImportPane.jsx";
import Toast from "../components/ui/Toast.jsx";
import EmptyState from "../components/ui/EmptyState.jsx";
import { useViewOnly, ViewOnlyNote } from "../components/MaintenanceDoor.jsx";

const HELP = { guide: "maintenance-work-orders" };

const KINDS = [
  { value: "", label: "Every kind" },
  { value: "task", label: "From a task" },
  { value: "package", label: "From a package" },
  { value: "hand", label: "Added by hand" },
  { value: "law", label: LEGAL_MARK },
];

// How many closed work orders a search shows at once (the newest first).
const CLOSED_LIMIT = 200;

// Maintenance › Orders: the open work orders (overdue first), what's due soon
// (grouped by package, with "Create N work orders"), and the closed ones.
export default function MaintenanceOrders() {
  const viewOnly = useViewOnly();
  const navigate = useNavigate();
  const [params, setParams] = useSearchParams();
  const tab = orderTab(params.get("tab"));
  // How far ahead Due soon looks: the address's, else this viewer's last choice, else 30 days.
  const [remembered] = useState(() => rememberedHorizon(DUE_HORIZON_KEY));
  const horizon = dueHorizon(params, remembered);
  const days = dueDays(horizon);
  const locationId = params.get("location") || "";
  // Whose, and how urgent: the same two on the Open and Closed tabs.
  const who = { person: params.get("person") || "", priority: params.get("priority") || "" };

  const people = usePeople();
  const [data, setData] = useState(null);
  const [error, setError] = useState(null);
  const [modal, setModal] = useState(null); // "position" | "wo"
  const [importing, setImporting] = useState(false); // another system's sheet, in the list's place
  const [said, setSaid] = useState(null);
  const phone = usePhone();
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
    getMaintenanceSettings().then((s) => setDigest(s.digest_available ? !!s.digest : null)).catch(() => {});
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
    // Another tab starts with nothing searched for, and of every kind.
    if (key === "tab") ["q", "kind"].forEach((k) => next.delete(k));
    setParams(next, { replace: true });
  };
  // Every tab's search box, in the address so that a link or a saved view holds it.
  const [query, setQuery] = useAddressWords(params.get("q") || "", (words) => setParam("q", words.trim()));
  const search = { query, setQuery };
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
  // Several changed at once, or given to somebody else.
  const changed = (text) => {
    setSaid(text);
    refresh();
    people.refresh();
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
        primary={data?.tree?.length > 0 ? <button disabled={!!viewOnly} onClick={() => setModal("wo")}><PlusIcon /> New work order</button> : null}
        actions={<button disabled={!!viewOnly} className="secondary" onClick={() => setImporting(true)}>Import from a spreadsheet</button>}
      />
      <ViewOnlyNote />
      {error && !loadError && <Callout tone="danger">{plainLoadError(error)}</Callout>}
      {data && <TimeZoneNudge zone={data.time_zone} onSet={refresh} />}
      {importing ? (
        <SheetImportPane start="work_orders" subject={ORDERS_LABEL} phone={phone} onClose={() => setImporting(false)}
                         onDone={(text) => { setImporting(false); setSaid(text); refresh(); }} />
      ) : data === null ? (
        loadError ? <LoadFailed what="Couldn't load your work orders." error={loadError} onRetry={refresh} />
          : <Loading card />
      ) : data.tree.length === 0 ? (
        <EmptyState level={2} title="No work orders yet"
                    body={<>A work order is for something you look after, so an asset comes first. Add one in{" "}
                      <Link to="/asset-register">Assets</Link>, or add a single position here.</>}
                    action={viewOnly ? null : <button onClick={() => setModal("position")}><PlusIcon /> New position</button>} />
      ) : (
        <>
          <Proposals proposals={data.proposals} onDecided={refresh} />
          <p className="maint-answer">
            {ordersSummary({ open: data.open_work_orders || [], due, horizon, today: data.today, late: data.late })}
          </p>
          <WhoLeft team={people} viewOnly={!!viewOnly} onDone={changed} />
          <Tabs tabs={ORDER_TABS} value={tab} onChange={(id) => setParam("tab", id === "open" ? "" : id)}
                label="Work orders" idPrefix="orders" />
          <OrderViews tab={tab} params={params} horizon={horizon} navigate={navigate} viewOnly={!!viewOnly} onSaid={setSaid} />
          <div role="tabpanel" id={panelId("orders")} aria-labelledby={tabId("orders", tab)}>
            {tab === "open" && (
              <OpenTab rows={openWork} today={data.today} locations={locations} locationId={locationId}
                       onLocation={(v) => setParam("location", v)} navigate={navigate} onChanged={refresh}
                       who={who} onWho={setParam} team={people} onTogether={changed}
                       {...search} kind={params.get("kind") || ""} onKind={(v) => setParam("kind", v)} />
            )}
            {tab === "due" && (
              <DueTab rows={due} undated={data?.undated} horizon={horizon} days={days} onHorizon={setHorizon}
                      locations={locations} locationId={locationId} onLocation={(v) => setParam("location", v)}
                      onCreated={refresh} onError={setError} navigate={navigate} {...search} />
            )}
            {tab === "closed" && <ClosedTab navigate={navigate} who={who} onWho={setParam} team={people} {...search} />}
          </div>

          {digest !== null && (
            <Switch checked={digest} onChange={toggleDigest} label="Email me when new work orders are raised for tasks coming due" />
          )}
        </>
      )}

      {said && <Toast message={said} duration={8000} onClose={() => setSaid(null)} />}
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
    </div>
  );
}

// The two filters of who does the work and how urgent it is, each there once a work order on the list has one
// (or the address asks).
function WhoFilters({ rows, team, who, onWho }) {
  return (
    <>
      {(who.person || usesPeople(rows)) && (
        <ListFilter label="Assigned to" value={who.person} onChange={(v) => onWho("person", v)} options={personFilter(rows, team, who.person)} />
      )}
      {(who.priority || usesPriority(rows)) && (
        <ListFilter label="Priority" value={who.priority} onChange={(v) => onWho("priority", v)} options={PRIORITY_FILTER} />
      )}
    </>
  );
}

// Open: the overdue ones first (only when something is late), then the rest by due date.
//   who {person, priority}, onWho(key, value): the filters in the address
//   onTogether(said): several were changed at once (OrdersBulk.jsx)
function OpenTab({ rows, today, locations, locationId, onLocation, navigate, onChanged, who, onWho, team, onTogether, query, setQuery, kind, onKind }) {
  const viewOnly = useViewOnly();
  const { person, priority } = who;
  const me = team.members?.find((m) => m.me)?.uid || null;
  const shown = useMemo(() => (rows || []).filter((w) =>
    isOfKind(w, kind) && isPersons(w, person, me) && isPriority(w, priority)
    && matches(query, String(w.number), `#${w.number}`, w.title, w.subject?.name, w.location?.name, w.trade, w.package?.name, w.assignee, w.external_id)),
  [rows, query, kind, person, priority, me]);
  const { overdue, open } = splitOpen(shown, today);
  // On a phone each work order is a card row (title, then "18 days late · place"): the
  // table's Due column fell off the side of a narrow card.
  const phone = usePhone();
  const List = phone ? OpenCards : OpenTable;
  // A row's ⋯: Open, Edit, its package, then Cancel work order… last (the work order page's own forms).
  const [cancelling, setCancelling] = useState(null);
  const [editing, setEditing] = useState(null);
  const actionsOf = (w) => orderRowActions(w, navigate, {
    onEdit: viewOnly ? null : () => setEditing(w), onCancel: viewOnly ? null : () => setCancelling(w),
  });
  // The rows ticked, to change together; none for somebody who may only read.
  const [marks, setMarks] = useState(() => new Set());
  const ticked = stillTicked(marks, shown);
  const tick = (ids, on) => setMarks(new Set([...ticked.map((w) => w.id).filter((id) => !ids.includes(id)), ...(on ? ids : [])]));
  const pick = viewOnly ? null : { ticked: new Set(ticked.map((w) => w.id)), tick };
  const list = { today, navigate, actionsOf, pick, people: usesPeople(rows) };
  return (
    <>
      <SectionToolbar
        className="maint-filters"
        count={rows == null ? "Loading…" : shown.length === rows.length
          ? `${rows.length} open` : `${shown.length} of ${rows.length} open`}
        search={{ value: query, onChange: setQuery, placeholder: "Search open orders…" }}
      >
        {locations?.length > 0 && (
          <label className="maint-row text-muted mt-0 gap-2">
            In
            <LocationPicker locations={locations} value={locationId} emptyLabel="Every location" onChange={onLocation} />
          </label>
        )}
        <ListFilter label="Kind" value={kind} onChange={onKind} options={KINDS} />
        <WhoFilters rows={rows || []} team={team} who={who} onWho={onWho} />
        <OrdersExport tab="open" locationId={locationId} kind={kind} query={query} person={person} priority={priority} disabled={!shown.length} />
      </SectionToolbar>
      {rows == null ? null : rows.length === 0 ? (
        <EmptyState inline>{locationId ? "None open there." : "None open."}</EmptyState>
      ) : shown.length === 0 ? (
        <EmptyState inline>Nothing open matches.</EmptyState>
      ) : (
        <>
          {overdue.length > 0 && (
            <Section className="ruled" title={<span className="maint-overdue">Late</span>} label="Late" count={overdue.length}>
              <List rows={overdue} {...list} />
            </Section>
          )}
          {open.length > 0 && (overdue.length > 0 ? (
            <Section className="ruled" title="Open" count={open.length}>
              <List rows={open} {...list} />
            </Section>
          ) : <List rows={open} {...list} />)}
          <OrdersPickBar rows={ticked} team={team} onClear={() => setMarks(new Set())}
                         onDone={(text) => { setMarks(new Set()); onTogether(text); }} />
        </>
      )}
      {editing && (
        <EditWorkOrder wo={editing} onClose={() => setEditing(null)} onMoved={onChanged}
                       onDone={() => { setEditing(null); onChanged?.(); }} />
      )}
      {cancelling && (
        <CancelWorkOrder wo={cancelling} onClose={() => setCancelling(null)}
                         onDone={() => { setCancelling(null); onChanged?.(); }} />
      )}
    </>
  );
}

// A work order row's ⋯ (RowActions, RowMore): Open, Edit…, its package, then Cancel work
// order…, the two for one still to be done (planned, in progress or waiting too). `onEdit` and
// `onCancel` are left out for the closed ones' list.
function orderRowActions(w, navigate, { onEdit = null, onCancel = null } = {}) {
  return {
    to: workOrderPath(w.id),
    open: () => navigate(workOrderPath(w.id)),
    name: `#${w.number} ${w.title}`,
    actions: [onEdit && isOpenOrder(w) && { id: "edit", label: "Edit…", onSelect: onEdit },
      w.package && { id: "package", label: `Open ${w.package.name}`, onSelect: () => navigate(packagePath(w.package.id)) }],
    onDelete: onCancel && isOpenOrder(w) ? onCancel : null,
    deleteLabel: "Cancel work order…",
  };
}

//   pick    {ticked (ids), tick(ids, on)}, or null: no tick boxes
//   people  somebody on the list is assigned: the column shows
function OpenTable({ rows, today, navigate, actionsOf, pick, people }) {
  const n = pick ? rows.filter((w) => pick.ticked.has(w.id)).length : 0;
  const all = n === rows.length;
  return (
    <div className="lib maint-scroll"><table className="table">
      <thead><tr>
        {pick && (
          <th className="lib-pick">
            <Checkbox aria-label="Tick every work order here" checked={all} ref={(el) => { if (el) el.indeterminate = n > 0 && !all; }}
                      onChange={() => pick.tick(rows.map((w) => w.id), !all)} />
          </th>
        )}
        <th>#</th><th>Title</th><th>On</th><th>Location</th><th>Trade</th>{people && <th>Assigned to</th>}<th>Due</th><th>Lines</th>
        <th><span className="sr-only">Actions</span></th></tr></thead>
      <tbody>
        {rows.map((w) => {
          const late = orderLateText(w, today);
          return (
            <tr key={w.id} className="is-clickable" onClick={rowOpen(navigate, workOrderPath(w.id))}>
              {pick && (
                <td className="lib-pick" onClick={(e) => e.stopPropagation()}>
                  <Checkbox aria-label={`Tick #${w.number} ${w.title}`} checked={pick.ticked.has(w.id)} onChange={(e) => pick.tick([w.id], e.target.checked)} />
                </td>
              )}
              <td>{w.number}</td>
              <td>
                <div className="lib-name">
                  <RowLink to={workOrderPath(w.id)}>{w.title}</RowLink>
                  {w.priority && <> <span><PriorityChip priority={w.priority} /></span></>}
                  {w.by_law && <> <span><Chip>{LEGAL_MARK}</Chip></span></>}
                  {w.under_warranty && <span className="maint-badge">warranty</span>}
                </div>
                {orderPackage(w) && <div className="text-muted sm">{orderPackage(w)}</div>}
                {waitsText(w) && <div className="text-muted sm">{waitsText(w)}</div>}
              </td>
              <td><SubjectCell subject={w.subject} at={w.item_at} link={false} /></td>
              <td className="text-muted sm">{w.location?.name || "—"}</td>
              <td className="text-muted sm">{w.trade || "—"}</td>
              {people && <td className="text-muted sm" title={peopleText(w.people)}>{leadText(w.people) || "—"}</td>}
              <td className="maint-nowrap">
                <span className="text-muted sm">{fmtDate(w.due)}</span>
                {late
                  ? <> <span className="chip chip-danger">{late}</span></>
                  : w.overdue && <> <span className="chip chip-danger">late</span></>}
              </td>
              <td className="text-muted sm maint-nowrap">{linesText(w) || "—"}</td>
              <RowActions item={w} {...actionsOf(w)} />
            </tr>
          );
        })}
      </tbody>
    </table></div>
  );
}

// The open work orders on a phone: one card row each, "#12 Title", then when and where.
function OpenCards({ rows, today, actionsOf, pick }) {
  return (
    <ul className="maint-cards">
      {rows.map((w) => {
        const m = orderCardMeta(w, today, fmtDate);
        const a = actionsOf(w);
        return (
          <li key={w.id}>
            {pick && (
              <Checkbox className="maint-card-pick" aria-label={`Tick #${w.number} ${w.title}`} checked={pick.ticked.has(w.id)}
                        onChange={(e) => pick.tick([w.id], e.target.checked)} />
            )}
            <Link to={workOrderPath(w.id)} className="maint-card-row">
              <span className="maint-card-title">#{w.number} {w.title}
                {w.priority && <> <PriorityChip priority={w.priority} /></>}
                {w.by_law && <> <Chip>{LEGAL_MARK}</Chip></>}
                {w.under_warranty && <> <span className="maint-badge">warranty</span></>}</span>
              <span className="maint-card-meta text-muted sm">
                <span className={m.late ? "maint-card-late" : undefined}>{m.when}</span>
                {[m.where, orderPackage(w), leadText(w.people), linesText(w), waitsText(w)].filter(Boolean).map((t) => ` · ${t}`).join("")}
              </span>
            </Link>
            <RowMore name={a.name} actions={[{ id: "open", label: "Open", onSelect: a.open }, ...a.actions]}
                     onDelete={a.onDelete} deleteLabel={a.deleteLabel} />
          </li>
        );
      })}
    </ul>
  );
}

// The closed work orders on a phone: "#12 Title", then when it closed and what was done.
function ClosedCards({ rows, actionsOf }) {
  return (
    <ul className="maint-cards">
      {rows.map((w) => {
        const a = actionsOf(w);
        return (
        <li key={w.id}>
          <Link to={workOrderPath(w.id)} className="maint-card-row">
            <span className="maint-card-title">#{w.number} {w.title}</span>
            <span className="maint-card-meta text-muted sm">
              {[`Closed ${fmtDate(w.closed)}`, doneText(w), w.subject?.name, leadText(w.people)].filter(Boolean).join(" · ")}
            </span>
          </Link>
          <RowMore name={a.name} actions={[{ id: "open", label: "Open", onSelect: a.open }, ...a.actions]} />
        </li>
        );
      })}
    </ul>
  );
}

// A due task's ⋯: Open (what it's on: its page lists its tasks), then its open work order and
// its package, where it has them.
function dueRowActions(t, pkg, navigate) {
  return [
    t.open_work_order && { id: "order", label: `Open work order #${t.open_work_order.number}`, onSelect: () => navigate(workOrderPath(t.open_work_order.id)) },
    pkg && { id: "package", label: `Open ${pkg.name}`, onSelect: () => navigate(packagePath(pkg.id)) },
  ].filter(Boolean);
}

const UNDATED_SHOWN = 5;

// What Due soon can't list: tasks with nothing to date them by, each with what it needs and the way there.
function Undated({ rows }) {
  return (
    <section aria-label="Tasks with no due date">
      <p className="text-muted m-0">{rows.length === 1 ? "1 task has no due date, so it isn't listed:" : `${rows.length} tasks have no due date, so they aren't listed:`}</p>
      <ul className="text-muted m-0">
        {rows.slice(0, UNDATED_SHOWN).map((t) => (
          <li key={t.id} className="wrap-anywhere">
            {t.position ? <Link to={explorerPath("positions", { sel: t.position, tab: "maintenance", mtask: t.id })}>{t.name}</Link> : t.name}
            {t.where ? ` on ${t.where}` : ""}: needs {t.why}
          </li>
        ))}
        {rows.length > UNDATED_SHOWN && <li>{rows.length - UNDATED_SHOWN} more</li>}
      </ul>
    </section>
  );
}

// Due soon: the tasks coming due in the window, grouped by package, then those in none.
function DueTab({ rows, undated, horizon, days, onHorizon, locations, locationId, onLocation, onCreated, onError, navigate, query, setQuery }) {
  const viewOnly = useViewOnly();
  const [creating, setCreating] = useState(false);
  const [made, setMade] = useState(null);
  const [raising, setRaising] = useState(null);
  const [raised, setRaised] = useState(null);
  // One site (the same choice as the Open tab's): the tasks whose work is there; then the search.
  const here = (rows || []).filter((t) => inArea(t, locationId));
  const shown = here.filter((t) => matches(query, ...dueSearchText(t)));
  const where = locationId && locations?.find((l) => l.id === locationId)?.name;
  const missing = undatedRows(undated, locationId);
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
  const within = `due in the next ${horizonText(horizon)}${where ? ` in ${where}` : ""}`;
  return (
    <>
      {plan.total > 0 && (
        <div className="cluster">
          <button className="secondary" onClick={create} disabled={!!viewOnly || creating}>{creating ? "Creating…" : createLabel(plan)}</button>
          <span className="text-muted">{createDetail(plan)}</span>
        </div>
      )}
      {raised && (
        <p className="text-muted" role="status">
          {raised.raised ? "Raised " : "Already open: "}
          <Link to={workOrderPath(raised.work_order.id)}>#{raised.work_order.number}</Link> for {raised.name}
          {raised.lines_added ? `, with ${raised.lines_added} more ${raised.lines_added === 1 ? "line" : "lines"}` : ""}{withItText(raised)}.
        </p>
      )}
      {made != null && (
        <p className="text-muted" role="status">
          {made.n === 0 ? `No new work orders: everything due in the next ${made.over} has one.`
            : `${made.n} work order${made.n === 1 ? "" : "s"} created for what's due in the next ${made.over}.`}
        </p>
      )}
      <SectionToolbar
        className="maint-filters"
        count={rows == null ? "Loading…" : shown.length !== rows.length ? `${shown.length} of ${rows.length} tasks ${within}`
          : `${rows.length} ${rows.length === 1 ? "task" : "tasks"} ${within}`}
        search={{ value: query, onChange: setQuery, placeholder: "Search what's due…" }}
      >
        {locations?.length > 0 && (
          <label className="maint-row text-muted mt-0 gap-2">
            In
            <LocationPicker locations={locations} value={locationId} emptyLabel="Every location" onChange={onLocation} />
          </label>
        )}
        <DueHorizon value={horizon} onChange={onHorizon} />
      </SectionToolbar>
      {missing.length > 0 && <Undated rows={missing} />}
      {rows == null ? null : rows.length === 0 ? (
        <EmptyState inline>Nothing due.</EmptyState>
      ) : shown.length === 0 ? (
        <EmptyState inline>{here.length === 0 ? "Nothing due there." : "Nothing due matches."}</EmptyState>
      ) : (
        <div className="lib list-rows maint-scroll"><table className="table">
          <thead><tr><th>Task</th><th>On</th><th>Due</th><th>Work order</th><th><span className="sr-only">Actions</span></th></tr></thead>
          <tbody>
          {groupDue(shown).map((g) => {
            // Its visit has passed with no work order raised for it.
            const owed = g.package && g.package.active !== false ? owedOf(g.tasks) : null;
            return (
            <Fragment key={g.key}>
              <tr className="lib-group">
                <th colSpan={5} scope="colgroup">
                  {g.package
                    ? <><Link to={packagePath(g.package.id)}>{g.package.name}</Link>
                      {g.package.active === false && <span> · paused</span>}</>
                    : "Not in a package"}
                  <span> · {g.tasks.length} {g.tasks.length === 1 ? "task" : "tasks"}</span>
                  {owed?.late && <> <Chip tone="danger">{lateBy(owed)} late</Chip></>}
                  {missedText(owed) && <span> · {missedText(owed)}</span>}
                  {g.package?.open_work_order && <span> · <Link to={workOrderPath(g.package.open_work_order.id)}>#{g.package.open_work_order.number} is open</Link></span>}
                  {canRaise(g) && (
                    <button type="button" className="secondary sm maint-group-btn" disabled={!!viewOnly || raising === g.package.id}
                            onClick={() => raise(g.package)}>
                      {raising === g.package.id ? "Raising…" : "Raise this visit"}
                    </button>
                  )}
                </th>
              </tr>
              {g.tasks.map((t) => {
                const on = subjectPath(t.subject);
                return (
                  <tr key={t.id} className={on ? "is-clickable" : undefined} onClick={on ? rowOpen(navigate, on) : undefined}>
                    <td>{on ? <RowLink to={on}>{t.name}</RowLink> : <span className="lib-name">{t.name}</span>}
                      {t.source === "statutory" && <> <Chip>{LEGAL_MARK}</Chip></>}</td>
                    <td><SubjectCell subject={t.subject} at={t.at} /></td>
                    <td className="maint-nowrap"><DueChip task={t} /></td>
                    <td>{t.open_work_order
                      ? <Link to={workOrderPath(t.open_work_order.id)}>#{t.open_work_order.number}</Link>
                      : <span className="text-muted sm">not raised yet</span>}</td>
                    <RowActions name={t.name} to={on || undefined} actions={dueRowActions(t, g.package, navigate)} />
                  </tr>
                );
              })}
            </Fragment>
            );
          })}
          </tbody>
        </table></div>
      )}
    </>
  );
}

// Closed: every closed and cancelled work order, newest first, searched on the server.
function ClosedTab({ navigate, who, onWho, team, query, setQuery }) {
  const { person, priority } = who;
  const actionsOf = (w) => orderRowActions(w, navigate);
  const [found, setFound] = useState(null);
  const [failed, setFailed] = useState(null);
  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    let live = true;
    setFailed(null);
    const wait = setTimeout(() => {
      listMaintenanceWorkOrders({ status: "done", query, limit: CLOSED_LIMIT, person, priority })
        .then((d) => { if (live) { setFound(d); setFailed(null); } })
        .catch((e) => live && setFailed(e));
    }, query ? 250 : 0);
    return () => { live = false; clearTimeout(wait); };
  }, [query, attempt, person, priority]);
  const rows = found?.work_orders;
  const people = usesPeople(rows);
  const phone = usePhone();
  return (
    <>
      <SectionToolbar
        className="maint-filters"
        count={rows == null ? (failed ? "" : "Loading…") : found.total > rows.length
          ? `The newest ${rows.length} of ${found.total}` : `${found.total} ${found.total === 1 ? "work order" : "work orders"}`}
        search={{ value: query, onChange: setQuery, placeholder: "Search closed orders…" }}
      >
        <WhoFilters rows={rows || []} team={team} who={who} onWho={onWho} />
        <OrdersExport tab="done" query={query} person={person} priority={priority} disabled={!rows?.length} />
      </SectionToolbar>
      {failed && <LoadFailed what="Couldn't load the closed work orders." error={failed} onRetry={() => setAttempt((n) => n + 1)} />}
      {rows == null ? null : rows.length === 0 ? (
        <EmptyState inline>{query || person || priority ? "Nothing closed matches." : "None closed yet."}</EmptyState>
      ) : phone ? <ClosedCards rows={rows} actionsOf={actionsOf} /> : (
        <div className="lib maint-scroll"><table className="table">
          <thead><tr><th>#</th><th>Title</th><th>On</th>{people && <th>Assigned to</th>}<th>Closed</th><th>What was done</th>
            <th><span className="sr-only">Actions</span></th></tr></thead>
          <tbody>
            {rows.map((w) => (
              <tr key={w.id} className="is-clickable" onClick={rowOpen(navigate, workOrderPath(w.id))}>
                <td>{w.number}</td>
                <td>
                  <RowLink to={workOrderPath(w.id)}>{w.title}</RowLink>
                  {w.priority && <> <span><PriorityChip priority={w.priority} /></span></>}
                  {orderPackage(w) && <div className="text-muted sm">{orderPackage(w)}</div>}
                </td>
                <td><SubjectCell subject={w.subject} at={w.item_at} link={false} /></td>
                {people && <td className="text-muted sm" title={peopleText(w.people)}>{leadText(w.people) || "—"}</td>}
                <td className="text-muted sm maint-nowrap">{fmtDate(w.closed)}</td>
                <td className={w.status === "cancelled" ? "text-muted sm" : undefined}>{doneText(w)}</td>
                <RowActions item={w} {...actionsOf(w)} />
              </tr>
            ))}
          </tbody>
        </table></div>
      )}
    </>
  );
}
