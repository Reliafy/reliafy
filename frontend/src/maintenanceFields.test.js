// Run with: node --test src/
// Reliafy Maintenance's structured fields: rough dates shown honestly, ranges of
// days, safe document links, costs.
import { test } from "node:test";
import assert from "node:assert/strict";
import {
  costText, costValue, datedText, daysText, daysTitle, documentFileProblem, fileSizeText, lastedText, lifeOutcomeText, moneyText, roughDateInput,
  roughDateValue, safeHref,
} from "./maintenanceFields.js";

test("a rough date is shown as it's known, never as a made-up day", () => {
  assert.equal(datedText("2022-01-01", "year"), "2022");
  assert.equal(datedText("2022-03-01", "month"), "Mar 2022");
  assert.equal(datedText("2026-12-01", "unknown"), "Unknown (by 1 Dec 2026)");
  assert.equal(datedText("2022-03-20", "estimated"), "~Mar 2022");
  assert.equal(datedText("2022-03-05", "exact"), "5 Mar 2022");
  assert.equal(datedText("2022-03-05", undefined, (d) => `day ${d}`), "day 2022-03-05");
  assert.equal(datedText(null, "year"), "—");
});

test("a rough-date input sends a year, a month or a day", () => {
  assert.equal(roughDateValue("2022", "year"), "2022");
  assert.equal(roughDateValue("2022-03", "month"), "2022-03");
  assert.equal(roughDateValue("2022-03-15", "month"), "2022-03");
  assert.equal(roughDateValue("2022-03-15", "estimated"), "2022-03-15");
  assert.equal(roughDateValue("  ", "exact"), "");
  assert.equal(roughDateInput("2022-01-01", "year"), "2022");
  assert.equal(roughDateInput("2022-03-01", "month"), "2022-03");
  assert.equal(roughDateInput("2022-03-15", "exact"), "2022-03-15");
});

test("a life with rough dates is a range of days", () => {
  assert.equal(daysText({ x: 623, xl: 426, xr: 820 }), "426–820");
  assert.equal(daysText({ x: 438 }), "438");
  assert.equal(daysText({ x: 10, xl: 10, xr: 10 }), "10");
});

test("only web links become links", () => {
  assert.equal(safeHref("https://example.com/manual.pdf"), "https://example.com/manual.pdf");
  assert.equal(safeHref("HTTP://example.com/a"), "http://example.com/a");
  for (const bad of ["javascript:alert(1)", " javascript:alert(1)", "data:text/html,x", "//example.com", "ftp://x/y",
    "example.com", "", null, "https://"]) {
    assert.equal(safeHref(bad), null, String(bad));
  }
});

test("costs read with their currency, source and date", () => {
  const cost = { amount: 1150.5, currency: "AUD", source: "supplier quote", as_of: "2026-09-01" };
  assert.match(moneyText(cost), /^AUD 1,150\.5$/);
  assert.match(costText(cost), /^AUD 1,150\.5 \(supplier quote, as of 1 Sep 2026\)$/);
  assert.equal(costText(null), "—");
  assert.equal(costValue({ amount: "" }), null);
  assert.deepEqual(costValue({ amount: "800", currency: "AUD" }), { amount: 800, currency: "AUD", source: "", as_of: null });
});

test("only a PDF within 20 MB is sent, and the reason says what to do", () => {
  assert.equal(documentFileProblem({ name: "manual.pdf", type: "application/pdf", size: 2048 }), null);
  assert.equal(documentFileProblem({ name: "MANUAL.PDF", type: "", size: 2048 }), null);
  assert.match(documentFileProblem({ name: "photo.jpg", type: "image/jpeg", size: 10 }), /Only PDF files/);
  assert.match(documentFileProblem({ name: "a.pdf", type: "application/pdf", size: 0 }), /empty/);
  assert.match(documentFileProblem({ name: "a.pdf", type: "application/pdf", size: 21 * 1048576 }),
    /21.0 MB; the most is 20 MB/);
  assert.match(documentFileProblem(null), /Choose a PDF/);
});

test("file sizes read plainly", () => {
  assert.equal(fileSizeText(300), "1 KB");
  assert.equal(fileSizeText(820 * 1024), "820 KB");
  assert.equal(fileSizeText(3.4 * 1048576), "3.4 MB");
  assert.equal(fileSizeText(undefined), "");
});

test("a life row says how its failure is known: a check that found it failed, or a report", () => {
  const found = { status: "failed", x: 11, c: 2, xl: 0, xr: 22, found_failed: { on: "2026-11-12", last_good: "2026-10-21" } };
  assert.equal(lifeOutcomeText(found), "found failed 2026-11-12: failed after the good check of 2026-10-21");
  assert.equal(daysText(found), "0–22");
  assert.match(daysTitle(found), /between the last good check and the finding/);
  assert.equal(lifeOutcomeText({ status: "failed", found_failed: { on: "2026-11-12", last_good: null } }),
    "found failed 2026-11-12: failed some time since it went in");
  assert.equal(lifeOutcomeText({ status: "failed", failed_on: "2026-11-09", report: { label: "FR-16" } }), "failed 2026-11-09");
  assert.equal(lifeOutcomeText({ status: "still fitted" }), "still fitted");
  assert.equal(daysTitle({ x: 4 }), undefined);
});

test("a life counted by use says what its range means", async () => {
  const { usageLifeTitle } = await import("./maintenanceFields.js");
  assert.match(usageLifeTitle({ x: 136.5, c: 2, xl: 109.2, xr: 163.8 }), /between two counter readings/);
  assert.match(usageLifeTitle({ x: 80, c: 1 }), /surely had/);
  assert.equal(usageLifeTitle({ x: 80, c: 0 }), undefined);
});

test("lastedText: how long an item had been fitted when it failed", () => {
  assert.equal(lastedText({ x: 846, c: 0 }), "after 846 days (2.3 years)");
  assert.equal(lastedText({ x: 400 }), "after 400 days");
  assert.equal(lastedText({ x: 1 }), "after 1 day");
  assert.equal(lastedText({ x: 1845, xl: 1830, xr: 1860, from_precision: "month" }), "after 1,830 to 1,860 days");
  assert.equal(lastedText({ x: 846, from_precision: "unknown" }), "after at least 846 days");
  assert.equal(lastedText(null), "");
});
