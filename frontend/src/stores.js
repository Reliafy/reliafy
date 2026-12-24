// Maintenance › Stores (views/MaintenanceStores.jsx), a part's stock on its page (components/PartStock.jsx)
// and a job's parts (components/JobParts.jsx): the words and figures. Pure: no React, so the tests can
// hold it. What's needed, free, short and to buy is worked out by the server (maintenance/part_needs.py).
import { partUnit } from "./partUnits.js";
import { formatDate } from "./dates.js";
import { formatCount, formatDecimals } from "./format.js";
import { STORES_PATH, daysBetween } from "./maintenanceOrders.js";
import { exactCost } from "./money.js";
import { validHorizon } from "./horizon.js";

export { STORES_PATH };

export const STORE_TABS = [
  { id: "stock", label: "Stock" },
  { id: "short", label: "Running out" },
  { id: "orders", label: "On order" },
  { id: "buy", label: "To buy" },
];
export const storeTab = (raw) => (STORE_TABS.some((t) => t.id === raw) ? raw : "stock");
export function storesPath(tab = "stock", params = {}) {
  const q = new URLSearchParams();
  if (tab !== "stock") q.set("tab", tab);
  for (const [k, v] of Object.entries(params)) if (v) q.set(k, String(v));
  const s = q.toString();
  return s ? `${STORES_PATH}?${s}` : STORES_PATH;
}
export const partPath = (id) => `/asset-register/parts/${encodeURIComponent(id)}`;

// ---- how far ahead Running out and To buy look ------------------------------------------------------

export const AHEAD_PRESETS = [{ value: 30, unit: "days" }, { value: 90, unit: "days" }, { value: 365, unit: "days" }];
export const AHEAD_UNITS = ["days", "weeks"];
export const AHEAD_MAX = { value: 365, unit: "days" };
export const AHEAD_MAX_WHY = "as far as a plan's year goes";
export const AHEAD_KEY = "reliafy.storesAhead";
const AHEAD_CHECK = { units: AHEAD_UNITS, whole: true, max: AHEAD_MAX };
export const aheadOf = (h) => validHorizon(h, { ...AHEAD_CHECK, fallback: AHEAD_PRESETS[0] });
// From the address (?days=90 or ?weeks=6), else this viewer's last choice, else 30 days.
export function aheadFrom(params, remembered = null) {
  const unit = AHEAD_UNITS.find((u) => params?.get?.(u));
  return aheadOf(unit ? { value: Number(params.get(unit)), unit } : remembered);
}
export const aheadParams = (h) => Object.fromEntries(AHEAD_UNITS.map((u) => [u, u === h.unit ? String(h.value) : ""]));

// ---- figures ----------------------------------------------------------------------------------------

export const plural = (n, one, many = `${one}s`) => `${formatCount(n)} ${n === 1 ? one : many}`;
const EACH = ["", "each", "ea", "pcs", "pc", "off"];
// "4", or "2.5 L", "24 bottles" for a part that isn't counted one by one.
export function amount(v, part = null) {
  if (v == null) return "—";
  const unit = String(part?.unit || "").trim();
  const n = formatDecimals(v, { max: 3 });
  return EACH.includes(unit.toLowerCase()) ? n : `${n} ${partUnit(v, unit)}`;
}
// What's free of a row, in words: never fewer than none ("-1 free"), with what the jobs need beyond it said beside it.
export const freeText = (r, part = r.part) => ({
  free: amount(r.free == null ? null : Math.max(0, r.free), part), more: r.free < 0 ? `${amount(-r.free, part)} more needed` : "" });
// Money that was typed in, added up: whole units past 100, in full.
export const stockMoney = (v) => exactCost(Math.abs(v) >= 100 ? Math.round(v) : v);
export const partTitle = (part) => `${part.part_number} ${part.name}`.trim();
const noCost = (n, end) => (n ? ` ${plural(n, "part")} ${end} ${n === 1 ? "has" : "have"} no cost.` : "");

// ---- the Stock tab ----------------------------------------------------------------------------------

export const NOWHERE = "none"; // the store filter's "In no store"
export const STOCK_SHOWS = [
  { value: "", label: "All parts" },
  { value: "low", label: "Low" },
  { value: "short", label: "Short" },
  { value: "order", label: "On order" },
];
// Short: a job wants more than is there by its date, counting what's on order.
export const isShort = (r) => r.short > 0;

export function stockChips(r) {
  return [
    isShort(r) ? { tone: "danger", text: "Short" } : null,
    r.low ? { tone: "warning", text: "Low" } : null,
  ].filter(Boolean);
}

