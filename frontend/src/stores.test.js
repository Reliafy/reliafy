// Maintenance › Stores: the words and figures of stock, what runs out, orders for parts and what to buy, and
// what the forms check and send (stores.js).
import test from "node:test";
import assert from "node:assert/strict";
import {
  NOWHERE, aheadFrom, aheadParams, amount, buyNote, freeText, buySentence, comingText, costOffer, elsewhereText, insteadOf, jobPartState, jobStoreText, levelsBody,
  levelsMissing, moveMissing, orderBody, orderMissing, orderStatus, ordersSentence, placeStoreText, receiveBody, receiveMissing,
  runOutLeavesOut, runOutSentence, shortByVisit, shortKey, shortPartsText, shownOrders, shownStock, showsJobParts, stockChips, stockSentence, storeOptions,
  storeTab, storesPath, visitShortWhere, workLine,
} from "./stores.js";

const seal = { id: "p1", part_number: "S-100", name: "Mechanical seal", unit: "each", unit_cost: 120 };
const oil = { id: "p2", part_number: "OIL-46", name: "Hydraulic oil", unit: "L", unit_cost: null };
const main = { id: "s1", name: "Main store" };
const quarry = { id: "s2", name: "Quarry store" };
const row = (more = {}) => ({ part: seal, location: main, shelf: "", on_hand: 3, needed: 1, free: 2, short: 0, on_order: 0, late: 0, expected: null,
  reorder_point: null, keep_up_to: null, low: false, value: 360, ...more });

test("a link says the tab and what it's narrowed to", () => {
  assert.equal(storesPath(), "/maintenance/stores");
  assert.equal(storesPath("orders"), "/maintenance/stores?tab=orders");
  assert.equal(storesPath("stock", { store: "s1" }), "/maintenance/stores?store=s1");
  assert.equal(storeTab("orders"), "orders");
  assert.equal(storeTab("nonsense"), "stock");
});

test("how far ahead: the address, else the last choice, else 30 days; never past a year", () => {
  const at = (q) => aheadFrom(new URLSearchParams(q), { value: 90, unit: "days" });
  assert.deepEqual(at("days=365"), { value: 365, unit: "days" });
  assert.deepEqual(at("weeks=6"), { value: 6, unit: "weeks" });
  assert.deepEqual(at(""), { value: 90, unit: "days" });
  assert.deepEqual(aheadFrom(new URLSearchParams("days=900")), { value: 30, unit: "days" });
  assert.deepEqual(aheadParams({ value: 6, unit: "weeks" }), { days: "", weeks: "6" });
});

test("a number says its unit unless the part is counted one by one", () => {
  assert.equal(amount(4, seal), "4");
  assert.equal(amount(2.5, oil), "2.5 L");
  assert.equal(amount(null, seal), "—");
  assert.deepEqual([24, 1, 0].map((n) => amount(n, { ...oil, unit: "bottle" })), ["24 bottles", "1 bottle", "0 bottles"]);
});

test("what's free is never less than none: what the jobs need beyond it is said beside it", () => {
  assert.deepEqual(freeText(row({ on_hand: 0, needed: 1, free: -1 })), { free: "0", more: "1 more needed" });
  assert.deepEqual(freeText(row({ part: oil, free: 2 })), { free: "2 L", more: "" });
  assert.deepEqual(freeText({ free: -2 }, { unit: "box" }), { free: "0 boxes", more: "2 boxes more needed" });
});

test("stock is narrowed by store, by what's wrong with it and by words", () => {
  const rows = [row({ shelf: "Rack 4" }), row({ location: quarry, on_hand: 0, needed: 1, free: -1, short: 1 }), row({ part: oil, low: true }),
    row({ part: oil, location: null, on_order: 2 })];
  const found = (f) => shownStock(rows, f).length;
  assert.equal(found({}), 4);
  assert.equal(found({ store: "s1" }), 2);
  assert.equal(found({ store: NOWHERE }), 1);
  assert.equal(found({ show: "low" }), 1);
  assert.equal(found({ show: "short" }), 1);
  assert.equal(found({ show: "order" }), 1);
  assert.equal(found({ query: "seal rack" }), 1);
  assert.deepEqual(stockChips(rows[1]).map((c) => c.text), ["Short"]);
  assert.deepEqual(stockChips(rows[2]).map((c) => c.text), ["Low"]);
  assert.deepEqual(stockChips(row({ location: null, needed: 2, free: null, short: null })), []); // no store to look in: not known
  assert.deepEqual(stockChips(row({ needed: 4, free: -1, on_order: 3, short: 0 })), []); // an order comes in time
  assert.deepEqual(storeOptions({ rows, stores: [main] }).map((o) => o.label), ["All stores", "Main store", "In no store"]);
});

