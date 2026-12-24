import { useEffect, useMemo, useState } from "react";
import {
  cancelPartOrder, listMaintenanceLocations, moveStock, placePartOrder, planJobPart, receivePartOrder,
  setJobStore, setPlaceStore, setStockLevels, updatePartOrder,
} from "../api.js";
import { workspaceCurrency } from "../money.js";
import {
  amount, costOffer, levelsBody, levelsMissing, moveMissing, numberOf, orderBody, orderMissing, partTitle, receiveBody, receiveMissing,
} from "../stores.js";
import { workspaceToday } from "../workspaceDate.js";
import { Field } from "./MaintenanceParts.jsx";
import { Checkbox, Select, TextArea, TextInput } from "./ui/Controls.jsx";
import { DateInput } from "./ui/DateTimeInput.jsx";
import FormModal from "./ui/FormModal.jsx";
import QuantityInput from "./ui/QuantityInput.jsx";

// The stores' forms, one copy each wherever they're used (Maintenance › Stores, a part's page, a job's
// parts, a place): move stock, a shelf and levels, an order for parts and its arrival, a job's parts and
// store, the store a place draws on. What each checks and sends is in stores.js.

const TEXT = 120;
const unitOf = (part) => part?.unit || "each";

// Every place parts can be kept, the stores first. {stores, others}, or null while it's read.
function usePlaces(stores) {
  const [all, setAll] = useState(null);
  useEffect(() => {
    let live = true;
    listMaintenanceLocations().then((d) => live && setAll(d.locations.filter((l) => !l.retired))).catch(() => live && setAll([]));
    return () => { live = false; };
  }, []);
  return useMemo(() => {
    const ids = new Set(stores.map((s) => s.id));
    return { stores, others: (all || []).filter((l) => !ids.has(l.id)) };
  }, [stores, all]);
}

// The options themselves, not a component: Select reads the <option>s it's given.
function placeOptions(places, without = null) {
  const stores = places.stores.filter((s) => s.id !== without);
  const others = places.others.filter((l) => l.id !== without);
  const option = (l) => <option key={l.id} value={l.id}>{l.parent ? `${l.parent.name} › ` : ""}{l.name}</option>;
  if (!stores.length) return others.map(option);
  return (
    <>
      <optgroup label="Stores">{stores.map(option)}</optgroup>
      {others.length > 0 && <optgroup label="Other places">{others.map(option)}</optgroup>}
    </>
  );
}

const useForm = (start) => {
  const [f, setF] = useState(start);
  return [f, (key) => (e) => setF((cur) => ({ ...cur, [key]: e?.target ? e.target.value : e })), setF];
};

// Stock of `part` from one store to another. `rows`: where it's held (the stores' rows for it).
export function MoveStockModal({ part, rows, stores, from = "", to = "", quantity = "", onClose, onDone }) {
  const held = rows.filter((r) => r.location && r.on_hand > 0);
  const places = usePlaces(stores);
  const [f, set] = useForm({ from: from || held[0]?.location.id || "", to, quantity: String(quantity || ""), on: "", reason: "" });
  const missing = held.length ? moveMissing(f, held) : "None of it is on hand in a store.";
  return (
    <FormModal title={`Move ${part.part_number}`} submitLabel="Move" pendingLabel="Moving…" canSubmit={!missing} missing={missing} onClose={onClose}
               onSubmit={async () => onDone(await moveStock(part.id, {
                 from_id: f.from, to_id: f.to, quantity: numberOf(f.quantity), on: f.on || null, reason: f.reason.trim(),
               }), f)}>
      <Field label="From">
        <Select value={f.from} onChange={set("from")}>
          <option value="">Choose…</option>
          {held.map((r) => <option key={r.location.id} value={r.location.id}>{r.location.name} ({amount(r.on_hand, part)} there)</option>)}
        </Select>
      </Field>
      <Field label="To">
        <Select value={f.to} onChange={set("to")}>
          <option value="">Choose…</option>
          {placeOptions(places, f.from)}
        </Select>
      </Field>
      <Field label="How many"><QuantityInput label="How many" min="0" value={f.quantity} suffix={unitOf(part)} onChange={set("quantity")} /></Field>
      <Field label="On" help="Today when it's left empty."><DateInput value={f.on} max={workspaceToday()} onChange={set("on")} /></Field>
      <Field label="Why" optional><TextInput value={f.reason} maxLength={TEXT} onChange={set("reason")} /></Field>
    </FormModal>
  );
}

