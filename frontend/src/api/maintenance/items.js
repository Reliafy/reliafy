import { postJson, request } from "../core.js";

// ---- products (designs) and the items built from them --------------------------

export function listProducts() {
  return request("/api/maintenance/products");
}
export function getProduct(id) {
  return request(`/api/maintenance/products/${encodeURIComponent(id)}`);
}
// {name, part_number?, rev?, description?}: the design's top position and its part, together.
export function createProduct(body) {
  return postJson("/api/maintenance/products", body);
}
export function listProductItems(id) {
  return request(`/api/maintenance/products/${encodeURIComponent(id)}/items`);
}
// Every built item's meters with their last readings: {today, meters, items, left_out}.
export function getItemReadings(id) {
  return request(`/api/maintenance/products/${encodeURIComponent(id)}/readings`);
}
// {readings: [{position_id, unit, value, on?}], on}: all of them or none ({ok, saved, problems}).
export function saveItemReadings(id, body) {
  return postJson(`/api/maintenance/products/${encodeURIComponent(id)}/readings`, body);
}
// The counters a design gives each item built from it: {position_id?, unit, name?} → {design_meters}.
export function addDesignMeter(id, body) {
  return postJson(`/api/maintenance/products/${encodeURIComponent(id)}/meters`, body);
}
export function removeDesignMeter(id, meterId) {
  return request(`/api/maintenance/products/${encodeURIComponent(id)}/meters/${encodeURIComponent(meterId)}`, { method: "DELETE" });
}
// Build an item from a product: {serial, rev?, dry_run} (dry_run true only says what it would make).
export function buildProductItem(id, body) {
  return postJson(`/api/maintenance/products/${encodeURIComponent(id)}/build`, body);
}
// Design changes reaching built items: what differs per item, its revisions and recent Applies.
export function getDesignChanges(id) {
  return request(`/api/maintenance/products/${encodeURIComponent(id)}/design-changes`);
}
// {items?, changes?, rev?, dry_run}: dry_run true (the default) writes nothing.
export function applyDesign(id, body) {
  return postJson(`/api/maintenance/products/${encodeURIComponent(id)}/apply`, body);
}
export function undoDesignApply(applyId) {
  return postJson(`/api/maintenance/design-applies/${encodeURIComponent(applyId)}/undo`, {});
}
// {rev, note?}: a new revision label for the design (nothing else moves).
export function newDesignRevision(id, body) {
  return postJson(`/api/maintenance/products/${encodeURIComponent(id)}/revisions`, body);
}
// {kind: group|model|task|mission, copy_id, dry_run}: a copy edited on the item set back to the design's.
export function followDesign(body) {
  return postJson("/api/maintenance/follow-design", body);
}
// A design position (or the product itself) across every item built from it.
export function getDesignRollup(positionId) {
  return request(`/api/maintenance/positions/${encodeURIComponent(positionId)}/design-rollup`);
}
// Every item with its product, type, position path, status and open reports.
export function listItemsOverview({ productId, itemClassId, q, limit = 500, offset = 0 } = {}) {
  const p = new URLSearchParams({ limit: String(limit), offset: String(offset) });
  if (productId) p.set("product_id", productId);
  if (itemClassId) p.set("item_class_id", itemClassId);
  if (q) p.set("q", q);
  return request(`/api/maintenance/items/overview?${p}`);
}

// Items, optionally only an item class's (with the classes inside it) or a
// manufacturer's ("none": those with none).
export function listMaintenanceItems({ itemClassId, manufacturerId } = {}) {
  const q = new URLSearchParams();
  if (itemClassId) q.set("item_class_id", itemClassId);
  if (manufacturerId) q.set("manufacturer_id", manufacturerId);
  const qs = q.toString();
  return request(`/api/maintenance/items${qs ? `?${qs}` : ""}`);
}

