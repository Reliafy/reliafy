import { downloadFile, postJson, putJson, qs, request, sendJson } from "../core.js";

// The stores (views/MaintenanceStores.jsx): stock in its places, parts on order, and what the work coming needs.
const part = (id) => `/api/maintenance/parts/${encodeURIComponent(id)}`;
const order = (id) => `/api/maintenance/part-orders/${encodeURIComponent(id)}`;
const job = (id) => `/api/maintenance/work-orders/${encodeURIComponent(id)}`;
const place = (id) => `/api/maintenance/locations/${encodeURIComponent(id)}/store`;

// Every part in every store, or one part's: {today, rows, stores, value, can_edit}.
export function getStores({ partId = null } = {}) {
  return request(`/api/maintenance/stores${qs({ part_id: partId })}`);
}
// The parts short for the open jobs and the visits of the next so many days (1 to 365).
export function getRunOut(days) {
  return request(`/api/maintenance/stores/run-out${qs({ days })}`);
}
export function getToBuy(days) {
  return request(`/api/maintenance/stores/to-buy${qs({ days })}`);
}
export function downloadToBuy(days) {
  return downloadFile(`/api/maintenance/stores/to-buy${qs({ days, format: "csv" })}`, "Parts to buy.csv");
}
// The visits in the next year that will find a part short, on a position's or place's plan, or of one package.
export function getVisitsShort({ subjectId = null, packageId = null }) {
  return request(`/api/maintenance/stores/visits-short${qs({ subject_id: subjectId, package_id: packageId })}`);
}

// {from_id, to_id, quantity, on?, reason?}
export function moveStock(partId, body) {
  return postJson(`${part(partId)}/move`, body);
}
// {location_id, shelf?, keep_up_to?, reorder_point?}: what's left out stays, null clears a number.
export function setStockLevels(partId, body) {
  return putJson(`${part(partId)}/stock-levels`, body);
}

// {orders, today, can_edit}; status: "open" | "closed" | null for both.
export function listPartOrders({ status = null, partId = null } = {}) {
  return request(`/api/maintenance/part-orders${qs({ status, part_id: partId })}`);
}
// {part_id, location_id, quantity, supplier?, reference?, expected?, unit_cost?, note?}
export function placePartOrder(body) {
  return postJson("/api/maintenance/part-orders", body);
}
export function updatePartOrder(id, body) {
  return sendJson("PATCH")(order(id), body);
}
// {quantity?, on?, unit_cost?, set_unit_cost?, note?, received_before?}
export function receivePartOrder(id, body) {
  return postJson(`${order(id)}/receive`, body);
}
export function undoPartReceipt(id, receiptId) {
  return postJson(`${order(id)}/undo-receipt`, { receipt_id: receiptId });
}
export function cancelPartOrder(id, reason = "") {
  return postJson(`${order(id)}/cancel`, { reason });
}

// The store a place's assets draw their parts from: {store, draws_on, how, stores}.
export function getPlaceStore(locationId) {
  return request(place(locationId));
}
export function setPlaceStore(locationId, storeId) {
  return putJson(place(locationId), { store_id: storeId || null });
}

// A job's planned parts, and whether its store has them.
export function getJobParts(workOrderId) {
  return request(`${job(workOrderId)}/parts-needed`);
}
export function setJobStore(workOrderId, storeId) {
  return putJson(`${job(workOrderId)}/store`, { store_id: storeId || null });
}
// quantity null: back to what its tasks say.
export function planJobPart(workOrderId, partId, quantity) {
  return putJson(`${job(workOrderId)}/planned-parts/${encodeURIComponent(partId)}`, { quantity });
}
