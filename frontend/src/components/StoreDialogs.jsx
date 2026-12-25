import { useEffect, useState } from "react";
import { getMaintenancePart, listMaintenanceLocations, undoPartReceipt } from "../api.js";
import { amount, isOpenPartOrder, orderStatus, partTitle } from "../stores.js";
import { exactCost } from "../money.js";
import { workspaceToday } from "../workspaceDate.js";
import { StockModal } from "../views/MaintenanceLists.jsx";
import { useConfirm } from "./ConfirmProvider.jsx";
import { fmtDate } from "./MaintenanceParts.jsx";
import Modal from "./Modal.jsx";
import { CancelOrderModal, LevelsModal, MoveStockModal, PartOrderModal, ReceiveModal } from "./StoreForms.jsx";
import Chip from "./ui/Chip.jsx";
import Section from "./ui/Section.jsx";

// What a row of stock and an order for parts can have done to them, and the dialogs those open: the same on
// Maintenance › Stores and on a part's page. `open({is, …})` opens one; StoreDialogs draws it.

export const stockActions = (r, open) => [
  { id: "stock", label: "Received, issued or counted…", onSelect: () => open({ is: "stock", row: r }) },
  { id: "move", label: "Move to another store…", onSelect: () => open({ is: "move", row: r }),
    disabled: !(r.location && r.on_hand > 0), reason: "None of it is on hand here." },
  { id: "levels", label: "Shelf and levels…", onSelect: () => open({ is: "levels", row: r }),
    disabled: !r.location, reason: "It isn't kept in a store yet." },
  { id: "order", label: "Order more…", onSelect: () => open({ is: "order", part: r.part, store: r.location?.id }) },
];

export const orderActions = (o, open) => {
  const done = isOpenPartOrder(o) ? {} : { disabled: true, reason: "Nothing on it is still to come." };
  return [
    { id: "receive", label: "Receive…", onSelect: () => open({ is: "receive", order: o }), ...done },
    { id: "change", label: "Change it…", onSelect: () => open({ is: "change", order: o }), ...done },
  ];
};
export const cancelOrder = (o, open) => ({
  onDelete: () => open({ is: "cancel", order: o }), deleteLabel: o.received ? "Cancel the rest…" : "Cancel the order…",
  deleteReason: isOpenPartOrder(o) ? null : "Nothing on it is still to come.",
});

// `modal`: what `open` was given. `rows`: the stores' rows, for where a part is held. `onDone(words)`: something
// changed, and the words for it.
export default function StoreDialogs({ modal, rows, stores, parts = [], viewOnly = false, open, onClose, onDone }) {
  if (!modal) return null;
  const of = (id) => rows.filter((r) => r.part.id === id);
  const { row, order } = modal;
  switch (modal.is) {
    case "stock":
      return <StockOf part={row.part} at={row.location?.id} onClose={onClose} onDone={() => onDone(`Saved the stock of ${row.part.part_number}.`)} />;
    case "move": {
      const part = row?.part || modal.part;
      return <MoveStockModal part={part} rows={of(part.id)} stores={stores} from={modal.from || row?.location?.id} to={modal.to} quantity={modal.quantity}
                             onClose={onClose} onDone={(_, f) => onDone(`Moved ${amount(Number(f.quantity), part)} of ${part.part_number}.`)} />;
    }
    case "levels":
      return <LevelsModal part={row.part} location={row.location} row={row} onClose={onClose} onDone={() => onDone("Saved.")} />;
    case "order":
      return <PartOrderModal part={modal.part} parts={parts} stores={stores} store={modal.store} quantity={modal.quantity} supplier={modal.supplier}
                             onClose={onClose} onDone={(o) => onDone(`${amount(o.quantity, o.part)} of ${o.part.part_number} on order.`)} />;
    case "change":
      return <PartOrderModal order={order} stores={stores} onClose={onClose} onDone={() => onDone("Saved.")} />;
    case "receive":
      return <ReceiveModal order={order} onClose={onClose}
                           onDone={(_, f) => onDone(`${amount(Number(f.quantity), order.part)} of ${order.part.part_number} put into ${order.location.name}.`)} />;
    case "cancel":
      return <CancelOrderModal order={order} onClose={onClose} onDone={() => onDone("Cancelled what was still to come.")} />;
    default:
      return <OrderDetails order={order} viewOnly={viewOnly} open={open} onClose={onClose} onDone={onDone} />;
  }
}

