import { useCallback, useEffect, useMemo, useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { downloadToBuy, getRunOut, getStores, getToBuy, listPartOrders } from "../api.js";
import { useWorkManagementOn } from "../ConfigProvider.jsx";
import { RowActions, RowLink, rowOpen } from "../components/LibRows.jsx";
import LoadFailed from "../components/LoadFailed.jsx";
import { ViewOnlyNote, useViewOnly } from "../components/MaintenanceDoor.jsx";
import { fmtDate } from "../components/MaintenanceParts.jsx";
import { NewPartModal } from "../components/PartForms.jsx";
import { ListFilter, SectionHeader, SectionToolbar, countText } from "../components/SectionPage.jsx";
import { Free } from "../components/PartStock.jsx";
import SheetImportPane from "../components/SheetImportPane.jsx";
import StoreDialogs, { cancelOrder, orderActions, stockActions } from "../components/StoreDialogs.jsx";
import Callout from "../components/ui/Callout.jsx";
import Chip from "../components/ui/Chip.jsx";
import EmptyState from "../components/ui/EmptyState.jsx";
import Fold from "../components/ui/Fold.jsx";
import Horizon from "../components/ui/Horizon.jsx";
import Loading from "../components/ui/Loading.jsx";
import Section from "../components/ui/Section.jsx";
import Tabs, { panelId, tabId } from "../components/ui/Tabs.jsx";
import Toast from "../components/ui/Toast.jsx";
import { rememberHorizon, rememberedHorizon, wholeDays } from "../horizon.js";
import usePhone from "../usePhone.js";
import { workOrderPath } from "../maintenanceOrders.js";
import { exactCost } from "../money.js";
import { labelsPath } from "../labels.js";
import { STORES_LABEL } from "../navigation.js";
import {
  AHEAD_KEY, AHEAD_MAX, AHEAD_MAX_WHY, AHEAD_PRESETS, AHEAD_UNITS, ORDER_SHOWS, STOCK_SHOWS, STORE_TABS, aheadFrom, aheadParams, amount, buySentence, comingText,
  buyNote, elsewhereText, isShort, orderStatus, ordersSentence, partPath, partTitle, runOutLeavesOut, runOutSentence, shownOrders, shownStock,
  stockChips, stockMoney, stockSentence, storeOptions, storeTab, workLine,
} from "../stores.js";
import "./Maintenance.css";
import "./MaintenanceStores.css";

const HELP = { guide: "parts-and-stores" };

// Maintenance › Stores: what's on the shelf in each store and what open jobs need of it, what runs out for the
// work coming, what's on order, and what to buy. Nothing is reserved: what's needed is worked out from the jobs
// and the plan each time (backend/maintenance/part_needs.py).
export default function MaintenanceStores() {
  const viewOnly = useViewOnly();
  const navigate = useNavigate();
  const [params, setParams] = useSearchParams();
  const tab = storeTab(params.get("tab"));
  const [data, setData] = useState(null);
  const [error, setError] = useState(null);
  const [version, setVersion] = useState(0);
  const [modal, setModal] = useState(null);
  const [importing, setImporting] = useState(false); // another system's sheet of parts and stock, in the list's place
  const [said, setSaid] = useState(null);
  const phone = usePhone();
  const load = useCallback(() => {
    setError(null);
    getStores().then(setData).catch((e) => setError(e.message));
  }, []);
  useEffect(() => { load(); }, [load, version]);
  const parts = useMemo(() => {
    const seen = new Map((data?.rows || []).map((r) => [r.part.id, r.part]));
    return [...seen.values()];
  }, [data]);
  // How far ahead Running out and To buy look: from the address, else this viewer's last choice.
  const [remembered] = useState(() => rememberedHorizon(AHEAD_KEY));
  const ahead = aheadFrom(params, remembered);
  const set = (changes) => setParams((p) => {
    const next = new URLSearchParams(p);
    for (const [key, value] of Object.entries(changes)) if (value) next.set(key, value); else next.delete(key);
    return next;
  }, { replace: true });
  const look = (h) => { rememberHorizon(AHEAD_KEY, h); set(aheadParams(h)); };
  const done = (text) => { setModal(null); setVersion((v) => v + 1); setSaid({ text, at: Date.now() }); };
  const shared = { version, viewOnly, open: setModal };
  const horizon = (
    <Horizon size="compact" label="Look ahead" value={ahead} onChange={look} presets={AHEAD_PRESETS} units={AHEAD_UNITS} whole max={AHEAD_MAX} maxWhy={AHEAD_MAX_WHY} />
  );
  return (
    <div className="app">
      <SectionHeader section="maintenance" title={STORES_LABEL} help={HELP}
        purpose="What's on the shelf, what the work needs, what's on order and what to buy."
        actions={<>
          <button className="secondary" disabled={!!viewOnly} onClick={() => setImporting(true)}>Import from a spreadsheet</button>
          <button className="secondary" disabled={!!viewOnly} onClick={() => setModal({ is: "new" })}>New part…</button>
        </>}
        primary={<button disabled={!!viewOnly || !parts.length} onClick={() => setModal({ is: "order" })}>Order parts…</button>}
        menu={data?.stores.length ? <button className="ovm-item" onClick={() => navigate(labelsPath({ store: params.get("store") || "all" }))}>Print shelf labels…</button> : null}
      />
      <ViewOnlyNote />
      {error ? <LoadFailed what="Couldn't load the stores." error={error} onRetry={load} /> : importing ? (
        <SheetImportPane start="parts" subject={STORES_LABEL} phone={phone} onClose={() => setImporting(false)}
                         onDone={(text) => { setImporting(false); done(text); }} />
      ) : !data ? <Loading card /> : (
        <>
          <Tabs tabs={STORE_TABS} value={tab} onChange={(t) => set({ tab: t === "stock" ? "" : t })} label="The stores" idPrefix="stores" />
          <div role="tabpanel" id={panelId("stores")} aria-labelledby={tabId("stores", tab)}>
            {tab === "stock" && <StockTab data={data} store={params.get("store") || ""} onStore={(id) => set({ store: id })} {...shared} />}
            {tab === "short" && <ShortTab days={wholeDays(ahead)} horizon={horizon} {...shared} />}
            {tab === "orders" && <OrdersTab {...shared} />}
            {tab === "buy" && <BuyTab days={wholeDays(ahead)} horizon={horizon} {...shared} />}
          </div>
          {modal?.is === "new" ? (
            <NewPartModal onClose={() => setModal(null)} onDone={(p) => done(`Added ${p.part_number}. Say how many are on the shelf from its ⋯.`)} />
          ) : (
            <StoreDialogs modal={modal} rows={data.rows} stores={data.stores} parts={parts} viewOnly={!!viewOnly} open={setModal}
                          onClose={() => setModal(null)} onDone={done} />
          )}
        </>
      )}
      {said && <Toast key={said.at} message={said.text} onClose={() => setSaid(null)} />}
    </div>
  );
}

const NoStore = ({ needed = 0 }) => <span className="text-muted">{needed ? "No store chosen" : "In no store"}</span>;

function StockTab({ data, store, onStore, viewOnly, open }) {
  const navigate = useNavigate();
  const workOrders = useWorkManagementOn();
  const [query, setQuery] = useState("");
  const [show, setShow] = useState("");
  const rows = useMemo(() => shownStock(data.rows, { store, show, query }), [data, store, show, query]);
  if (!data.rows.length) {
    return (
      <EmptyState title="No parts yet" level={2} guide={HELP.guide}
                  body="Add the parts you keep, or import a spreadsheet of them, then say how many are on the shelf and where." />
    );
  }
  const shows = workOrders ? STOCK_SHOWS : STOCK_SHOWS.filter((s) => s.value !== "short");
  return (
    <>
      {data.stores.length > 0 ? <p className="maint-answer">{stockSentence(data, store)}</p>
        : <p className="text-muted">No part is kept in a store yet. A part&apos;s ⋯ › Received, issued or counted… says how many are on the shelf, and where.</p>}
      <SectionToolbar className="maint-filters" count={countText(rows.length, data.rows.length, ["row", "rows"])}
                      search={{ value: query, onChange: setQuery, placeholder: "Search parts, shelves…" }}>
        {data.stores.length > 0 && <ListFilter label="Store" value={store} onChange={onStore} options={storeOptions(data)} />}
        <ListFilter label="Show" value={show} onChange={setShow} options={shows} />
      </SectionToolbar>
      {rows.length === 0 ? <EmptyState inline>No part matches.</EmptyState> : (
        <div className="lib list-rows maint-scroll store-list"><table className="table">
          <thead><tr><th>Part</th><th>Store</th><th className="num">On hand</th>
            {workOrders && <><th className="num">Needed<span className="th-unit">by open jobs</span></th><th className="num">Free</th></>}
            <th className="num">On order</th><th className="num lib-opt">Reorder at</th><th className="num lib-opt">Keep up to</th><th className="num lib-opt">Worth</th><th><span className="sr-only">Actions</span></th></tr></thead>
          <tbody>{rows.map((r) => (
            <tr key={`${r.part.id}:${r.location?.id || ""}`} className="is-clickable" onClick={rowOpen(navigate, partPath(r.part.id))}>
              <td className="store-part"><RowLink to={partPath(r.part.id)}>{partTitle(r.part)}</RowLink>{" "}
                {stockChips(r).map((c) => <Chip key={c.text} tone={c.tone}>{c.text}</Chip>)}</td>
              <td>{r.location ? r.location.name : <NoStore needed={r.needed} />}{r.shelf && <span className="text-muted sm"> · {r.shelf}</span>}</td>
              <td className={r.location ? "num" : "num store-zero"} data-label="On hand">{r.location ? amount(r.on_hand, r.part) : "—"}</td>
              {workOrders && <><td className={r.needed ? "num" : "num store-zero"} data-label="Needed">{amount(r.needed, r.part)}</td>
                <td className={isShort(r) ? "num maint-overdue" : r.needed && r.location ? "num" : "num store-zero"} data-label="Free"><Free r={r} /></td></>}
              <td className={r.on_order ? "num" : "num store-zero"} data-label="On order">{amount(r.on_order, r.part)}{r.on_order > 0 && <span className={r.late ? "cell-range maint-overdue sm" : "cell-range text-muted sm"}>{comingText(r)}</span>}</td>
              <td className="num lib-opt">{amount(r.reorder_point, r.part)}</td><td className="num lib-opt">{amount(r.keep_up_to, r.part)}</td>
              <td className="num lib-opt">{r.location ? stockMoney(r.value) : "—"}</td>
              <RowActions name={partTitle(r.part)} to={partPath(r.part.id)} actions={viewOnly ? [] : stockActions(r, open)} />
            </tr>
          ))}</tbody>
        </table></div>
      )}
    </>
  );
}

// An answer for so many days ahead: the last one stays while the next is worked out.
function useAhead(read, days, version) {
  const [state, setState] = useState({ data: null, error: null });
  const [again, setAgain] = useState(0);
  useEffect(() => {
    let live = true;
    read(days).then((data) => live && setState({ data, error: null })).catch((e) => live && setState({ data: null, error: e.message }));
    return () => { live = false; };
  }, [read, days, version, again]);
  return { ...state, retry: () => setAgain((n) => n + 1) };
}

function ShortTab({ days, horizon, version, viewOnly, open }) {
  const { data, error, retry } = useAhead(getRunOut, days, version);
  if (error) return <LoadFailed what="Couldn't work out what runs out." error={error} onRetry={retry} />;
  if (!data) return <Loading card label="Checking the work coming against the stores…" />;
  const out = runOutLeavesOut(data);
  return (
    <>
      <p className="maint-answer">{runOutSentence(data)}</p>
      <SectionToolbar className="maint-filters" count={data.short.length ? countText(data.short.length, data.short.length, ["part", "parts"]) : ""}>{horizon}</SectionToolbar>
      {data.short.length > 0 && <NeedTable rows={data.short} viewOnly={viewOnly} open={open} />}
      {data.no_store.length > 0 && (
        <Section className="ruled section-more" headingLevel={2} title="No store chosen">
          <p className="text-muted m-0">These are needed too, but nothing says which store they come from. Set one on the place the work is at, or on the job.</p>
          <NeedTable rows={data.no_store} viewOnly={viewOnly} open={open} noStore />
        </Section>
      )}
      {out.length > 0 && (
        <Callout tone="info" role={null}>
          {out.map((text) => <p key={text} className="m-0">{text}</p>)}
        </Callout>
      )}
    </>
  );
}

const WORKS = 3;
function NeedTable({ rows, viewOnly, open, noStore = false }) {
  const navigate = useNavigate();
  const actions = (r) => (viewOnly ? [] : [
    { id: "order", label: "Order more…", onSelect: () => open({ is: "order", part: r.part, store: r.location?.id, quantity: r.short || r.needed }) },
    !noStore && (r.elsewhere || []).length > 0 && { id: "move", label: `Move from ${r.elsewhere[0].location.name}…`,
      onSelect: () => open({ is: "move", part: r.part, from: r.elsewhere[0].location.id, to: r.location.id, quantity: Math.min(r.short, r.elsewhere[0].free) }) },
  ].filter(Boolean));
  return (
    <div className="lib list-rows maint-scroll store-list"><table className="table">
      <thead><tr><th>Part</th>{!noStore && <th>Store</th>}<th>{noStore ? "First needed" : "First short"}</th><th className="num">{noStore ? "Needed" : "Short by"}</th>
        {!noStore && <><th className="num">On hand</th><th className="num">On order</th><th className="num">Needed</th></>}<th>For</th>
        <th><span className="sr-only">Actions</span></th></tr></thead>
      <tbody>{rows.map((r) => (
        <tr key={`${r.part.id}:${r.location?.id || ""}`} className="is-clickable" onClick={rowOpen(navigate, partPath(r.part.id))}>
          <td className="store-part"><RowLink to={partPath(r.part.id)}>{partTitle(r.part)}</RowLink>
            {elsewhereText(r) && <div className="text-muted sm">{elsewhereText(r)}</div>}</td>
          {!noStore && <td className="store-name">{r.location.name}</td>}
          <td className="maint-nowrap">{fmtDate(r.first)}</td>
          <td className={noStore ? "num" : "num maint-overdue"} data-label={noStore ? "Needed" : "Short by"}>{amount(noStore ? r.needed : r.short, r.part)}</td>
          {!noStore && <><td className="num" data-label="On hand">{amount(r.on_hand, r.part)}</td>
            <td className={r.on_order ? "num" : "num store-zero"} data-label="On order">{amount(r.on_order, r.part)}{r.late > 0 && <span className="cell-range maint-overdue sm">{amount(r.late, r.part)} late</span>}</td>
            <td className="num" data-label="Needed">{amount(r.needed, r.part)}</td></>}
          <td className="store-works" onClick={(e) => e.stopPropagation()}><Works row={r} /></td>
          <RowActions name={partTitle(r.part)} to={partPath(r.part.id)} actions={actions(r)} />
        </tr>
      ))}</tbody>
    </table></div>
  );
}

// The jobs and visits a part is for, by date. Past the first few they go under a fold, those that go short last.
function Works({ row }) {
  const workOrders = useWorkManagementOn();
  const all = row.works.map((w) => workLine(w, row.part));
  const first = new Set([...all].sort((a, b) => !!b.short - !!a.short).slice(0, WORKS));
  const shown = all.filter((w) => first.has(w)), rest = all.filter((w) => !first.has(w)); // each by date
  const line = (w) => (
    <li key={w.key}>
      {w.job && workOrders ? <Link className="link quiet" to={workOrderPath(w.job)}>{w.text}</Link> : w.text}
      <span className="text-muted sm"> {w.where && `on ${w.where} · `}<span className="maint-nowrap">{w.on}</span>{[` · needs ${w.needs}`, w.short, w.note].filter(Boolean).join(" · ")}</span>
    </li>
  );
  return (
    <>
      <ul className="store-work-list">{shown.map(line)}</ul>
      {rest.length > 0 && <Fold title={`${rest.length} more`} label={`The rest of the work ${row.part.part_number} is for`}><ul className="store-work-list">{rest.map(line)}</ul></Fold>}
    </>
  );
}

function OrdersTab({ version, viewOnly, open }) {
  const [data, setData] = useState(null);
  const [error, setError] = useState(null);
  const [query, setQuery] = useState("");
  const [show, setShow] = useState("open");
  const load = useCallback(() => { setError(null); listPartOrders().then(setData).catch((e) => setError(e.message)); }, []);
  useEffect(() => { load(); }, [load, version]);
  if (error) return <LoadFailed what="Couldn't load the orders." error={error} onRetry={load} />;
  if (!data) return <Loading card />;
  if (!data.orders.length) {
    return <EmptyState title="Nothing on order yet" level={2} guide={HELP.guide}
                       body="Order parts… keeps a note of what's coming: how many, for which store, when and from whom. Receive it here when it arrives and it goes into stock." />;
  }
  const rows = shownOrders(data.orders, show, query);
  return (
    <>
      <p className="maint-answer">{ordersSentence(data.orders)}</p>
      <SectionToolbar className="maint-filters" count={countText(rows.length, data.orders.length, ["order", "orders"])}
                      search={{ value: query, onChange: setQuery, placeholder: "Search orders…" }}>
        <ListFilter label="Status" value={show} onChange={setShow} options={ORDER_SHOWS} />
      </SectionToolbar>
      {rows.length === 0 ? <EmptyState inline>No order matches.</EmptyState> : (
        <div className="lib list-rows maint-scroll store-list"><table className="table">
          <thead><tr><th>Part</th><th>Status</th><th>Expected</th><th className="num">To come</th><th>For</th><th>Supplier</th><th className="num lib-opt">Price each</th>
            <th><span className="sr-only">Actions</span></th></tr></thead>
          <tbody>{rows.map((o) => {
            const status = orderStatus(o, data.today);
            const details = () => open({ is: "details", order: o });
            return (
              <tr key={o.id} className="is-clickable" onClick={details}>
                <td className="store-part"><button type="button" className="link quiet lib-name" onClick={(e) => { e.stopPropagation(); details(); }}>{partTitle(o.part)}</button></td>
                <td><Chip tone={status.tone}>{status.text}</Chip></td>
                <td className="maint-nowrap" data-label="Expected">{o.expected ? fmtDate(o.expected) : <span className="text-muted">No date</span>}</td>
                <td className="num" data-label="To come">{amount(o.to_come, o.part)}</td>
                <td>{o.location.name}</td>
                <td>{[o.supplier, o.reference].filter(Boolean).join(" · ") || <span className="text-muted">None given</span>}</td>
                <td className="num lib-opt">{exactCost(o.unit_cost)}</td>
                <RowActions name={`the order for ${o.part.part_number}`} onOpen={details} actions={viewOnly ? [] : orderActions(o, open)} {...(viewOnly ? {} : cancelOrder(o, open))} />
              </tr>
            );
          })}</tbody>
        </table></div>
      )}
    </>
  );
}

function BuyTab({ days, horizon, version, viewOnly, open }) {
  const navigate = useNavigate();
  const { data, error, retry } = useAhead(getToBuy, days, version);
  const [failed, setFailed] = useState(null);
  if (error) return <LoadFailed what="Couldn't work out what to buy." error={error} onRetry={retry} />;
  if (!data) return <Loading card label="Checking the work coming against the stores…" />;
  const save = () => { setFailed(null); downloadToBuy(days).catch((e) => setFailed(e.message)); };
  const order = (r) => open({ is: "order", part: r.part, store: r.location?.id, quantity: r.buy, supplier: r.supplier });
  return (
    <>
      <p className="maint-answer">{buySentence(data)}</p>
      <SectionToolbar className="maint-filters" count={data.rows.length ? countText(data.rows.length, data.rows.length, ["part", "parts"]) : ""}>
        {horizon}
        {data.rows.length > 0 && <button type="button" className="secondary sm" onClick={save}>Export</button>}
      </SectionToolbar>
      {failed && <Callout tone="danger">{failed}</Callout>}
      {data.rows.length > 0 && (
        <div className="lib list-rows maint-scroll store-list"><table className="table">
          <thead><tr><th>Part</th><th>Store</th><th className="num">Buy</th><th className="num">On hand</th><th className="num">On order</th>
            <th className="num">Needed<span className="th-unit">by {fmtDate(data.to)}</span></th><th className="num lib-opt">Reorder at</th><th className="num lib-opt">Keep up to</th><th>First short</th><th className="num">Cost</th>
            <th><span className="sr-only">Actions</span></th></tr></thead>
          <tbody>{data.rows.map((r) => (
            <tr key={`${r.part.id}:${r.location?.id || ""}`} className="is-clickable" onClick={rowOpen(navigate, partPath(r.part.id))}>
              <td className="store-part"><RowLink to={partPath(r.part.id)}>{partTitle(r.part)}</RowLink>
                {buyNote(r) && <div className="text-muted sm">{buyNote(r)}</div>}</td>
              <td className="store-name">{r.location ? r.location.name : <NoStore needed={r.needed} />}</td>
              <td className="num" data-label="Buy"><strong>{amount(r.buy, r.part)}</strong></td>
              <td className="num" data-label="On hand">{amount(r.on_hand, r.part)}</td>
              <td className={r.on_order ? "num" : "num store-zero"} data-label="On order">{amount(r.on_order, r.part)}</td>
              <td className={r.needed ? "num" : "num store-zero"} data-label="Needed">{amount(r.needed, r.part)}</td>
              <td className="num lib-opt">{amount(r.reorder_point, r.part)}</td><td className="num lib-opt">{amount(r.keep_up_to, r.part)}</td>
              <td className={r.first ? "maint-nowrap" : "maint-nowrap store-zero"} data-label="First short">{r.first ? fmtDate(r.first) : <span className="text-muted">Not short</span>}</td>
              <td className="num" data-label="Cost">{stockMoney(r.cost)}</td>
              <RowActions name={partTitle(r.part)} to={partPath(r.part.id)} actions={viewOnly ? [] : [{ id: "order", label: "Order…", onSelect: () => order(r) }]} />
            </tr>
          ))}</tbody>
        </table></div>
      )}
      <p className="text-muted">Counts everything on order, late or not, and the parts the work needs {data.days === 1 ? "in the next day" : `in the next ${data.days} days`}.
        Buys back up to the level a part is kept at, or to its reorder point.</p>
    </>
  );
}
