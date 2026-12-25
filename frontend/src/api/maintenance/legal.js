import { downloadFile, request } from "../core.js";
// ---- everything required by law, in one list (backend/maintenance/legal_work.py) ---------------------------
// asked: {location_id?, show?: overdue|failed|missing|run_out, q?, limit?, offset?}.
const query = (asked) => {
  const q = new URLSearchParams(Object.entries(asked || {}).filter(([, v]) => v != null && v !== ""));
  return q.toString() ? `?${q}` : "";
};

export const getLegalWork = (asked) => request(`/api/maintenance/legal-work${query(asked)}`);
// The whole list as it's narrowed.
export const downloadLegalWork = (asked) => downloadFile(`/api/maintenance/legal-work/export${query(asked)}`, "Required by law.xlsx");
