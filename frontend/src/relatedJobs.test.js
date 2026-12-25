import test from "node:test";
import assert from "node:assert/strict";
import { copyNote, copyToSend, coversRows, jobsToLink, linkChoices, linkLabel, linkToSend, raisedFrom, relatedRows, startWarning, waitsText } from "./relatedJobs.js";

const open = { id: "a", number: 1, status: "open", related: [] };

test("a link said the other way round is sent from the job that waits, or repairs", () => {
  assert.deepEqual(linkToSend("a", "b", "waits_for"), { id: "a", other_id: "b", how: "waits_for" });
  assert.deepEqual(linkToSend("a", "b", "waited_for_by"), { id: "b", other_id: "a", how: "waits_for" });
  assert.deepEqual(linkToSend("a", "b", "repair"), { id: "b", other_id: "a", how: "repair_from" });
  assert.deepEqual(linkToSend("a", "b", "same_cause"), { id: "a", other_id: "b", how: "same_cause" });
});

test("a job that's done can't wait or be waited for", () => {
  assert.equal(linkChoices(open).length, 5);
  assert.deepEqual(linkChoices({ ...open, status: "closed" }).map((c) => c.value), ["same_cause", "repair_from", "repair"]);
});

test("the jobs to choose from: not itself, not one linked that way, only open ones to wait for", () => {
  const jobs = [open, { id: "b", number: 2, title: "B", status: "open" }, { id: "c", number: 3, title: "C", status: "closed", subject: { name: "Pump" } }];
  assert.deepEqual(jobsToLink(open, jobs, "waits_for").map((o) => o.value), ["b"]);
  assert.deepEqual(jobsToLink(open, jobs, "same_cause").map((o) => o.hint), ["", "Pump, closed"]);
  assert.deepEqual(jobsToLink({ ...open, related: [{ how: "same_cause", id: "b" }] }, jobs, "same_cause").map((o) => o.value), ["c"]);
});

test("a repair a finding already says isn't said twice; one linked by hand is", () => {
  const related = [{ how: "repair", id: "b", by_hand: false }, { how: "repair", id: "c", by_hand: true }];
  assert.deepEqual(relatedRows({ related, follow_ups: [{ work_order: { id: "b" } }] }).map((r) => r.id), ["c"]);
  assert.deepEqual(relatedRows({ related }).map((r) => r.id), ["b", "c"]);
  assert.deepEqual(relatedRows({}), []);
  // The other way round: the page's own line says where a repair was raised from, and Related jobs what somebody linked.
  const raised = { raised_from: { id: "v" }, related: [{ how: "repair_from", id: "v", by_hand: false }, { how: "repair_from", id: "x", by_hand: true }] };
  assert.equal(raisedFrom(raised).id, "v");
  assert.deepEqual(relatedRows(raised).map((r) => r.id), ["x"]);
  const linked = { raised_from: { id: "x" }, related: raised.related.slice(1) };
  assert.equal(raisedFrom(linked), null);
  assert.deepEqual(relatedRows(linked).map((r) => r.id), ["x"]);
  assert.equal(raisedFrom({}), null);
});

test("waiting is said while it lasts, and asked about at the start", () => {
  assert.equal(waitsText(open), "");
  assert.equal(startWarning(open), null);
  const w = { number: 4, waits_for: [{ number: 12, title: "Isolate" }, { number: 13, title: "Drain" }] };
  assert.equal(waitsText({ waits_for: w.waits_for.slice(0, 1) }), "Waits for #12");
  assert.equal(waitsText(w), "Waits for #12 and 1 more");
  assert.deepEqual(startWarning(w).lines, ["#12 Isolate", "#13 Drain"]);
});

test("a copy says it isn't a plan's visit only where the job was one", () => {
  assert.doesNotMatch(copyNote({ subject: { name: "Pump" } }), /plan/);
  assert.match(copyNote({ subject: { name: "Pump" }, task: { id: "t" } }), /^On Pump, .*doesn't count as a visit of the plan/);
  assert.deepEqual(copyToSend({ title: " Seal ", planned_for: "", due: "2026-11-09" }), { title: "Seal", planned_for: null, due: "2026-11-09" });
});

test("the visits of other packages it covers, a line each", () => {
  assert.deepEqual(coversRows({ covered_visits: [{ package: { id: "q", name: "Quarterly service" }, visit_on: "2027-11-15", covered_on: "2027-11-02" }] }),
    [{ key: "q:2027-11-15", text: "Covers Quarterly service's visit due 15 Nov 2027" }]);
  assert.deepEqual(coversRows({}), []);
  assert.equal(linkLabel("done_with"), "At the same stop");
});
