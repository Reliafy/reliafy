import test from "node:test";
import assert from "node:assert/strict";
import { dueText, lastWorkCost, lastWorkDone, madeTask, startBody, startWhy, takesStart } from "./taskStart.js";

test("dueText says the first due date set for a task, else the next due date", () => {
  assert.equal(dueText({ first_due: "2027-10-01", next_due: "2027-10-01" }), "first due 1 Oct 2027");
  assert.equal(dueText({ next_due: "2027-11-09" }), "next due 9 Nov 2027");
  assert.equal(dueText({ next_due: "2027-11-09", next: { on: null, counted: "2027-11-09" } }), "next due 9 Nov 2027, counted from the day it was added");
  // By use, with one reading and no duty: what the date assumes.
  assert.equal(dueText({ next_due: "2027-04-22", limits: [{ next_due: "2027-04-22", basis: { kind: "continuous" } }] }),
    "next due 22 Apr 2027, if it runs 24 hours a day: no duty is set");
  assert.equal(dueText({ next_due: "2027-04-22", limits: [{ next_due: "2027-04-22", basis: { kind: "plan" } }] }), "next due 22 Apr 2027");
  const late = { next_due: "2026-08-06", overdue: true, next: { on: "2026-08-06", basis: "12 months after the item there was fitted" } };
  assert.equal(dueText(late), "next due 6 Aug 2026 (overdue), 12 months after the item there was fitted");
  assert.equal(dueText(late, { plan: true }), "next planned 6 Aug 2026, 12 months after the item there was fitted");
  assert.equal(dueText({ next_due: null }), "");
  assert.equal(dueText(null), "");
});

test("the last work order that did a task says when, and what the whole of it came to", () => {
  const work = { work_order: { id: "w1", number: 1 }, on: "2026-02-06", problem: true, tasks: 2, hours: 2, cost: 200 };
  assert.equal(lastWorkDone(work), "did it on 6 Feb 2026 and found a problem.");
  assert.equal(lastWorkDone({ ...work, problem: false }), "did it on 6 Feb 2026.");
  assert.match(lastWorkCost(work), /^The visit took 2 h and cost \S*200 for its 2 tasks\.$/);
  assert.match(lastWorkCost({ ...work, tasks: 1, hours: null }), /^It cost \S*200\.$/);
  assert.equal(lastWorkCost({ ...work, tasks: 1, hours: 1.25, cost: null }), "It took 1.3 h.");
  assert.equal(lastWorkCost({ ...work, hours: null, cost: null }), "");
  // Hours at a rate this person isn't shown.
  assert.match(lastWorkCost({ ...work, private_rates: 1 }), /cost \S*200 for its 2 tasks, without its hours at a private rate\.$/);
  assert.equal(lastWorkCost({ ...work, tasks: 1, hours: 1, cost: null, private_rates: 1 }), "It took 1 h.");
});

test("only a calendar task takes a start date", () => {
  assert.ok(takesStart({ unit: "months" }));
  assert.ok(takesStart({ unit: "hours", also_unit: "months" }));
  assert.ok(!takesStart({ unit: "hours" }));
  assert.ok(!takesStart(null));
});

test("startWhy accepts a date or nothing", () => {
  assert.equal(startWhy(""), "");
  assert.equal(startWhy("2027-10-01"), "");
  assert.match(startWhy("October"), /Enter a date/);
});

test("startBody sets or clears the start", () => {
  assert.deepEqual(startBody("2027-10-01"), { start: "2027-10-01" });
  assert.deepEqual(startBody(""), { start: null });
});

test("madeTask finds the task a save made, by name when several are new", () => {
  const after = { tasks: [{ id: "a", name: "Old" }, { id: "b", name: "Raise the dose" }, { id: "c", name: "Other" }] };
  assert.equal(madeTask(["a"], after, "raise the dose").id, "b");
  assert.equal(madeTask(["a", "b"], after, "nope").id, "c");
  assert.equal(madeTask(["a", "b", "c"], after, "x"), null);
  assert.equal(madeTask([], { decision: { tasks: [{ id: "d", name: "D" }] } }, "D").id, "d");
});
