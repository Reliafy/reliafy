import { Link } from "react-router-dom";
import { fmtDate } from "./MaintenanceParts.jsx";
import { lastedText } from "../maintenanceFields.js";
import { reportLink, statusLabel } from "../failureReports.js";

// A failure report where its asset is shown: the item it says failed, and the reports still open.
// The link's `treeDetail` opens the row's details on a phone, from the Explorer itself too: without
// it the tree came up in the report's place.

// "failed 13 Dec 2026 after 846 days · FR-1", the report's number opening it. `row` is a life row
// (life_data) or an item's fitment's `failed`; null when no report says it failed.
export function FailedLine({ row, positionId, capital = false }) {
  const report = row?.report;
  if (!report) return null;
  const lasted = lastedText(row);
  return (
    <>
      {capital ? "Failed" : "failed"} {fmtDate(row.on || row.failed_on)}{lasted && ` ${lasted}`}
      {" · "}<Link className="link" to={reportLink({ id: report.id, position_id: positionId })} state={{ treeDetail: positionId }}>{report.label}</Link>
    </>
  );
}

// A position's open failure reports, the newest few, each opening the report.
// `reports`: the position's open_failure_reports; `open`: how many there are in all.
export function OpenReports({ reports, open = 0, positionId }) {
  const rows = reports || [];
  if (!rows.length) return null;
  const more = open - rows.length;
  return (
    <ul className="fr-open">
      {rows.map((r) => (
        <li key={r.id}>
          <Link className="link" to={reportLink({ id: r.id, position_id: positionId })} state={{ treeDetail: positionId }}>{r.label} {r.title}</Link>
          <span className="text-muted sm"> · {r.to_look_at ? "Something to look at" : statusLabel(r.status)}</span>
        </li>
      ))}
      {more > 0 && <li className="text-muted sm">and {more} more, under History</li>}
    </ul>
  );
}