test("the stock's worth says what has no cost", () => {
  const data = { stores: [{ ...main, value: 360 }, { ...quarry, value: 12340 }], value: { total: 12700, no_cost: 1 } };
  assert.equal(stockSentence(data), "Stock worth $12,700 in 2 stores. 1 part on hand has no cost.");
  assert.equal(stockSentence(data, "s2"), "Stock worth $12,340 in Quarry store.");
  assert.equal(stockSentence({ stores: [], value: { total: 0, no_cost: 0 } }), "");
});

test("what's coming says when, and what's late", () => {
  assert.equal(comingText(row()), "");
  assert.equal(comingText(row({ on_order: 4, expected: "2026-12-03" })), "due 3 Dec 2026");
  assert.equal(comingText(row({ on_order: 4, late: 4 })), "late");
  assert.equal(comingText(row({ on_order: 4, late: 1, expected: "2026-12-03" })), "1 of it late");
  assert.equal(comingText(row({ on_order: 4 })), "no date given");
});

test("running out says how many and the first, or that nothing does", () => {
  const base = { to: "2026-12-09", short: [], no_store: [], covered: 0, not_on_dates: [], unnamed: 0 };
  const short = { part: seal, first: "2026-11-20" };
  assert.equal(runOutSentence({ ...base, short: [short] }), "1 part runs short by 9 Dec 2026. The first is S-100 Mechanical seal, on 20 Nov 2026.");
  assert.equal(runOutSentence({ ...base, short: [short, short] }).startsWith("2 parts run short"), true);
  assert.equal(runOutSentence({ ...base, covered: 3 }), "Nothing runs short by 9 Dec 2026: the stores have all 3 parts the work needs in time.");
  assert.equal(runOutSentence(base), "Nothing is needed from the stores by 9 Dec 2026.");
  assert.equal(runOutSentence({ ...base, no_store: [short] }), "No store is chosen for what's needed by 9 Dec 2026.");
  assert.deepEqual(runOutLeavesOut(base), []);
  assert.deepEqual(runOutLeavesOut({ ...base, not_on_dates: [1], unnamed: 2 }), [
    "1 task with parts has no date to go by, so what it uses isn't counted.", "2 tasks name parts in words only, so they aren't counted."]);
});

test("a job or a visit says when, how many and how short", () => {
  const job = workLine({ kind: "job", id: "w1", number: 12, title: "Change the seal", subject: { name: "Pump 1" }, on: "2026-11-09", due: "2026-11-02",
    quantity: 2, short: 1, lands: "2026-12-01" }, seal);
  assert.deepEqual([job.job, job.text, job.on, job.needs, job.short, job.note], ["w1", "#12 Change the seal", "2 Nov 2026", "2", "1 short", "made up on 1 Dec 2026 by an order"]);
  const visit = workLine({ kind: "visit", id: "t1", title: "Monthly visit", subject: null, on: "2026-11-20", due: "2026-11-20", quantity: 1, short: 0 }, seal);
  assert.deepEqual([visit.job, visit.text, visit.short, visit.note], [null, "Monthly visit", "", ""]);
  assert.equal(elsewhereText({ part: seal, elsewhere: [{ location: quarry, free: 2 }], alike: [{ part_number: "S-200", free: 1 }] }),
    "2 spare in Quarry store, 1 of S-200 could be used");
});

const order = (more = {}) => ({ id: "o1", part: seal, location: main, quantity: 5, received: 0, to_come: 5, status: "on_order", late: false,
  expected: "2026-11-20", supplier: "Bearing Supplies", reference: "PO 881", unit_cost: 130, ...more });

