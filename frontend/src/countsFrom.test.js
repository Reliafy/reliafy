import test from "node:test";
import assert from "node:assert/strict";
import { addTo, countsExample, countsOfTiming, planDateAfter, planOf, planOfMeter, planPreview, timingOfCounts } from "./countsFrom.js";

const TODAY = "2026-12-23";
const YEARLY = { every: "12", unit: "months", today: TODAY, plan: { date: "2027-01-02", first: true, due: "2027-01-02" } };

test("the example uses the task's own dates, done a little early", () => {
  assert.equal(countsExample({ ...YEARLY, value: "done" }), "Done 31 Dec: next 31 Dec 2027.");
  assert.equal(countsExample({ ...YEARLY, value: "plan" }), "Done 31 Dec: next 2 Jan 2028.");
});

test("a task required by law says how long after it was done the plan's next one is", () => {
  assert.equal(countsExample({ ...YEARLY, value: "plan", law: true }), "Done 31 Dec: next 2 Jan 2028, 12 months and 2 days after it was done.");
  assert.equal(countsExample({ ...YEARLY, value: "done", law: true }), "Done 31 Dec: next 31 Dec 2027.");
  assert.equal(countsExample({ value: "plan", every: "30", unit: "days", today: TODAY, law: true, plan: { date: "2026-12-30", first: true, due: "2026-12-30" } }),
    "Done 28 Dec: next 29 Jan 2027, 32 days after it was done.");
});

test("one that's late is done today, and the plan's next is the first after today", () => {
  const late = { every: "1", unit: "months", today: TODAY, plan: { date: "2026-09-10", first: false, due: "2026-11-10" } };
  assert.equal(countsExample({ ...late, value: "done" }), "Done 23 Dec: next 23 Jan 2027.");
  assert.equal(countsExample({ ...late, value: "plan" }), "Done 23 Dec: next 10 Jan 2027.");
});

test("by use, at a reading", () => {
  const used = { every: "100", unit: "hours", today: TODAY, plan: { date: "2026-12-01", reading: 5200, due_reading: 5300 } };
  assert.equal(countsExample({ ...used, value: "done" }), "Done at 5,295 h: next at 5,395 h.");
  assert.equal(countsExample({ ...used, value: "plan" }), "Done at 5,295 h: next at 5,400 h.");
  assert.equal(countsExample({ ...used, value: "plan", law: true }), "Done at 5,295 h: next at 5,400 h, 105 h after it was done.");
  assert.equal(countsExample({ ...used, plan: null, value: "plan" }), "Due at 100 h and done at 95 h: next at 200 h.");
});

test("a new task counts from today, or from its first due date", () => {
  const fresh = { every: "12", unit: "months", today: TODAY };
  assert.equal(countsExample({ ...fresh, value: "done" }), "Done 21 Dec 2027: next 21 Dec 2028.");
  assert.equal(countsExample({ ...fresh, value: "plan", firstDue: "2027-10-01" }), "Done 29 Sep 2027: next 1 Oct 2028.");
  assert.equal(countsExample({ ...fresh, value: "plan", every: "" }), "");
});

test("a package's dates as the server gives them (every Saturday)", () => {
  const weekly = { every: 1, unit: "weeks", today: TODAY, planned: ["2026-12-26", "2027-01-02"] };
  assert.equal(countsExample({ ...weekly, value: "plan" }), "Done 25 Dec: next 2 Jan 2027.");
  assert.equal(countsExample({ ...weekly, value: "done" }), "Done 25 Dec: next 1 Jan 2027.");
});

test("a month's end doesn't drift, and a leap day comes back", () => {
  assert.equal(addTo("2027-01-31", 1, "months"), "2027-02-28");
  assert.equal(planDateAfter("2027-01-31", 1, "months", "2027-02-28"), "2027-03-31");
  assert.equal(planDateAfter("2024-02-29", 1, "years", "2027-02-28"), "2028-02-29");
  assert.equal(countsExample({ value: "plan", every: "1", unit: "months", today: "2027-02-01",
    plan: { date: "2027-01-31", first: true, due: "2027-02-28" } }), "Done 26 Feb: next 31 Mar 2027.");
});

test("a package keeps the choice as its timing", () => {
  assert.equal(countsOfTiming("fixed"), "plan");
  assert.equal(countsOfTiming("from_last_visit"), "done");
  assert.equal(timingOfCounts("plan"), "fixed");
  assert.equal(timingOfCounts("done"), "from_last_visit");
});

test("a saved task's own dates: the plan's, or the one it has now", () => {
  const task = { unit: "months", last_done: "2026-01-31", limits: [{ next_due: "2026-02-28" }], counts_from: { value: "done" } };
  assert.deepEqual(planOf(task), { date: "2026-01-31", first: false, reading: null, due: "2026-02-28", due_reading: null });
  assert.equal(countsExample({ value: "plan", every: "1", unit: "months", today: "2026-02-01", plan: planOf(task) }), "Done 26 Feb: next 31 Mar 2026.");
  assert.equal(planOf({ ...task, first_due: "2026-03-10" }).date, "2026-03-10");
  assert.equal(planOf({ ...task, counts_from: { value: "plan", plan: { date: "2025-12-31", first: true, reading: null } } }).date, "2025-12-31");
  assert.equal(planOf({ unit: "hours", limits: [{ next_due: "2026-03-01", due_at_reading: 300 }], counts_from: {} }).due_reading, 300);
  assert.equal(planOf(null), null);
  // Its interval changed: the date it has no longer stands, and one never done counts from when it was made.
  assert.deepEqual(planOf(task, false), { date: "2026-01-31", first: false, reading: null, due: null, due_reading: null });
  const never = { unit: "weeks", interval: 2, limits: [{ next_due: "2027-01-06" }], counts_from: { value: "done" } };
  assert.deepEqual(planOf(never), { date: "2027-01-06", first: true, reading: null, due: "2027-01-06", due_reading: null });
  assert.deepEqual(planOf(never, false), { date: "2026-12-23", first: false, reading: null, due: null, due_reading: null });
  assert.equal(countsExample({ value: "plan", every: "4", unit: "weeks", today: TODAY, plan: planOf(never, false) }), "Done 18 Jan 2027: next 17 Feb 2027.");
});

test("the dates under How often go on from the plan's own", () => {
  const plan = { date: "2026-01-31", first: false, due: "2026-02-28" };
  assert.deepEqual(planPreview(plan, { today: "2026-02-01" }), { from: "2026-02-28", after: false, anchor: "2026-01-31", fixed: true });
  assert.equal(planPreview(plan, { today: "2026-03-05" }).from, "2026-03-05");
  assert.deepEqual(planPreview({ ...plan, due: null }, { today: "2026-02-01", lastDone: "2026-01-31" }),
    { from: "2026-01-31", after: true, anchor: "2026-01-31", fixed: true });
});

test("a package by its hour meter: the next of its readings to come", () => {
  const meter = { anchor_reading: 1000, reading: { value: 1120, on: "2026-12-20" } };
  assert.deepEqual(planOfMeter(meter, 50), { reading: 1000, due_reading: 1150 });
  assert.equal(planOfMeter({ anchor_reading: 1000 }, 50).due_reading, 1050);
  assert.equal(planOfMeter({}, 50), null);
  assert.equal(countsExample({ value: "plan", every: 50, unit: "hours", today: TODAY, plan: planOfMeter(meter, 50) }), "Done at 1,147 h: next at 1,200 h.");
});
