import { test } from "node:test";
import assert from "node:assert/strict";
import { themedLayout } from "./plotTheme.js";
import { periodAxis, periodLabels, periodRange, periodStart, periodStep, shortYear } from "./fleetPeriods.js";

test("a forecast from 1 Jul 2027 names its months, quarters and years", () => {
  assert.deepEqual(periodStep("months"), { months: 1 });
  assert.equal(periodStep("cycles"), null);
  assert.equal(periodRange("2027-07-01", "months", 1, 12), "Jul 2027 – Jun 2028");
  assert.equal(periodRange("2027-07-01", "months", 1, 3), "Jul 2027 – Sep 2027");
  assert.equal(periodRange("2027-07-01", "months", 2), "Aug 2027");
  assert.equal(periodRange("2027-07-01", "years", 1), "Jul 2027 – Jun 2028");
  assert.deepEqual(periodLabels("2027-07-01", "months", 3), ["Jul 2027", "Aug 2027", "Sep 2027"]);
  assert.deepEqual(periodLabels("2027-07-01", "quarters", 2), ["Jul 2027 – Sep 2027", "Oct 2027 – Dec 2027"]);
});

test("a start mid-month counts from that day", () => {
  assert.equal(periodRange("2026-12-06", "months", 1, 12), "6 Dec 2026 – 5 Dec 2027");
  assert.equal(periodRange("2026-12-06", "weeks", 1), "6 Dec – 12 Dec 2026");
  assert.deepEqual(periodLabels("2026-12-06", "months", 2), ["6 Dec 2026", "6 Jan 2027"]);
  // 31 Jan steps to the last day of a shorter month.
  assert.equal(periodStart("2027-01-31", "months", 1).toISOString().slice(0, 10), "2027-02-28");
});

test("no dates for a period with no calendar length or no start", () => {
  assert.equal(periodRange("2027-07-01", "cycles", 1, 3), null);
  assert.equal(periodLabels(null, "months", 3), null);
});

test("the horizon and the years say when they are", async () => {
  const { horizonWords, yearDetail } = await import("./fleetPeriods.js");
  const f = { periods: 12, period_label: "months", start_date: "2027-07-01" };
  assert.equal(horizonWords(f, "2026-12-06"), "12 months from 1 Jul 2027");
  assert.equal(horizonWords({ ...f, start_date: "2026-12-06" }, "2026-12-06"), "next 12 months");
  assert.equal(yearDetail(f, { from_period: 1, to_period: 12, complete: true }), "Jul 2027 – Jun 2028");
  assert.equal(yearDetail({ ...f, period_label: "cycles" }, { from_period: 1, to_period: 12, complete: false }), "cycles 1–12, part year");
});

test("the Period box takes a word, never a date", async () => {
  const { periodLabelError } = await import("./fleetPeriods.js");
  assert.equal(periodLabelError("quarters"), null);
  assert.equal(periodLabelError("quar"), null); // typing passes through
  assert.equal(periodLabelError("operating hours"), null);
  assert.match(periodLabelError("6 Dec 2026"), /not a date/);
  assert.match(periodLabelError("2026-12-06"), /not a date/);
  assert.match(periodLabelError(""), /Type a period/);
});

test("every period has its own label, so no two share a bar (#1180)", () => {
  // 8 quarters from 12 Dec 2026: 12 Jun and 12 Sep come twice (2027 and 2028). Before, the
  // second of each had no year, so the category axis drew 6 bars for 8 quarters.
  const q = periodLabels("2026-12-12", "quarters", 8);
  assert.deepEqual(q, ["12 Dec 2026", "12 Mar 2027", "12 Jun", "12 Sep", "12 Dec 2027",
    "12 Mar 2028", "12 Jun 2028", "12 Sep 2028"]);
  assert.equal(new Set(q).size, 8);
  // 24 months from the 12th: 24 labels, 24 bars.
  assert.equal(new Set(periodLabels("2026-12-12", "months", 24)).size, 24);
  assert.equal(new Set(periodLabels("2026-12-12", "weeks", 110)).size, 110);
});

test("the months' axis names about a dozen of them, and four on a phone", () => {
  const months = periodLabels("2026-12-22", "months", 12);
  assert.deepEqual(periodAxis(months, "Months").tickvals, months);
  assert.equal(periodAxis(periodLabels("2026-12-22", "months", 60), "Months").tickvals.length, 12);
  const phone = themedLayout({ xaxis: periodAxis(months, "Months") }, { narrow: true });
  assert.deepEqual(phone.xaxis.tickvals, [months[0], months[3], months[6], months[9]]);
  assert.deepEqual(phone.xaxis.ticktext, ["22 Dec<br>2026", "22 Mar", "22 Jun", "22 Sep"]);
});

test("whole years and quarters are short on the axis, their months in its title", () => {
  const axis = (start, period, n) => periodAxis(periodLabels(start, period, n), "Years");
  const financial = axis("2027-07-01", "years", 10);
  assert.deepEqual(financial.ticktext.slice(0, 3), ["2027–28", "2028–29", "2029–30"]);
  assert.equal(financial.title.text, "Years, Jul to Jun");
  assert.equal(financial.tickvals[0], "Jul 2027 – Jun 2028"); // the bars keep their full names
  const calendar = axis("2027-01-01", "years", 2);
  assert.deepEqual([calendar.ticktext, calendar.title.text], [["2027", "2028"], "Years"]);
  assert.deepEqual(axis("2027-08-01", "quarters", 2).ticktext, ["Aug–Oct<br>2027", "Nov 2027 –<br>Jan 2028"]);
  assert.deepEqual(shortYear("Jul 2027 – Jun 2028"), { name: "2027–28", months: "Jul to Jun" });
  assert.deepEqual(shortYear("Jan 2027 – Dec 2027"), { name: "2027", months: null });
  assert.equal(shortYear("6 Dec 2026 – 5 Dec 2027"), null);
  assert.equal(shortYear("Jul 2027 – Sep 2027"), null);
});