export function shownStock(rows, { store = "", show = "", query = "" } = {}) {
  const words = query.trim().toLowerCase().split(/\s+/).filter(Boolean);
  return rows.filter((r) => {
    if (store && (r.location?.id || NOWHERE) !== store) return false;
    if (show === "low" && !r.low) return false;
    if (show === "short" && !isShort(r)) return false;
    if (show === "order" && !(r.on_order > 0)) return false;
    const text = `${r.part.part_number} ${r.part.name} ${r.location?.name || ""} ${r.shelf}`.toLowerCase();
    return words.every((w) => text.includes(w));
  });
}

export const storeOptions = (data) => [
  { value: "", label: "All stores" },
  ...data.stores.map((s) => ({ value: s.id, label: s.name })),
  ...(data.rows.some((r) => !r.location) ? [{ value: NOWHERE, label: "In no store" }] : []),
];

// "Stock worth $12,340 in 2 stores. 3 parts on hand have no cost." For one store, that store's.
export function stockSentence(data, storeId = "") {
  const one = data.stores.find((s) => s.id === storeId);
  if (one) return `Stock worth ${stockMoney(one.value)} in ${one.name}.`;
  if (!data.stores.length) return "";
  return `Stock worth ${stockMoney(data.value.total)} in ${plural(data.stores.length, "store")}.${noCost(data.value.no_cost, "on hand")}`;
}

// What's coming, and when: "due 3 Dec 2026", "2 of it late".
export function comingText(r) {
  if (!r.on_order) return "";
  if (r.late) return r.late >= r.on_order ? "late" : `${amount(r.late, r.part)} of it late`;
  return r.expected ? `due ${formatDate(r.expected)}` : "no date given";
}

// ---- Running out ------------------------------------------------------------------------------------

export function runOutSentence(d) {
  const by = `by ${formatDate(d.to)}`;
  if (d.short.length) {
    return `${plural(d.short.length, "part")} ${d.short.length === 1 ? "runs" : "run"} short ${by}. The first is ${partTitle(d.short[0].part)}, on ${formatDate(d.short[0].first)}.`;
  }
  if (d.no_store.length && !d.covered) return `No store is chosen for what's needed ${by}.`;
  if (!d.covered) return `Nothing is needed from the stores ${by}.`;
  return `Nothing runs short ${by}: the stores have ${d.covered === 1 ? "the part" : `all ${formatCount(d.covered)} parts`} the work needs in time.`;
}

// What the answer leaves out, in words; [] when it leaves out nothing.
export function runOutLeavesOut(d) {
  return [
    d.not_on_dates.length ? `${plural(d.not_on_dates.length, "task")} with parts ${d.not_on_dates.length === 1 ? "has" : "have"} no date to go by, so what ${d.not_on_dates.length === 1 ? "it uses" : "they use"} isn't counted.` : null,
    d.unnamed ? `${plural(d.unnamed, "task")} ${d.unnamed === 1 ? "names a part" : "name parts"} in words only, so ${d.unnamed === 1 ? "it isn't" : "they aren't"} counted.` : null,
  ].filter(Boolean);
}

// A job or a visit a part is for: {id, to?, text, on, quantity, short, note}.
export function workLine(w, part) {
  const job = w.kind === "job";
  return {
    key: `${w.id}:${w.due || w.on}`,
    job: job ? w.id : null,
    text: job ? `#${w.number} ${w.title}` : w.title,
    where: w.subject?.name || "",
    on: w.due ? formatDate(w.due) : "no date",
    needs: amount(w.quantity, part),
    short: w.short ? `${amount(w.short, part)} short` : "",
    note: w.short && w.lands ? `made up on ${formatDate(w.lands)} by an order` : "",
  };
}

// Where else there is some: "2 spare in Quarry store. 1 of S-200 could be used."
export function elsewhereText(r) {
  const other = (r.elsewhere || []).map((e) => `${amount(e.free, r.part)} spare in ${e.location.name}`);
  const alike = (r.alike || []).map((a) => `${amount(a.free, r.part)} of ${a.part_number} could be used`);
  return [...other, ...alike].join(", ");
}

// ---- on order ---------------------------------------------------------------------------------------

export const ORDER_SHOWS = [{ value: "open", label: "Still to come" }, { value: "closed", label: "Arrived or cancelled" }, { value: "", label: "All orders" }];
export const isOpenPartOrder = (o) => o.to_come > 0 && o.status !== "cancelled" && o.status !== "received";