test("an order's status, its list and its answer", () => {
  assert.deepEqual(orderStatus(order(), "2026-11-09"), { tone: "neutral", text: "On order" });
  assert.deepEqual(orderStatus(order({ late: true }), "2026-11-24"), { tone: "danger", text: "4 days late" });
  assert.deepEqual(orderStatus(order({ received: 2, to_come: 3, status: "part_received" }), "2026-11-09"), { tone: "accent", text: "2 of 5 arrived" });
  assert.equal(orderStatus(order({ received: 5, to_come: 0, status: "received" }), "2026-11-09").text, "Arrived");
  const cancelled = order({ received: 2, to_come: 0, status: "cancelled" });
  assert.equal(orderStatus(cancelled, "2026-11-09").text, "2 of 5 arrived, the rest cancelled");
  assert.equal(orderStatus({ ...cancelled, received: 0 }, "2026-11-09").text, "Cancelled");
  const all = [order(), order({ late: true }), cancelled];
  assert.equal(shownOrders(all, "open", "").length, 2);
  assert.equal(shownOrders(all, "closed", "").length, 1);
  assert.equal(shownOrders(all, "", "bearing 881").length, 3);
  assert.equal(ordersSentence(all), "2 orders to come, 1 late.");
  assert.equal(ordersSentence([cancelled]), "Nothing is on order.");
});

test("what to buy adds up what has a cost", () => {
  const d = { to: "2026-12-09", rows: [{}, {}], cost: { total: 240, no_cost: 1 } };
  assert.equal(buySentence(d), "2 parts to buy, about $240. 1 part here has no cost.");
  assert.equal(buySentence({ ...d, rows: [{}], cost: { total: 0, no_cost: 1 } }), "1 part to buy. 1 part here has no cost.");
  assert.equal(buyNote({ part: seal, elsewhere: [{ location: quarry, free: 2 }], supplier: "Seals Ltd", lead_time_days: 21 }), "2 spare in Quarry store · last from Seals Ltd · takes 21 days");
  assert.equal(buyNote({ part: seal, elsewhere: [], supplier: "", lead_time_days: null }), "");
  assert.equal(buySentence({ ...d, rows: [] }), "Nothing to buy for the work up to 9 Dec 2026.");
});

test("the forms say what's missing and send what was typed", () => {
  const held = [row()];
  assert.equal(moveMissing({ from: "s1", to: "", quantity: "1" }, held), "Choose where it goes.");
  assert.equal(moveMissing({ from: "s1", to: "s2", quantity: "0" }, held), "Give how many to move.");
  assert.equal(moveMissing({ from: "s1", to: "s2", quantity: "4" }, held), "Main store has 3.");
  assert.equal(moveMissing({ from: "s1", to: "s2", quantity: "3" }, held), null);
  assert.equal(levelsMissing({ reorder: "5", keep: "2" }), "Keep up to can't be below the reorder point.");
  assert.equal(levelsMissing({ reorder: "", keep: "2" }), null);
  assert.equal(levelsMissing({ reorder: "-1", keep: "" }), "The reorder point is a number, 0 or more.");
  assert.deepEqual(levelsBody({ shelf: " Rack 4 ", reorder: "2", keep: "" }, "s1"), { location_id: "s1", shelf: "Rack 4", reorder_point: 2, keep_up_to: null });
  const f = { part: "p1", store: "s1", quantity: "5", supplier: " Bearing Supplies ", reference: "", expected: "", price: "", note: "" };
  assert.equal(orderMissing({ ...f, part: "" }), "Choose the part.");
  assert.equal(orderMissing({ ...f, store: "" }), "Choose the store it's for.");
  assert.equal(orderMissing({ ...f, quantity: "1" }, order({ received: 2 })), "2 have arrived already.");
  assert.equal(orderMissing(f), null);
  assert.deepEqual(orderBody(f), { location_id: "s1", quantity: 5, supplier: "Bearing Supplies", reference: "", expected: null, unit_cost: null, note: "" });
});

test("receiving offers to change the part's cost, and never does it by itself", () => {
  const o = order({ received: 2, to_come: 3 });
  const f = { quantity: "3", on: "", price: "130", note: "", setCost: false };
  assert.equal(receiveMissing({ ...f, quantity: "4" }, o), "Only 3 are still to come: change the order first.");
  assert.equal(receiveMissing(f, o), null);
  assert.equal(costOffer("130", seal), "Make $130 the part's cost (now $120)");
  assert.equal(costOffer("120", seal), null);
  assert.equal(costOffer("", seal), null);
  assert.equal(costOffer("6", oil), "Make $6 the part's cost (it has none)");
  assert.deepEqual(receiveBody(f, o), { quantity: 3, on: null, unit_cost: 130, note: "", set_unit_cost: false, received_before: 2 });
  assert.equal(receiveBody({ ...f, setCost: true }, o).set_unit_cost, true);
  assert.equal(receiveBody({ ...f, setCost: true, price: "120" }, o).set_unit_cost, false); // the box went with the price
});

