import { downloadFile, patchJson, postJson, putJson, request } from "../core.js";

// ---- item classes and the manufacturer register (Reliafy Maintenance; optional) ----
export function getItemClasses() {
  return request("/api/maintenance/item-classes");
}
export function getItemClass(id) {
  return request(`/api/maintenance/item-classes/${id}`);
}
// An item class's fleet: every position whose fitted item is of the class (or a class inside it),
// each with its risk now from the condition and life model linked to its position. `within` (a
// position id: one asset's tree): only the members inside it, counted by the server.
export function getClassFleet(id, within = null) {
  const q = within ? `?within=${encodeURIComponent(within)}` : "";
  return request(`/api/maintenance/item-classes/${encodeURIComponent(id)}/fleet${q}`);
}
// One position's risk now: its row as a class's fleet gives it, with its curves when it is scored
// (`member`, null with nothing fitted: `why`), and the condition and life model that scores it
// (`model`, null with none linked). Whatever its item's class.
// ``curves`` false: the numbers alone (the Summary's status badge), not the charts' curves.
export function getPositionCondition(id, { curves = true } = {}) {
  return request(`/api/maintenance/positions/${encodeURIComponent(id)}/condition${curves ? "" : "?curves=false"}`);
}
// The Explorer's Condition monitoring tab on a node (a position or a place) with positions below
// it: every one of them with condition monitoring, its risk now and its life left, the node's own
// first, each with where it lives (`subject`). `within`: the asset opened (?root=).
export function getConditionBelow(id, within = null) {
  const q = within ? `?within=${encodeURIComponent(within)}` : "";
  return request(`/api/maintenance/condition-below/${encodeURIComponent(id)}${q}`);
}
// The Explorer's Summary counts on a node: its own (`here`) and below it at any depth (`inside`):
// positions, fitted items, tasks, failure modes, models, failure reports. `within`: as above.
export function getRollup(id, within = null) {
  const q = within ? `?within=${encodeURIComponent(within)}` : "";
  return request(`/api/maintenance/rollup/${encodeURIComponent(id)}${q}`);
}
export function createItemClass(body) {
  return postJson("/api/maintenance/item-classes", body);
}
export function updateItemClass(id, body) {
  return patchJson(`/api/maintenance/item-classes/${id}`, body);
}
export function retireItemClass(id, reason = "") {
  return postJson(`/api/maintenance/item-classes/${id}/retire`, { reason });
}
// An item or part's class (null takes it away).
export function assignItemClass(targetId, itemClassId) {
  return postJson("/api/maintenance/item-classes/assign", { target_id: targetId, item_class_id: itemClassId || null });
}
// A taxonomy as CSV or JSON text; a dry run unless dryRun is false.
export function importItemClasses({ format, text, dryRun = true, source }) {
  return postJson("/api/maintenance/item-classes/import", { format, text, dry_run: dryRun, source });
}
export function loadStarterItemClasses(dryRun = true) {
  return postJson("/api/maintenance/item-classes/starter", { dry_run: dryRun });
}
export function downloadItemClasses(format = "csv") {
  return downloadFile(`/api/maintenance/item-classes/export?format=${format}`, `item-classes.${format}`);
}
export function setItemAttributes(itemId, values) {
  return putJson(`/api/maintenance/items/${itemId}/attributes`, { values });
}
export function setItemPart(itemId, partId) {
  return putJson(`/api/maintenance/items/${itemId}/part`, { part_id: partId || null });
}
export function listManufacturers() {
  return request("/api/maintenance/manufacturers");
}
export function createManufacturer(body) {
  return postJson("/api/maintenance/manufacturers", body);
}
export function updateManufacturer(id, body) {
  return patchJson(`/api/maintenance/manufacturers/${id}`, body);
}
export function mergeManufacturers(id, intoId) {
  return postJson(`/api/maintenance/manufacturers/${id}/merge`, { into_id: intoId });
}
export function matchManufacturer(text) {
  return request(`/api/maintenance/manufacturers/match?text=${encodeURIComponent(text)}`);
}
// An item or part's maker in the register (null unlinks it).
export function linkManufacturer(targetId, manufacturerId) {
  return postJson("/api/maintenance/manufacturers/link", { target_id: targetId, manufacturer_id: manufacturerId || null });
}
export function linkManufacturersByName(dryRun = true) {
  return postJson("/api/maintenance/manufacturers/link-by-name", { dry_run: dryRun });
}
