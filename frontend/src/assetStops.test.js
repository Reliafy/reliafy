import assert from "node:assert/strict";
import test from "node:test";
import { downtimeStats, lengthText, recordedOn, stopBody, stopForm, stopProblem, stopsSummary, whenText } from "./assetStops.js";

const TIMED = {
  id: "s1", position: { id: "p1", name: "Pump" }, started: "2026-11-02T03:20:00Z", ended: "2026-11-02T08:00:00Z",
  started_local: "2026-11-02T13:20", ended_local: "2026-11-02T18:00", day: null, going: false, hours: 4.67, counted_hours: 4.67,
  planned: false, note: "Seal", work_order: { id: "w1", number: 3, title: "Fix" }, report: null,
};

test("when a stop was, in words", () => {
  assert.equal(whenText(TIMED), "2 Nov 2026 13:20 to 18:00");
  assert.equal(whenText({ ...TIMED, ended_local: "2026-11-03T08:00" }), "2 Nov 2026 13:20 to 3 Nov 2026 08:00");
  assert.equal(whenText({ ...TIMED, ended_local: null, going: true }), "Since 2 Nov 2026 13:20, still stopped");
  assert.equal(whenText({ started: null, day: "2026-11-02", hours: 3 }), "On 2 Nov 2026");
});

test("how long, and what of it counts", () => {
  assert.equal(lengthText(TIMED), "4.67 h, not planned");
  assert.equal(lengthText({ hours: 3, counted_hours: 3, planned: true, going: true }), "3 h so far, planned");
  assert.match(lengthText({ hours: 10, counted_hours: 4, planned: false }), /4 h counted: the rest was while it was out of service/);
  assert.match(lengthText({ hours: 10, counted_hours: 0, planned: false }), /not counted: it was out of service/);
  assert.equal(stopsSummary([]), "None recorded");
  assert.equal(stopsSummary([TIMED]), "4.67 h, not planned");
  assert.equal(stopsSummary([TIMED, TIMED]), "2 stops");
});

test("a stop recorded elsewhere says where; on its own page it doesn't", () => {
  assert.equal(recordedOn(TIMED, { work_order_id: "w1" }), null);
  assert.equal(recordedOn(TIMED, { report_id: "r1" }).number, 3);
  assert.equal(recordedOn({ ...TIMED, work_order: null, report: { id: "r1", label: "FR-1" } }, { work_order_id: "w1" }).label, "FR-1");
});

test("a new stop starts from the job: what it's on, planned or not by its kind", () => {
  const starts = { position_id: "p1", planned: true, above: [{ id: "p1", name: "Pump" }, { id: "p0", name: "Set" }] };
  const f = stopForm(null, starts, "2026-11-21");
  assert.deepEqual([f.position_id, f.planned, f.on, f.how], ["p1", "yes", "2026-11-21", "times"]);
  assert.equal(stopProblem(f), "Give the day and time it stopped.");
  // A visit of several assets: which one is asked.
  assert.match(stopProblem(stopForm(null, { position_id: null, above: starts.above }, "2026-11-21")), /what stopped/);
});

test("what's sent: from and to, or the hours, never both", () => {
  const f = { ...stopForm(null, { position_id: "p1", above: [] }, "2026-11-21"), started: "2026-11-02T13:20", hours: "3" };
  assert.deepEqual(stopBody(f, { work_order_id: "w1" }), {
    work_order_id: "w1", position_id: "p1", started: "2026-11-02T13:20", ended: null, planned: false, note: "" });
  assert.deepEqual(stopBody({ ...f, how: "hours" }), { position_id: "p1", hours: 3, on: "2026-11-21", planned: false, note: "" });
  assert.match(stopProblem({ ...f, ended: "2026-11-02T13:20" }), /check the two times/);
  assert.match(stopProblem({ ...f, how: "hours", hours: "0" }), /how many hours/);
  const edited = stopForm(TIMED, null, "2026-11-21");
  assert.equal(stopProblem(edited), "");
  assert.equal(stopBody(edited).ended, "2026-11-02T18:00");
});

test("the period's hours as tiles", () => {
  assert.deepEqual(downtimeStats({ unplanned_hours: 1234.56, planned_hours: 0, total_hours: 1234.56 }).map((s) => s.value), ["1,234.56 h", "0 h", "1,234.56 h"]);
});
