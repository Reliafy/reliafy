import { downloadFile, excelForm, patchJson, postJson, putJson, request } from "../core.js";

// ---- product structure: parts made of parts (#435) ----
export function getMaintenancePart(id) {
  return request(`/api/maintenance/parts/${id}`);
}
export function getPartStructure(id) {
  return request(`/api/maintenance/parts/${id}/structure`);
}
export function getPartWhereUsed(id) {
  return request(`/api/maintenance/parts/${id}/where-used`);
}
// {childId, quantity, ref}; each returns the structure.
export function addPartComponent(partId, { childId, quantity, ref }) {
  return postJson(`/api/maintenance/parts/${partId}/structure`, { child_id: childId, quantity, ref });
}
export function updatePartComponent(partId, childId, body) {
  return patchJson(`/api/maintenance/parts/${partId}/structure/${childId}`, body);
}
export function removePartComponent(partId, childId) {
  return request(`/api/maintenance/parts/${partId}/structure/${childId}`, { method: "DELETE" });
}
export function setPartLevel(partId, level) {
  return putJson(`/api/maintenance/parts/${partId}/level`, { level: level || "" });
}
export function getPartLevels() {
  return request("/api/maintenance/parts/levels");
}
// levels: names, top first; renamed: {old: new}.
export function setPartLevels(levels, renamed = {}) {
  return putJson("/api/maintenance/parts/levels", { levels, renamed });
}
// A dry run unless dryRun is false; levels null: every part becomes a position.
export function positionsFromStructure(partId, { parentId = null, levels = null, dryRun = true } = {}) {
  return postJson(`/api/maintenance/parts/${partId}/structure/positions`,
    { parent_id: parentId, levels, dry_run: dryRun });
}
// A BOM from CSV or Excel (sheet and header row for a workbook); a dry run unless dryRun is false.
// levelsByDepth: an indented BOM's levels name its parts' indenture levels from the workspace's list.
export function importBom(file, { dryRun = true, sheet, headerRow, levelsByDepth = false } = {}) {
  return request("/api/maintenance/parts/import-bom", {
    method: "POST",
    body: excelForm(file, sheet, headerRow, {
      dry_run: dryRun ? "true" : "false", ...(levelsByDepth ? { levels_by_depth: "true" } : {}),
    }),
  });
}

// Another system's sheet (backend/maintenance/importer.py): what its columns hold, then the check
// (dryRun) and the import, read through a mapping ({columns, values, date_format}); and the
// mappings saved for the workspace.
export function sheetColumns(file, kind) {
  const form = new FormData();
  form.append("file", file);
  form.append("kind", kind);
  return request("/api/maintenance/import/columns", { method: "POST", body: form });
}

export function importMaintenanceSheet(file, { kind, mapping, dryRun }) {
  const form = new FormData();
  form.append("file", file);
  form.append("kind", kind);
  form.append("profile", JSON.stringify(mapping));
  form.append("dry_run", dryRun ? "true" : "false");
  return request("/api/maintenance/import", { method: "POST", body: form });
}

export function saveImportMapping(body) {
  return request("/api/maintenance/import/profiles", {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body),
  });
}

export function removeImportMapping(id) {
  return request(`/api/maintenance/import/profiles/${encodeURIComponent(id)}`, { method: "DELETE" });
}

// The asset tree in a spreadsheet (backend/maintenance/hierarchy.py): the whole tree or one
// branch (positionId) as an Excel workbook or a CSV, and the same file back (a dry run unless
// dryRun is false; with any problem nothing is written).
export function downloadTreeSheet({ positionId = null, format = "xlsx" } = {}) {
  const q = new URLSearchParams({ format });
  if (positionId) q.set("position_id", positionId);
  return downloadFile(`/api/maintenance/hierarchy/export?${q}`, `Asset tree.${format}`);
}

export function importTreeSheet(file, dryRun = true) {
  const form = new FormData();
  form.append("file", file);
  form.append("dry_run", dryRun ? "true" : "false");
  return request("/api/maintenance/hierarchy/import", { method: "POST", body: form });
}

export function getClassEconomics(positionClass, { interval, unit, horizonYears, discountRate } = {}) {
  const q = new URLSearchParams({ position_class: positionClass });
  if (interval) q.set("interval", interval);
  if (unit) q.set("unit", unit);
  if (horizonYears) q.set("horizon_years", horizonYears);
  if (discountRate !== undefined && discountRate !== "") q.set("discount_rate", discountRate);
  return request(`/api/maintenance/classes/economics?${q}`);
}

