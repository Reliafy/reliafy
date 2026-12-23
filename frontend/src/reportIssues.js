// The words about a report's issues (numbered copies of its page that never change), in one place for the
// report's own page, its Share box, the Reports lists and the page a reader opens.

import { formatDate } from "./dates.js";

export const issueName = (issue) => `Issue ${issue.number}`;

// "Issue 2 · 23 Dec 2026": a report's last issue, in the list of reports.
export const issueLine = (issue) => `${issueName(issue)} · ${formatDate(issue.date)}`;

// Under an issue's name in the app: when and by whom it was made, and what it is. Whoever pressed Issue
// hasn't approved anything, so it says so.
export const issuedText = (date, by) => `Issued ${formatDate(date)}${by ? ` by ${by}` : ""}. An issue keeps its own copy of the data, `
  + "so later changes don't appear in it. It isn't an approval.";

// What differs from the last issue, one line a change, in the order the page shows them.
const HOW = { changed: "", added: "added", removed: "taken out" };
const PART = { title: "Title", author: "Author", introduction: "Introduction", order: "Order of the items" };
export function changeText(change) {
  if (change.what !== "section") return PART[change.what] || change.what;
  const how = HOW[change.how];
  return `${change.name || "An item"}${how ? ` (${how})` : ""}`;
}

// "Changed since issue 2: Introduction, Booster pump seals", or null when nothing has (or there's no issue).
const NAMED = 4; // more than this and the rest are counted
export function sinceText(changed) {
  if (!changed?.changes?.length) return null;
  const all = changed.changes.map(changeText);
  const shown = all.length > NAMED + 1 ? all.slice(0, NAMED) : all;
  const more = all.length - shown.length;
  return { title: `Changed since issue ${changed.number}`, names: shown.join(", ") + (more ? ` and ${more} more` : "") };
}

// The question before a report is deleted: its issues go with it, and so does every link to it or them.
export function deleteReportText(count) {
  if (!count) return "Its links stop working too. You can't undo this.";
  return `Its ${count === 1 ? "issue is" : `${count} issues are`} deleted with it, and every link to the report or to `
    + `${count === 1 ? "that issue" : "an issue"} stops working. You can't undo this.`;
}