// A new item ({name, serial}): not fitted; place it, or fit it, after.
export function createMaintenanceItem(body) {
  return postJson("/api/maintenance/items", body);
}

// of: a product's id (its design locations) or a built item's top position
// (the locations it carries) instead of the places you look after.
export function listMaintenanceLocations(of = null) {
  return request(`/api/maintenance/locations${of ? `?of=${encodeURIComponent(of)}` : ""}`);
}

// What's inside the assets, for the Assets list's search: positions by name or tag,
// items by name, serial or part number, each with the asset it's at (site).
export function searchAssets(q, { signal } = {}) {
  return request(`/api/maintenance/search?q=${encodeURIComponent(q)}`, signal ? { signal } : undefined);
}

// The one search for everything (the header's search, ⌘K): each kind's best matches the viewer
// can open in the active workspace, grouped by kind ({q, groups: [{kind, label, total, results}]}).
export function searchEverything(q, { kinds = null, limit = 5, signal } = {}) {
  const query = new URLSearchParams({ q, limit: String(limit) });
  if (kinds) query.set("kinds", kinds.join(","));
  return request(`/api/search?${query}`, signal ? { signal } : undefined);
}

// Every item of a product (built from one, or of a product's part), with where it is.
export function listItemsOfProducts() {
  return request("/api/maintenance/items/of-products");
}

// Delete an item: dryRun (the default) says what would go, or why it can't. The item is
// retired, its history kept; a built item at the top of its tree takes the tree too.
export function deleteMaintenanceItem(id, { dryRun = true } = {}) {
  return postJson(`/api/maintenance/items/${encodeURIComponent(id)}/delete`, { dry_run: dryRun });
}

// Undo an item's delete (with the tree that went with it).
export function undeleteMaintenanceItem(id) {
  return postJson(`/api/maintenance/items/${encodeURIComponent(id)}/undelete`, {});
}

// The assets: the top-level places with what each holds, and the positions at none.
// horizonDays: how far ahead the Due column looks (the viewer's Horizon choice; 30 by default).
export function listMaintenancePlaces(horizonDays = 30) {
  return request(horizonDays === 30 ? "/api/maintenance/places" : `/api/maintenance/places?horizon_days=${encodeURIComponent(horizonDays)}`);
}

export function createMaintenanceLocation(body) {
  return postJson("/api/maintenance/locations", body);
}

export function placeMaintenanceItem(itemId, locationId) {
  return postJson(`/api/maintenance/items/${itemId}/place`, { location_id: locationId });
}

export function openWorkOrder(body) {
  return postJson("/api/maintenance/work-orders", body);
}

// The tasks falling due within the window (overdue ones too), soonest first.
export function listDueTasks(horizonDays = 30) {
  return request(`/api/maintenance/due?horizon_days=${encodeURIComponent(horizonDays)}`);
}

export function generateWorkOrders(horizonDays = 30, locationId = null) {
  return postJson("/api/maintenance/work-orders/generate", {
    horizon_days: horizonDays, ...(locationId ? { location_id: locationId } : {}),
  });
}

export function getWorkOrder(id) {
  return request(`/api/maintenance/work-orders/${id}`);
}

// The tasks required by law whose next date, on the plan's dates, falls late if it's done that day.
export function getAfterClosing(id, on) {
  return request(`/api/maintenance/work-orders/${id}/after-closing?on=${encodeURIComponent(on)}`);
}
export function closeWorkOrder(id, body) {
  return postJson(`/api/maintenance/work-orders/${id}/close`, body);
}
// Readings and settings taken at a work order, recorded now ([{point_id, value, task_id?}]): returns the work order.
export function recordWorkOrderReadings(id, readings) {
  return postJson(`/api/maintenance/work-orders/${id}/readings`, { readings });
}

export function setTaskLastDone(taskId, lastDone) {
  return request(`/api/maintenance/tasks/${taskId}`, {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ last_done: lastDone }),
  });
}