// The class's failure forecast from the register (#407).
// serviceLevel / leadTimeDays (what-ifs for every spare) and reviewDays set its
// spares' stock levels (#31).
export function getClassForecast(positionClass, { period = "month", periods = 12, serviceLevel, leadTimeDays,
  reviewDays } = {}) {
  const q = new URLSearchParams({ position_class: positionClass, period, periods: String(periods) });
  if (serviceLevel) q.set("service_level", serviceLevel);
  if (leadTimeDays !== undefined && leadTimeDays !== null && leadTimeDays !== "") q.set("lead_time_days", leadTimeDays);
  if (reviewDays) q.set("review_days", reviewDays);
  return request(`/api/maintenance/classes/forecast?${q}`);
}
// Several classes' forecasts in one read: {forecasts: {class: forecast, or {error, detail}}}.
export function getClassForecasts(positionClasses, { period = "month", periods = 12 } = {}) {
  const q = new URLSearchParams({ period, periods: String(periods) });
  for (const c of positionClasses) q.append("position_class", c);
  return request(`/api/maintenance/classes/forecasts?${q}`);
}
// A catalogue part's fields, e.g. its stock-level settings (lead_time_days,
// service_level, repairable, turnaround_days; null clears one).
export function updateMaintenancePart(partId, body) {
  return patchJson(`/api/maintenance/parts/${partId}`, body);
}

export function addMeasurementPoint(positionId, body) {
  return postJson(`/api/maintenance/positions/${positionId}/points`, body);
}
// A counter on a location (an asset such as a generator set): it ages every position there.
export function addLocationMeasurementPoint(locationId, body) {
  return postJson(`/api/maintenance/locations/${encodeURIComponent(locationId)}/points`, body);
}
// A measurement point on an item: it travels with the item.
export function addItemMeasurementPoint(itemId, body) {
  return postJson(`/api/maintenance/items/${itemId}/points`, body);
}
// The measurement points on several positions and items at once (the
// Explorer's Measurements tab: a branch of the tree): {points, more}. Asked in
// batches so a big branch doesn't make one very long address.
export async function listMeasurementPoints({ positionIds = [], itemIds = [], locationIds = [] } = {}) {
  const BATCH = 80;
  const asks = [];
  for (let i = 0; i < Math.max(positionIds.length, itemIds.length, locationIds.length); i += BATCH) {
    const q = new URLSearchParams();
    const ps = positionIds.slice(i, i + BATCH), is = itemIds.slice(i, i + BATCH), ls = locationIds.slice(i, i + BATCH);
    if (ps.length) q.set("position_ids", ps.join(","));
    if (is.length) q.set("item_ids", is.join(","));
    if (ls.length) q.set("location_ids", ls.join(","));
    asks.push(request(`/api/maintenance/points?${q}`));
  }
  const got = await Promise.all(asks);
  return {
    points: got.flatMap((g) => g.points || []), more: got.some((g) => g.more),
    channels: got.flatMap((g) => g.channels || []),
    consumables: got.flatMap((g) => g.consumables || []),
  };
}
// A point's name, alarm limits (null clears one) or feed tag. Returns the point.
export function updateMeasurementPoint(pointId, body) {
  return patchJson(`/api/maintenance/points/${pointId}`, body);
}
// A position's measuring point to another position, with its readings (and any
// open alarm work order). Returns the point, with from_position_id and a note.
export function moveMeasurementPoint(pointId, positionId) {
  return postJson(`/api/maintenance/points/${encodeURIComponent(pointId)}/move`, { position_id: positionId });
}
// ``at`` (optional) is when it was read, e.g. "2026-10-19T10:14" (#264).
// One measurement point (its own page): latest reading, limits, status, rate or
// trend, and its recent readings with the struck-out ones marked.
export function getMeasurementPoint(pointId) {
  return request(`/api/maintenance/points/${encodeURIComponent(pointId)}`);
}
// Stop measuring at a point: it leaves the lists; its readings stay in the history.
export function retireMeasurementPoint(pointId, reason = "") {
  return postJson(`/api/maintenance/points/${encodeURIComponent(pointId)}/retire`, { reason });
}
// A consumable added at a position (salt into the pool): {qty, part_id | name and unit,
// on | at, cost?, note?}. A catalogue part comes out of stock where it's held. Returns
// {use_id, from_location, consumable: the position's row for it}.
export function recordConsumableUse(positionId, body) {
  return postJson(`/api/maintenance/positions/${encodeURIComponent(positionId)}/consumables`, body);
}
export function recordMeasurementReading(pointId, value, on, at) {
  return postJson(`/api/maintenance/points/${pointId}/readings`, at ? { value, at } : { value, on });
}
// Strike out a manual reading, or correct its value and/or date; each with a
// reason. Both return the point, its readings list marking what was changed.
export function voidMeasurementReading(readingId, reason) {
  return postJson(`/api/maintenance/readings/${readingId}/void`, { reason });
}
export function correctMeasurementReading(readingId, { value, on, at, reason }) {
  return postJson(`/api/maintenance/readings/${readingId}/correct`, at ? { value, at, reason } : { value, on, reason });
}
