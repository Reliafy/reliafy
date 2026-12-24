import { downloadFile, request } from "../core.js";
// ---- how maintenance went over a period (backend/maintenance/performance/) ---------------------------
// asked: {start, end, position_id | location_id}; days as YYYY-MM-DD, the last 12 months without them.
const query = (asked) => {
  const q = new URLSearchParams(Object.entries(asked || {}).filter(([, v]) => v != null && v !== ""));
  const text = q.toString();
  return text ? `?${text}` : "";
};

export const getPerformance = (asked) => request(`/api/maintenance/performance${query(asked)}`);
// What's behind a figure: {figure, part?, month?, asset_id?, key?, person?, limit?, offset?} with the same period and place.
export const getPerformanceRows = (asked) => request(`/api/maintenance/performance/rows${query(asked)}`);
export const downloadPerformance = (asked) => downloadFile(`/api/maintenance/performance/export${query(asked)}`, "Performance.xlsx");