// {tone, text}: "On order", "4 days late", "2 of 5 arrived", "Arrived", "Cancelled".
export function orderStatus(o, today) {
  const some = `${amount(o.received, o.part)} of ${amount(o.quantity, o.part)} arrived`;
  if (o.status === "received") return { tone: "success", text: "Arrived" };
  if (o.status === "cancelled") return { tone: "neutral", text: o.received ? `${some}, the rest cancelled` : "Cancelled" };
  if (o.late) return { tone: "danger", text: `${plural(daysBetween(o.expected, today), "day")} late` };
  return o.received ? { tone: "accent", text: some } : { tone: "neutral", text: "On order" };
}

export const shownOrders = (orders, show, query) => {
  const words = query.trim().toLowerCase().split(/\s+/).filter(Boolean);
  return orders.filter((o) => (show === "open" ? isOpenPartOrder(o) : show === "closed" ? !isOpenPartOrder(o) : true)
    && words.every((w) => `${partTitle(o.part)} ${o.location?.name || ""} ${o.supplier} ${o.reference}`.toLowerCase().includes(w)));
};

export function ordersSentence(orders) {
  const open = orders.filter(isOpenPartOrder);
  const late = open.filter((o) => o.late).length;
  if (!open.length) return "Nothing is on order.";
  return `${plural(open.length, "order")} to come${late ? `, ${formatCount(late)} late` : ""}.`;
}

// ---- to buy -----------------------------------------------------------------------------------------

export function buySentence(d) {
  if (!d.rows.length) return `Nothing to buy for the work up to ${formatDate(d.to)}.`;
  const known = d.rows.length - d.cost.no_cost;
  return `${plural(d.rows.length, "part")} to buy${known ? `, about ${stockMoney(d.cost.total)}` : ""}.${noCost(d.cost.no_cost, "here")}`;
}

// Under a part to buy: what other stores have, who it came from last and how long it takes.
export const buyNote = (r) => [elsewhereText(r), r.supplier && `last from ${r.supplier}`,
  r.lead_time_days != null && `takes ${plural(r.lead_time_days, "day")}`].filter(Boolean).join(" · ");

// ---- a form's checks and what it sends --------------------------------------------------------------

export const numberOf = (text) => (String(text ?? "").trim() === "" ? null : Number(text));
const good = (text) => Number.isFinite(numberOf(text)) && numberOf(text) !== null;
const atLeastNothing = (text) => String(text ?? "").trim() === "" || (good(text) && numberOf(text) >= 0);

export function moveMissing(f, held) {
  if (!f.from) return "Choose the store it's in.";
  if (!f.to) return "Choose where it goes.";
  if (!good(f.quantity) || numberOf(f.quantity) <= 0) return "Give how many to move.";
  const there = held.find((r) => r.location.id === f.from);
  return there && numberOf(f.quantity) > there.on_hand ? `${there.location.name} has ${amount(there.on_hand, there.part)}.` : null;
}

export function levelsMissing(f) {
  if (!atLeastNothing(f.reorder)) return "The reorder point is a number, 0 or more.";
  if (!atLeastNothing(f.keep)) return "Keep up to is a number, 0 or more.";
  return good(f.reorder) && good(f.keep) && numberOf(f.keep) < numberOf(f.reorder)
    ? "Keep up to can't be below the reorder point." : null;
}
export const levelsBody = (f, locationId) =>
  ({ location_id: locationId, shelf: f.shelf.trim(), reorder_point: numberOf(f.reorder), keep_up_to: numberOf(f.keep) });

export function orderMissing(f, order = null) {
  if (!f.part) return "Choose the part.";
  if (!f.store) return "Choose the store it's for.";
  if (!good(f.quantity) || numberOf(f.quantity) <= 0) return "Give how many are ordered.";
  if (order && numberOf(f.quantity) < order.received) return `${amount(order.received, order.part)} have arrived already.`;
  return atLeastNothing(f.price) ? null : "The price is a number, 0 or more.";
}
export const orderBody = (f) => ({
  location_id: f.store, quantity: numberOf(f.quantity), supplier: f.supplier.trim(), reference: f.reference.trim(),
  expected: f.expected || null, unit_cost: numberOf(f.price), note: f.note.trim(),
});

