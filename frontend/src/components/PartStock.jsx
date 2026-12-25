import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { getStores, listPartOrders } from "../api.js";
import { amount, freeText, isShort, orderStatus, stockChips, storesPath } from "../stores.js";
import { workspaceToday } from "../workspaceDate.js";
import { useWorkManagementOn } from "../ConfigProvider.jsx";
import { RowActions } from "./LibRows.jsx";
import { fmtDate } from "./MaintenanceParts.jsx";
import Panel from "./Panel.jsx";
import StoreDialogs, { cancelOrder, orderActions, stockActions } from "./StoreDialogs.jsx";
import Callout from "./ui/Callout.jsx";
import Chip from "./ui/Chip.jsx";
import EmptyState from "./ui/EmptyState.jsx";
import Section from "./ui/Section.jsx";

// What's free in a store, the jobs' share taken off; what they need beyond the shelf is said under it.
export function Free({ r, part = r.part }) {
  const { free, more } = freeText(r, part);
  return <>{free}{more && <span className="cell-range text-muted sm">{more}</span>}</>;
}

// A part's page: where it's kept, what's needed and free there, and what's on order. `stamp`: changes when the
// page reads the part again; `onChanged`: something here changed, so it should.
export default function PartStock({ part, viewOnly, onChanged }) {
  const workOrders = useWorkManagementOn();
  const [data, setData] = useState(null);
  const [error, setError] = useState(null);
  const [modal, setModal] = useState(null);
  useEffect(() => {
    let live = true;
    Promise.all([getStores({ partId: part.id }), listPartOrders({ status: "open", partId: part.id })])
      .then(([s, o]) => live && setData({ ...s, orders: o.orders })).catch((e) => live && setError(e.message));
    return () => { live = false; };
  }, [part]);
  if (error) return <Callout tone="danger">Couldn&apos;t load its stock: {error}</Callout>;
  if (!data) return null;
  const rows = data.rows.filter((r) => r.location || r.needed || r.on_order);
  const done = () => { setModal(null); onChanged(); };
  return (
    <Panel.Section title="Stock" headingLevel={2} page aside={<div className="maint-row mt-0">
      <Link className="link quiet sm" to={storesPath()}>All stores</Link>
      <button disabled={!!viewOnly} className="secondary" onClick={() => setModal({ is: "order", part })}>Order…</button></div>}>
      {rows.length === 0 ? <EmptyState inline>Not kept in a store yet. Use Stock… above to say how many are on the shelf, and where.</EmptyState> : (
        <div className="lib list-rows maint-scroll"><table className="table">
          <thead><tr><th>Store</th><th className="num">On hand</th>{workOrders && <><th className="num">Needed</th><th className="num">Free</th></>}
            <th className="num">On order</th><th>Shelf</th><th className="num">Reorder at</th><th className="num">Keep up to</th>
            <th><span className="sr-only">Actions</span></th></tr></thead>
          <tbody>{rows.map((r) => (
            <tr key={r.location?.id || "none"}>
              <td><span className="lib-name">{r.location ? r.location.name : "No store chosen"} {stockChips(r).map((c) => <Chip key={c.text} tone={c.tone}>{c.text}</Chip>)}</span></td>
              <td className="num" data-label="On hand">{r.location ? amount(r.on_hand, part) : "—"}</td>
              {workOrders && <><td className="num" data-label="Needed">{amount(r.needed, part)}</td>
                <td className={isShort(r) ? "num maint-overdue" : "num"} data-label="Free"><Free r={r} part={part} /></td></>}
              <td className="num" data-label="On order">{amount(r.on_order, part)}</td>
              <td data-label="Shelf">{r.shelf || "—"}</td>
              <td className="num lib-opt">{amount(r.reorder_point, part)}</td>
              <td className="num lib-opt">{amount(r.keep_up_to, part)}</td>
              <RowActions name={r.location?.name || "no store"} actions={viewOnly ? [] : stockActions(r, setModal).slice(1)} />
            </tr>
          ))}</tbody>
        </table></div>
      )}
      {data.orders.length > 0 && <PartOnOrder orders={data.orders} viewOnly={viewOnly} open={setModal} />}
      <StoreDialogs modal={modal} rows={data.rows} stores={data.stores} viewOnly={viewOnly} open={setModal} onClose={() => setModal(null)} onDone={done} />
    </Panel.Section>
  );
}

function PartOnOrder({ orders, viewOnly, open }) {
  const today = workspaceToday();
  return (
    <Section title="On order">
      <div className="lib list-rows maint-scroll"><table className="table">
        <thead><tr><th>Order</th><th className="num">To come</th><th>For</th><th>Expected</th><th>Status</th><th><span className="sr-only">Actions</span></th></tr></thead>
        <tbody>{orders.map((o) => {
          const status = orderStatus(o, today);
          return (
            <tr key={o.id}>
              <td><button type="button" className="link quiet lib-name" onClick={() => open({ is: "details", order: o })}>{orderName(o)}</button></td>
              <td className="num" data-label="To come">{amount(o.to_come, o.part)}</td>
              <td>{o.location.name}</td>
              <td className="maint-nowrap" data-label="Expected">{o.expected ? fmtDate(o.expected) : <span className="text-muted">No date</span>}</td>
              <td><Chip tone={status.tone}>{status.text}</Chip></td>
              <RowActions name={orderName(o)} onOpen={() => open({ is: "details", order: o })} actions={viewOnly ? [] : orderActions(o, open)} {...(viewOnly ? {} : cancelOrder(o, open))} />
            </tr>
          );
        })}</tbody>
      </table></div>
    </Section>
  );
}
const orderName = (o) => [o.supplier, o.reference].filter(Boolean).join(", ") || `Ordered ${fmtDate(o.placed)}`;
