import { test } from "node:test";
import assert from "node:assert/strict";
import { deleteBlocked, deleteReportText, issuedText, issueLine, issueName, keptText, savingText, searchReport, sinceText } from "./reportIssues.js";

const section = (name, how = "changed") => ({ what: "section", name, how });

test("an issue is named by its number, and dated as it was written", () => {
  assert.equal(issueName({ number: 2 }), "Issue 2");
  assert.equal(issueLine({ number: 2, date: "2026-12-23" }), "Issue 2 · 23 Dec 2026");
});

test("an issue says who made it, and that it isn't an approval", () => {
  assert.equal(issuedText("2026-12-23", "Ana"),
    "Issued 23 Dec 2026 by Ana. An issue keeps its own copy of the data, so later changes don't appear in it. It isn't an approval.");
  assert.match(issuedText("2026-12-23", null), /^Issued 23 Dec 2026\. An issue/);
});

test("nothing is said while a report reads as its last issue does", () => {
  assert.equal(sinceText(null), null); // no issue yet
  assert.equal(sinceText(undefined), null); // not read yet
  assert.equal(sinceText({ number: 1, changes: [] }), null);
});

test("what has changed since the last issue is named, in the page's order", () => {
  const since = sinceText({ number: 2, changes: [{ what: "introduction" }, section("Seals"), section("Motor", "added"), section("Fan", "removed"), { what: "order" }] });
  assert.equal(since.title, "Changed since issue 2");
  assert.equal(since.names, "Introduction, Seals, Motor (added), Fan (taken out), Order of the items");
  assert.equal(sinceText({ number: 1, changes: [{ what: "title" }, { what: "author" }, section("")] }).names, "Title, Author, An item");
});

test("a long list of changes is counted after the first four", () => {
  const since = sinceText({ number: 1, changes: ["A", "B", "C", "D", "E", "F"].map((n) => section(n)) });
  assert.equal(since.names, "A, B, C, D and 2 more");
});

test("before an item is deleted, the issues that keep it are named", () => {
  const issue = (number, title = "Fans", report_id = "r1") => ({ report_id, title, number });
  assert.equal(keptText([]), null);
  assert.equal(keptText([issue(1)]), "Issue 1 of “Fans” keeps its own copy of what it shows.");
  assert.equal(keptText([issue(2), issue(1)]), "Issues 1 and 2 of “Fans” keep their own copies of what they show.");
  assert.equal(keptText([issue(5), issue(3), issue(1)]), "Issues 1, 3 and 5 of “Fans” keep their own copies of what they show.");
  assert.match(keptText([4, 3, 2, 1].map((n) => issue(n))), /^4 issues of “Fans” keep/);
  assert.match(keptText([issue(1, "Fans"), issue(1, "Pumps", "r2")]), /^2 issues of 2 reports keep/);
});

test("saving a report says what it changes: the shared page, or nothing anybody was sent", () => {
  const one = { count: 1, number: 1, date: "2026-12-23" };
  const two = { count: 2, number: 3, date: "2026-12-23" };
  assert.equal(savingText({ dirty: true, links: 1, issues: null }), "Save your changes to update the shared page.");
  assert.equal(savingText({ dirty: true, links: 1, issues: one }), "Save your changes to update the shared page. Issue 1 (23 Dec 2026) doesn't change.");
  assert.equal(savingText({ dirty: true, links: 0, issues: one }), "Save your changes to update the report. Issue 1 (23 Dec 2026) doesn't change.");
  assert.equal(savingText({ dirty: true, links: 0, issues: two }),
    "Save your changes to update the report. Its issues don't change; the last is issue 3 (23 Dec 2026).");
  assert.equal(savingText({ dirty: true, links: 0, issues: undefined }), "Save your changes to update the report.");
  assert.equal(savingText({ dirty: false, links: 0, issues: null }), "Saved. Use Share above to make a link anyone can open.");
});

test("a report is found by the words it was sent under", () => {
  const found = (q) => (...text) => text.some((t) => String(t || "").toLowerCase().includes(q));
  const report = { id: "r1", title: "Fans, June", author: "Ana", issues: { count: 2, number: 2, date: "2026-12-23", named: [
    { number: 2, title: "Fans, June", note: "For the depot" }, { number: 1, title: "Fans, March", note: "Sent to the plant" }] } };
  assert.deepEqual(searchReport(report, found("june")), { shown: true, by: null }); // its own words: nothing to explain
  assert.deepEqual(searchReport(report, found("march")), { shown: true, by: "Issue 1: Fans, March · Sent to the plant" });
  assert.deepEqual(searchReport(report, found("depot")), { shown: true, by: "Issue 2: For the depot" });
  assert.deepEqual(searchReport(report, found("april")), { shown: false, by: null });
  assert.equal(searchReport({ title: "New" }, found("march")).shown, false); // never issued
});

test("an issue that can't be deleted says why", () => {
  assert.equal(deleteBlocked(null), undefined);
  assert.match(deleteBlocked("team_frozen"), /^The team owner's Pro plan has ended.*can be deleted once it's renewed\.$/);
  assert.match(deleteBlocked("member_pro_required"), /needs a Pro plan of your own/);
});

test("deleting a report says how many issues go with it", () => {
  assert.doesNotMatch(deleteReportText(0), /issue/);
  assert.match(deleteReportText(1), /^Its issue is deleted with it, and every link to the report or to that issue stops working\./);
  assert.match(deleteReportText(3), /^Its 3 issues are deleted with it, and every link to the report or to an issue stops working\./);
});
