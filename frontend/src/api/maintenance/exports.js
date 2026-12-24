import { downloadFile, postJson, request } from "../core.js";
// ---- the workspace's maintenance data as files (backend/maintenance/export_jobs.py) ----------------
// {exports: [{format, status, progress, file, error}]}
export const getMaintenanceExports = () => request("/api/maintenance/export");
// Have one made (format: "xlsx" or "zip"); it's made in the background.
export const startMaintenanceExport = (format) => postJson("/api/maintenance/export", { format });
export const downloadMaintenanceExport = (format) => downloadFile(`/api/maintenance/export/${format}`, `Maintenance.${format}`);

// The Orders page's list with its filters: tab "open" or "done".
export function downloadWorkOrders({ tab, locationId, kind, query, person, priority, format = "xlsx" } = {}) {
  const q = new URLSearchParams({ status: tab, format });
  if (locationId) q.set("location_id", locationId);
  if (kind) q.set("kind", kind);
  if (query && query.trim()) q.set("q", query.trim());
  if (person) q.set("person", person);
  if (priority) q.set("priority", priority);
  return downloadFile(`/api/maintenance/work-orders/export?${q}`, `Work orders.${format}`);
}
