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

// Before an item is deleted: the issues that show it or rest on it stay whole. `issues`: [{report_id, title,
// number}], newest first; null for none.
export function keptText(issues) {
  if (!issues.length) return null;
  const reports = new Set(issues.map((i) => i.report_id)).size;
  const own = issues.length === 1 ? "keeps its own copy of what it shows." : "keep their own copies of what they show.";
  if (reports > 1) return `${issues.length} issues of ${reports} reports ${own}`;
  const of = `of “${issues[0].title || "Untitled report"}”`;
  if (issues.length === 1) return `Issue ${issues[0].number} ${of} ${own}`;
  const numbers = issues.map((i) => i.number).sort((a, b) => a - b);
  return issues.length > 3 ? `${issues.length} issues ${of} ${own}`
    : `Issues ${numbers.slice(0, -1).join(", ")} and ${numbers.at(-1)} ${of} ${own}`;
}

// Under a report being edited: what saving changes, and what it doesn't. `links`: how many open the live report
// (null while that's read); `issues`: the list's own {count, number, date}, or null.
export function savingText({ dirty, links, issues }) {
  const last = issues && `issue ${issues.number} (${formatDate(issues.date)})`;
  const stay = !issues ? "" : issues.count === 1 ? ` ${last.replace(/^i/, "I")} doesn't change.` : ` Its issues don't change; the last is ${last}.`;
  if (!dirty) return `Saved. Use Share above to make a link anyone can open.${stay}`;
  return `Save your changes to update the ${links ? "shared page" : "report"}.${stay}`;
}

// Whether a search finds a report, by its own words or an issue's title and note: a report called "June" now is still
// found by "March". `found(...text)` is the list's match; `by` names the issue when only that has the words.
export function searchReport(report, found) {
  if (found(report.title, report.author, report.id)) return { shown: true, by: null };
  const hit = (report.issues?.named || []).find((i) => found(i.title, i.note));
  if (!hit) return { shown: false, by: null };
  return { shown: true, by: `${issueName(hit)}: ${[hit.title !== report.title && hit.title, hit.note].filter(Boolean).join(" · ")}` };
}

// Why an issue can't be deleted here (the server's code for it), under a greyed Delete; undefined when it can.
export function deleteBlocked(code) {
  if (!code) return undefined;
  return code === "team_frozen"
    ? "The team owner's Pro plan has ended, so this team is read-only. Its issues can be deleted once it's renewed."
    : "Deleting in a team needs a Pro plan of your own.";
}

// The question before a report is deleted: its issues go with it, and so does every link to it or them.
export function deleteReportText(count) {
  if (!count) return "Its links stop working too. You can't undo this.";
  return `Its ${count === 1 ? "issue is" : `${count} issues are`} deleted with it, and every link to the report or to `
    + `${count === 1 ? "that issue" : "an issue"} stops working. You can't undo this.`;
}