// How a part is kept at one store: its shelf, and the levels it's bought at.
export function LevelsModal({ part, location, row, onClose, onDone }) {
  const text = (v) => (v == null ? "" : String(v));
  const [f, set] = useForm({ shelf: row?.shelf || "", reorder: text(row?.reorder_point), keep: text(row?.keep_up_to) });
  const missing = levelsMissing(f);
  return (
    <FormModal title={`${part.part_number} in ${location.name}`} submitLabel="Save" canSubmit={!missing} missing={missing} onClose={onClose}
               onSubmit={async () => onDone(await setStockLevels(part.id, levelsBody(f, location.id)))}>
      <Field label="Shelf" optional help="Where to find it, such as Rack 4, bin 12.">
        <TextInput autoFocus value={f.shelf} maxLength={60} onChange={set("shelf")} />
      </Field>
      <Field label="Reorder at" optional help="When this many are left, it's time to buy more.">
        <QuantityInput label="Reorder at" min="0" value={f.reorder} suffix={unitOf(part)} onChange={set("reorder")} />
      </Field>
      <Field label="Keep up to" optional help="How many to buy back up to. Without it, enough to get back to the reorder point.">
        <QuantityInput label="Keep up to" min="0" value={f.keep} suffix={unitOf(part)} onChange={set("keep")} />
      </Field>
    </FormModal>
  );
}

// Note parts on order, or change an order (`order`). `parts`: the catalogue to choose from, where `part`
// isn't given.
export function PartOrderModal({ part = null, parts = [], stores, order = null, store = "", quantity = "", supplier = "", onClose, onDone }) {
  const text = (v) => (v == null ? "" : String(v));
  const places = usePlaces(stores);
  const [f, set] = useForm(order ? {
    part: order.part.id, store: order.location.retired ? "" : order.location.id, quantity: text(order.quantity), supplier: order.supplier, reference: order.reference,
    expected: order.expected || "", price: text(order.unit_cost), note: order.note,
  } : { part: part?.id || "", store: store || (stores.length === 1 ? stores[0].id : ""), quantity: text(quantity), supplier, reference: "",
    expected: "", price: text(part?.unit_cost), note: "" });
  const chosen = order?.part || part || parts.find((p) => p.id === f.part) || null;
  const missing = orderMissing(f, order);
  return (
    <FormModal title={order ? `Change the order for ${order.part.part_number}` : part ? `Order ${part.part_number}` : "Order parts"}
               submitLabel={order ? "Save" : "Put on order"} canSubmit={!missing} missing={missing} onClose={onClose}
               note={order ? null : "This keeps a note of the order. It isn't sent to anyone."}
               onSubmit={async () => onDone(order ? await updatePartOrder(order.id, orderBody(f)) : await placePartOrder({ part_id: f.part, ...orderBody(f) }))}>
      {chosen && (part || order) ? <p className="m-0">{partTitle(chosen)}</p> : (
        <Field label="Part">
          <Select value={f.part} searchable onChange={set("part")}>
            <option value="">Choose…</option>
            {parts.map((p) => <option key={p.id} value={p.id}>{partTitle(p)}</option>)}
          </Select>
        </Field>
      )}
      <Field label="How many"><QuantityInput label="How many" min="0" autoFocus={!!chosen} value={f.quantity} suffix={unitOf(chosen)} onChange={set("quantity")} /></Field>
      <Field label="For the store">
        <Select value={f.store} onChange={set("store")}>
          <option value="">Choose…</option>
          {placeOptions(places)}
        </Select>
      </Field>
      <Field label="Expected" optional help="Work due from this date can count on it.">
        <DateInput value={f.expected} onChange={set("expected")} />
      </Field>
      <Field label="Supplier" optional><TextInput value={f.supplier} maxLength={TEXT} onChange={set("supplier")} /></Field>
      <Field label="Reference" optional help="Their order number, or yours."><TextInput value={f.reference} maxLength={TEXT} onChange={set("reference")} /></Field>
      <Field label="Price each" optional>
        <QuantityInput label="Price each" min="0" value={f.price} suffix={workspaceCurrency()} chars={8} onChange={set("price")} />
      </Field>
      <Field label="Note" optional><TextArea value={f.note} onChange={set("note")} /></Field>
    </FormModal>
  );
}

