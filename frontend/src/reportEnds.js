// How a failure report ends: closed, no fault found or rejected, in words that tell them apart, and what's
// still open before it can close. Pure functions (no React), tested in reportEnds.test.js.

import { closeBlock } from "./failureReports.js";
import { formatCount } from "./format.js";

export const ENDS = { closed: "closed", noFault: "no_fault_found", rejected: "rejected" };

// The three ends as tiles. A report of something only to look at closes with what was found: nothing failed.
export function endOptions(report) {
  return [
    report?.to_look_at
      ? { value: ENDS.closed, title: "Nothing failed, close it", body: "Somebody looked, and it's dealt with. It never counts as a failure." }
      : { value: ENDS.closed, title: "Close it", body: "It failed and it's dealt with: fixed, and checked that the fix worked." },
    { value: ENDS.noFault, title: "No fault found", body: "An item was taken off and tested, and nothing was wrong with it. It counts as a removal, not a failure." },
    { value: ENDS.rejected, title: "Reject it", body: "It shouldn't be a report: nothing failed and nothing came off, or it repeats another report." },
  ];
}

// What stands in the way of closing it, a line each: the server's reasons (its check stays on the list until one
// says it worked, whatever else is finished), else our own. [] when nothing does.
export function stillOpen(report) {
  const given = report?.can?.reasons;
  if (!report || report.can?.close) return [];
  return Array.isArray(given) && given.length ? given : [closeBlock(report)].filter(Boolean);
}

// The same in a few words, for the card's heading while it's folded: "Still open: 2 actions and the check".
export function closeSummary(report) {
  if (!report || report.can?.close || !stillOpen(report).length) return "Ready to close";
  const n = (report.actions || []).filter((a) => a.status === "open").length;
  const parts = [
    n > 0 && `${formatCount(n)} ${n === 1 ? "action" : "actions"}`,
    !report.to_look_at && report.verification?.result !== "worked" && "a check that it worked",
  ].filter(Boolean);
  return parts.length ? `Still open: ${parts.join(" and ")}` : "Not yet";
}

// Whether Close can be pressed: nothing in the way, or only the check and it's said why; something only to look
// at needs what was found.
export function closeReady(report, note = "", why = "") {
  if (!report) return false;
  if (report.to_look_at && !note.trim()) return false;
  return !!report.can?.close || (!!report.can?.without_check && !!why.trim());
}

// Why it was closed without a check that worked, for its sign-off line ("" when it wasn't).
export const withoutCheckText = (closed) =>
  (closed?.without_check ? `closed without a check that worked: ${closed.without_check}` : "");