// The stock form the parts lists use, on one part, read as it's opened.
function StockOf({ part, at, onClose, onDone }) {
  const [read, setRead] = useState(null);
  useEffect(() => {
    let live = true;
    Promise.all([getMaintenancePart(part.id), listMaintenanceLocations()])
      .then(([p, l]) => live && setRead({ part: p, locations: l.locations.filter((x) => !x.retired) })).catch(() => live && onClose());
    return () => { live = false; };
  }, [part.id]); // eslint-disable-line react-hooks/exhaustive-deps
  return read && <StockModal part={read.part} locations={read.locations} at={at} onClose={onClose} onDone={onDone} />;
}

function OrderDetails({ order: o, viewOnly, open, onClose, onDone }) {
  const confirm = useConfirm();
  const status = orderStatus(o, workspaceToday());
  const takeBack = async (r) => {
    const done = await confirm({
      title: "Take this receipt back?", confirmLabel: "Take it back", pendingLabel: "Taking it back…",
      body: `${amount(r.quantity, o.part)} of ${o.part.part_number} come out of stock again, and are still to come on the order.`,
      run: () => undoPartReceipt(o.id, r.receipt_id).then(() => true),
    });
    if (done) onDone("Took the receipt back.");
  };
  const row = (label, value) => (value ? <><dt>{label}</dt><dd>{value}</dd></> : null);
  return (
    <Modal title={`Order for ${o.part.part_number}`} onClose={onClose} footer={
      <>
        <button className="secondary" onClick={onClose}>Close</button>
        {isOpenPartOrder(o) && !viewOnly && <button onClick={() => open({ is: "receive", order: o })}>Receive…</button>}
      </>
    }>
      <dl className="maint-dl">
        {row("Part", partTitle(o.part))}
        {row("For", o.location.name)}
        {row("Status", <Chip tone={status.tone}>{status.text}</Chip>)}
        {row("How many", amount(o.quantity, o.part))}
        {row("Expected", fmtDate(o.expected))}
        {row("Supplier", o.supplier)}
        {row("Reference", o.reference)}
        {row("Price each", o.unit_cost == null ? "" : exactCost(o.unit_cost))}
        {row("Ordered", [fmtDate(o.placed), o.by_name].filter(Boolean).join(", "))}
        {row("Note", o.note)}
        {o.cancelled && row("Cancelled", [fmtDate(o.cancelled.on), o.cancelled.reason].filter(Boolean).join(": "))}
      </dl>
      {o.receipts.length > 0 && (
        <div className="mt-4"><Section title="What has arrived">
          <ul className="maint-list">
            {o.receipts.map((r) => (
              <li key={r.receipt_id} className="cluster justify-between">
                <span className={r.undone ? "text-muted" : undefined}>
                  {amount(r.quantity, o.part)} on {fmtDate(r.on)}{r.unit_cost != null && ` at ${exactCost(r.unit_cost)} each`}{r.by_name && `, by ${r.by_name}`}
                  {r.note && <span className="text-muted sm"> · {r.note}</span>}{r.undone && ` · taken back ${fmtDate(r.undone)}`}
                </span>
                {!r.undone && !viewOnly && <button type="button" className="secondary sm" onClick={() => takeBack(r)}>Take back…</button>}
              </li>
            ))}
          </ul>
        </Section></div>
      )}
    </Modal>
  );
}