export function receiveMissing(f, order) {
  if (!good(f.quantity) || numberOf(f.quantity) <= 0) return "Give how many arrived.";
  if (numberOf(f.quantity) > order.to_come) return `Only ${amount(order.to_come, order.part)} ${order.to_come === 1 ? "is" : "are"} still to come: change the order first.`;
  return atLeastNothing(f.price) ? null : "The price is a number, 0 or more.";
}
// The price paid, where it isn't the part's cost: what ticking the box would change. null: nothing to offer.
export function costOffer(price, part) {
  const paid = good(price) ? numberOf(price) : null;
  if (paid == null || (part.unit_cost != null && Math.abs(paid - part.unit_cost) < 1e-9)) return null;
  return part.unit_cost == null ? `Make ${exactCost(paid)} the part's cost (it has none)`
    : `Make ${exactCost(paid)} the part's cost (now ${exactCost(part.unit_cost)})`;
}
export const receiveBody = (f, order) => ({
  quantity: numberOf(f.quantity), on: f.on || null, unit_cost: numberOf(f.price), note: f.note.trim(),
  set_unit_cost: !!(f.setCost && costOffer(f.price, order.part)), received_before: order.received,
});

// ---- a job's parts ----------------------------------------------------------------------------------

// Whether the section shows: only where parts are kept somewhere (a workspace with no store looks as it
// always has), on an open job or one that had parts planned.
export const showsJobParts = (d, open) => !!d && d.stores.length > 0 && (open || d.parts.length > 0);

const HOW = { only: "the only store", place: "the store for where it is", chosen: "chosen for this job" };
export const jobStoreText = (d) => (d.store ? `From ${d.store.name}, ${HOW[d.store.how]}.` : "No store chosen for this job.");

// {tone, text, more}: whether what's left is there in time.
export function jobPartState(r) {
  if (!(r.left > 0)) return { tone: "neutral", text: r.used > 0 ? "Used" : "None needed", more: "" };
  if (!r.from.length || r.from.some((x) => x.short == null)) {
    const some = r.from.flatMap((x) => (x.elsewhere || []).map((e) => `${amount(e.free, r.part)} spare in ${e.location.name}`));
    return { tone: "warning", text: "No store chosen", more: some.join(", ") };
  }
  const short = r.from.filter((x) => x.short > 0);
  if (short.length) {
    const lands = short.find((x) => x.lands)?.lands;
    const else_ = short.map(elsewhereText).filter(Boolean).join(", ");
    return { tone: "danger", text: `${amount(r.short, r.part)} short`,
      more: [lands && `an order brings it on ${formatDate(lands)}`, else_].filter(Boolean).join(", ") };
  }
  const there = r.from.every((x) => x.on_hand - x.before >= x.quantity - 1e-9);
  return there ? { tone: "success", text: "In stock", more: "" } : { tone: "accent", text: "On order, in time", more: "" };
}
export const shelvesOf = (r) => [...new Set(r.from.map((x) => x.shelf).filter(Boolean))].join(", ");
// The part that will be used in this one's place, where it has been superseded.
export const insteadOf = (r) => r.from.filter((x) => x.part.id !== r.part.id).map((x) => x.part.part_number).join(", ");

// ---- visits that will find a part short ---------------------------------------------------------------

export const shortKey = (id, on) => `${id}:${on || ""}`;
// {"<package or task id>:<date>": "S-100 short by 1"}, for a plan's Next visits.
export function shortByVisit(data) {
  return Object.fromEntries((data?.visits || []).map((v) => [shortKey(v.for.id, v.on), visitShortText(v)]));
}
// A job's own line in a list (My work): the first two parts, then how many more.
export function shortPartsText(parts = []) {
  const more = parts.length - 2;
  return visitShortText({ parts: parts.slice(0, 2) }) + (more > 0 ? ` and ${plural(more, "more part")}` : "");
}
export const visitShortText = (v) => v.parts.map((p) => `${p.part.part_number} short by ${amount(p.short, p.part)}`).join(", ");
// The same, saying which store runs short, where there's more than one: "S-100 short by 1 in Main store".
export function visitShortWhere(v, stores = 0) {
  if (!(stores > 1)) return visitShortText(v);
  const by = new Map();
  for (const p of v.parts) by.set(p.location?.name, [...(by.get(p.location?.name) || []), p]);
  return [...by].map(([name, parts]) => visitShortText({ parts }) + (name ? ` in ${name}` : "")).join("; ");
}

// ---- the store a place draws on -------------------------------------------------------------------------

// "" where there's nothing to choose (one store or none, and nothing set).
export function placeStoreText(d) {
  if (!d || (d.stores.length < 2 && !d.store)) return "";
  if (d.how === "own") return `Parts for the work here come from ${d.draws_on.name}.`;
  if (d.how === "above") return `Parts for the work here come from ${d.draws_on.name}, set for a place this is in.`;
  if (d.how === "only") return `Parts for the work here come from ${d.draws_on.name}, the only store.`;
  return "No store is set for this place, so what its work needs isn't looked for in any store.";
}