test("a job's part is in stock, on its way in time, short, or has no store to look in", () => {
  const piece = { part: seal, quantity: 2, on_hand: 3, before: 1, short: 0, shelf: "Rack 4", elsewhere: [], alike: [], lands: null };
  const r = (more, left = 2) => ({ part: seal, planned: 2, used: 0, left, short: 0, own: false, tasks: [], from: [{ ...piece, ...more }] });
  assert.equal(jobPartState(r({})).text, "In stock");
  assert.equal(jobPartState(r({ on_hand: 1 })).text, "On order, in time");
  const short = jobPartState({ ...r({ short: 1, lands: "2026-12-01", elsewhere: [{ location: quarry, free: 2 }] }), short: 1 });
  assert.deepEqual([short.tone, short.text, short.more], ["danger", "1 short", "an order brings it on 1 Dec 2026, 2 spare in Quarry store"]);
  assert.equal(jobPartState(r({ short: null, elsewhere: [{ location: quarry, free: 2 }] })).more, "2 spare in Quarry store");
  assert.equal(jobPartState({ ...r({}, 0), used: 2 }).text, "Used");
  assert.equal(insteadOf(r({ part: { id: "p9", part_number: "S-101" } })), "S-101");
  assert.equal(insteadOf(r({})), "");
});

test("a workspace that keeps no stock sees nothing about it", () => {
  assert.equal(showsJobParts({ stores: [], parts: [{}] }, true), false);
  assert.equal(showsJobParts({ stores: [main], parts: [] }, true), true);
  assert.equal(showsJobParts({ stores: [main], parts: [] }, false), false);
  assert.equal(placeStoreText({ stores: [], store: null, draws_on: null, how: null }), "");
  assert.equal(placeStoreText({ stores: [main], store: null, draws_on: main, how: "only" }), "");
  assert.deepEqual(shortByVisit(null), {});
});

test("which store, and why", () => {
  assert.equal(jobStoreText({ store: { ...main, how: "place" } }), "From Main store, the store for where it is.");
  assert.equal(jobStoreText({ store: null }), "No store chosen for this job.");
  const two = { stores: [main, quarry], store: null, draws_on: quarry };
  assert.equal(placeStoreText({ ...two, how: "above" }), "Parts for the work here come from Quarry store, set for a place this is in.");
  assert.equal(placeStoreText({ ...two, store: quarry, how: "own" }), "Parts for the work here come from Quarry store.");
  assert.match(placeStoreText({ ...two, draws_on: null, how: null }), /^No store is set/);
});

test("a visit that will be short is found by its package or task and its date", () => {
  const found = shortByVisit({ visits: [{ for: { kind: "package", id: "k1" }, on: "2026-12-25", parts: [{ part: seal, short: 1 }, { part: oil, short: 2 }] }] });
  assert.equal(found[shortKey("k1", "2026-12-25")], "S-100 short by 1, OIL-46 short by 2 L");
});

test("a visit that's short says which store, where there's more than one", () => {
  const depot = { id: "s2", name: "Depot" };
  const one = { parts: [{ part: seal, short: 1, location: main }, { part: oil, short: 2, location: main }] };
  assert.equal(visitShortWhere(one, 1), "S-100 short by 1, OIL-46 short by 2 L");
  assert.equal(visitShortWhere(one, 2), "S-100 short by 1, OIL-46 short by 2 L in Main store");
  assert.equal(visitShortWhere({ parts: [one.parts[0], { ...one.parts[1], location: depot }] }, 2),
    "S-100 short by 1 in Main store; OIL-46 short by 2 L in Depot");
});

test("a job's line in My work names two short parts, and counts the rest", () => {
  const [a, b] = [{ part: seal, short: 1 }, { part: oil, short: 2 }];
  assert.equal(shortPartsText(), "");
  assert.equal(shortPartsText([a]), "S-100 short by 1");
  assert.equal(shortPartsText([a, b]), "S-100 short by 1, OIL-46 short by 2 L");
  assert.equal(shortPartsText([a, b, a]), "S-100 short by 1, OIL-46 short by 2 L and 1 more part");
  assert.equal(shortPartsText([a, b, a, b]), "S-100 short by 1, OIL-46 short by 2 L and 2 more parts");
});
