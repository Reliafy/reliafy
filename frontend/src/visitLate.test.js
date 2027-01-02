import { test } from "node:test";
import assert from "node:assert/strict";
import { lateBy, lateVisit, missedText, owedOf, stillToDoText } from "./visitLate.js";

test("lateBy: in hours where the hour meter decides it, else in days", () => {
  assert.equal(lateBy({ days_late: 1, by_meter: { over: 10 } }), "10 h");
  assert.equal(lateBy({ days_late: 1, by_meter: { over: 1234.5 } }), "1,234.5 h");
  assert.equal(lateBy({ days_late: 1, by_meter: null }), "1 day");
  assert.equal(lateBy({ days_late: 13 }), "13 days");
  assert.equal(lateBy({ days_late: 0, by_meter: { over: 0 } }), "");
  assert.equal(lateBy(null), "");
});

test("lateVisit: the open work order's, else the visit still to do", () => {
  const owed = { late: true, days_late: 13 };
  assert.equal(lateVisit({ open_work_order: { late: false }, owed_visit: owed }), null);
  assert.equal(lateVisit({ open_work_order: null, owed_visit: owed }), owed);
  assert.equal(lateVisit({ owed_visit: { late: false } }), null);
  assert.equal(lateVisit(null), null);
});

test("missedText: only when more than one visit has passed", () => {
  assert.equal(missedText({ late: true, visits_missed: 3 }), "3 visits missed");
  assert.equal(missedText({ late: true, visits_missed: 1 }), "");
  assert.equal(missedText({ late: false, visits_missed: 3 }), "");
  assert.equal(missedText(null), "");
});

test("a task and a package's group say the visit still to do", () => {
  const visit = { visit_on: "2026-09-10", late: true, days_late: 66, visits_missed: 3 };
  const later = { visit_on: "2026-11-10", late: true, days_late: 5, visits_missed: 1 };
  assert.equal(owedOf([{ package: { owed_visit: later } }, { package: { owed_visit: visit } }, { package: {} }, {}]), visit);
  assert.equal(owedOf([{ package: {} }]), null);
  assert.equal(stillToDoText({ package: { owed_visit: visit } }),
    "Its package's visit of 10 Sep 2026 is still to do: 66 days late, 3 visits missed.");
  assert.equal(stillToDoText({ package: { owed_visit: { visit_on: "2026-09-10", late: false } } }),
    "Its package's visit of 10 Sep 2026 is still to do.");
  assert.equal(stillToDoText({ package: { owed_visit: visit }, left_off: { visit_on: "2026-09-10" } }), "");
  assert.equal(stillToDoText({ package: {} }), "");
});