// Parts that have arrived: into the order's store. All that's to come, or some of it.
export function ReceiveModal({ order, onClose, onDone }) {
  const price = order.unit_cost ?? order.part.unit_cost;
  const [f, set, setF] = useForm({ quantity: String(order.to_come), on: "", price: price == null ? "" : String(price), note: "", setCost: false });
  const missing = order.location.retired ? `${order.location.name} has been removed: change the order to another store first.` : receiveMissing(f, order);
  const offer = costOffer(f.price, order.part);
  return (
    <FormModal title={`Receive ${order.part.part_number}`} submitLabel="Put into stock" canSubmit={!missing} missing={missing} onClose={onClose}
               onSubmit={async () => onDone(await receivePartOrder(order.id, receiveBody(f, order)), f)}>
      <p className="m-0">{partTitle(order.part)}, for {order.location.name}:
        {" "}{amount(order.to_come, order.part)} of {amount(order.quantity, order.part)} still to come.</p>
      <Field label="How many arrived" help={numberOf(f.quantity) < order.to_come ? "The rest stays on order." : null}>
        <QuantityInput label="How many arrived" min="0" autoFocus value={f.quantity} suffix={unitOf(order.part)} onChange={set("quantity")} />
      </Field>
      <Field label="On" help="Today when it's left empty."><DateInput value={f.on} max={workspaceToday()} onChange={set("on")} /></Field>
      <Field label="Price each" optional>
        <QuantityInput label="Price each" min="0" value={f.price} suffix={workspaceCurrency()} chars={8} onChange={set("price")} />
      </Field>
      {offer && <Checkbox checked={f.setCost} label={offer} onChange={(e) => setF((cur) => ({ ...cur, setCost: e.target.checked }))} />}
      <Field label="Note" optional><TextInput value={f.note} maxLength={TEXT} onChange={set("note")} /></Field>
    </FormModal>
  );
}

// What hasn't arrived isn't coming.
export function CancelOrderModal({ order, onClose, onDone }) {
  const [reason, setReason] = useState("");
  return (
    <FormModal title={`Cancel the order for ${order.part.part_number}?`} submitLabel="Cancel the order" pendingLabel="Cancelling…" cancelLabel="Keep it"
               danger onClose={onClose} onSubmit={async () => onDone(await cancelPartOrder(order.id, reason.trim()))}>
      <p className="m-0">{amount(order.to_come, order.part)} won't be coming{order.received ? `. The ${amount(order.received, order.part)} that arrived stay in stock` : ""}.
        {" "}Tell the supplier yourself: nothing is sent.</p>
      <Field label="Why" optional><TextInput autoFocus value={reason} maxLength={TEXT} onChange={(e) => setReason(e.target.value)} /></Field>
    </FormModal>
  );
}

// ---- a job's parts --------------------------------------------------------------------------------------

const HOW_MANY_HELP = "For this job only. Its task stays as it is.";

// How many of a part a job is planned to use: `row` (one it has), or a part chosen from the catalogue.
export function PlanPartModal({ jobId, row = null, parts = [], onClose, onDone }) {
  const [f, set] = useForm({ part: row?.part.id || "", quantity: row ? String(row.planned) : "1" });
  const chosen = row?.part || parts.find((p) => p.id === f.part);
  const n = numberOf(f.quantity);
  const missing = !f.part ? "Choose the part." : n == null || !(n >= 0) ? "Give how many the job needs." : !row && !n ? "Give how many the job needs." : null;
  return (
    <FormModal title={row ? `${row.part.part_number} on this job` : "Plan a part"} submitLabel="Save" canSubmit={!missing} missing={missing} onClose={onClose}
               onSubmit={async () => onDone(await planJobPart(jobId, f.part, n))}>
      {row ? <p className="m-0">{partTitle(row.part)}</p> : (
        <Field label="Part">
          <Select value={f.part} searchable onChange={set("part")}>
            <option value="">Choose…</option>
            {parts.map((p) => <option key={p.id} value={p.id}>{partTitle(p)}</option>)}
          </Select>
        </Field>
      )}
      <Field label="How many the job needs" help={row ? HOW_MANY_HELP : null}>
        <QuantityInput label="How many the job needs" min="0" autoFocus={!!row} value={f.quantity} suffix={unitOf(chosen)} onChange={set("quantity")} />
      </Field>
    </FormModal>
  );
}

// Which store: a job's (`jobId`) or a place's (`locationId`). `usual`: what choosing none means.
export function StoreChoiceModal({ title, help, usual, value, stores, jobId = null, locationId = null, onClose, onDone }) {
  const places = usePlaces(stores);
  const [id, setId] = useState(value || "");
  return (
    <FormModal title={title} submitLabel="Save" onClose={onClose}
               onSubmit={async () => onDone(jobId ? await setJobStore(jobId, id) : await setPlaceStore(locationId, id))}>
      <Field label="Store" help={help}>
        <Select value={id} onChange={(e) => setId(e.target.value)}>
          <option value="">{usual}</option>
          {placeOptions(places)}
        </Select>
      </Field>
    </FormModal>
  );
}
