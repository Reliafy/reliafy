import { test } from "node:test";
import assert from "node:assert/strict";
import { deleteReportText, issuedText, issueLine, issueName, sinceText } from "./reportIssues.js";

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

test("deleting a report says how many issues go with it", () => {
  assert.doesNotMatch(deleteReportText(0), /issue/);
  assert.match(deleteReportText(1), /^Its issue is deleted with it, and every link to the report or to that issue stops working\./);
  assert.match(deleteReportText(3), /^Its 3 issues are deleted with it, and every link to the report or to an issue stops working\./);
});
