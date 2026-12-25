import test from "node:test";
import assert from "node:assert/strict";
import {
  answeredText, answersFor, anyAlready, countsLine, goesNotice, goesText, insteadText, jobChoices, jobFrom, jobStep, jobWaiting, mayStart, outcome, reportMissing, requestMatches, requestPath,
  sentText, soonText, waitingText, withPhotos, workHere,
} from "./maintenanceRequests.js";

const day = (d) => `<${d}>`;
const job = (over = {}) => ({ id: "w1", number: 12, title: "Replace the seal", status: "open", planned_for: null, due: null, closed: null, ...over });
const asked = (over = {}) => ({ id: "r1", number: 3, title: "Seal leaking", state: "new", status: "new", words: "Seal leaking\nabout a cup a day", priority: "high",
  by_name: "Sam Lee", made_on: "2027-01-03", on: { id: "p1", kind: "position", name: "Pump", retired: false }, photos: [], answer: null, ...over });
const raised = (w, over = {}) => asked({ state: "taken_up", answer: { kind: "raised", by_name: "Alex Moore", on: "2027-01-04", work_order: w }, ...over });

test("how many wait, in one line", () => {
  assert.equal(countsLine({ new: 3, taken_up: 12, declined: 1 }), "3 new, 12 taken up, 1 declined.");
  assert.equal(countsLine({ new: 0, taken_up: 2, declined: 0 }), "2 taken up.");
  assert.equal(countsLine({}), "Nobody has reported a problem.");
});

test("where a job has got to: its own day first, then when it's due, then how it ended", () => {
  assert.equal(jobStep(job(), day), "not planned yet");
  assert.equal(jobStep(job({ due: "2027-01-09" }), day), "due <2027-01-09>");
  assert.equal(jobStep(job({ due: "2027-01-09", planned_for: "2027-01-04" }), day), "planned for <2027-01-04>");
  assert.equal(jobStep(job({ status: "in_progress", planned_for: "2027-01-04" }), day), "under way");
  assert.equal(jobStep(job({ status: "waiting" }), day), "waiting for parts or access");
  assert.equal(jobStep(job({ status: "closed", closed: "2027-01-06" }), day), "done <2027-01-06>");
  assert.equal(jobStep(job({ status: "cancelled", cancel_reason: "Done with #9" }), day), "cancelled: Done with #9");
});

test("what became of a request, for whoever asked: waiting, its job, done, cancelled, declined and why", () => {
  const said = (r) => { const o = outcome(r, day); return [o.label, o.job?.number ?? null, o.text]; };
  assert.deepEqual(said(asked()), ["Waiting", null, ""]);
  assert.deepEqual(said(raised(job({ planned_for: "2027-01-04" }))), ["Taken up", 12, "planned for <2027-01-04>"]);
  assert.deepEqual(said(raised(job({ status: "closed", closed: "2027-01-06" }))), ["Done", 12, "done <2027-01-06>"]);
  assert.deepEqual(said(raised(job({ status: "cancelled" }))), ["Cancelled", 12, "cancelled"]);
  assert.deepEqual(said(asked({ state: "declined", answer: { kind: "declined", reason: "It's meant to drip.", on: "2027-01-04" } })), ["Declined", null, "It's meant to drip."]);
  // Marked done or read with no job, and one whose job is hidden because work orders are off.
  assert.deepEqual(said(asked({ state: "taken_up", status: "done", status_note: "Tightened it" })), ["Done", null, "Tightened it"]);
  assert.deepEqual(said(asked({ state: "taken_up", status: "parsed" })), ["Taken up", null, ""]);
  assert.deepEqual(said(raised(undefined)), ["Taken up", null, ""]);
});

test("who answered it, and when", () => {
  assert.equal(answeredText(asked(), day), "");
  assert.equal(answeredText(raised(job()), day), "Job raised by Alex Moore on <2027-01-04>.");
  assert.equal(answeredText(asked({ answer: { kind: "linked", by_name: "", on: "2027-01-04" } }), day), "Added to a job that was open already on <2027-01-04>.");
  assert.equal(answeredText(asked({ answer: { kind: "declined", by_name: "Alex Moore", on: "2027-01-04", reason: "Known" } }), day), "Declined by Alex Moore on <2027-01-04>: Known");
});

test("what can be done with one: any answer while it waits, or once its job is cancelled; then only opening it again", () => {
  const can = (r, how = {}) => Object.entries(answersFor(r, { canEdit: true, workOrders: true, ...how })).filter(([, on]) => on).map(([k]) => k);
  assert.deepEqual(can(asked()), ["raise", "link", "decline"]);
  assert.deepEqual(can(asked({ state: "taken_up", status: "done" })), ["raise", "link", "decline", "reopen"]);
  assert.deepEqual(can(raised(job())), []); // the job is where it goes on
  assert.deepEqual(can(raised(job({ status: "cancelled" }))), ["raise", "link", "decline", "reopen"]);
  assert.deepEqual(can(asked({ state: "taken_up", answer: { kind: "linked", work_order: job() } })), ["reopen"]);
  assert.deepEqual(can(asked({ state: "declined", answer: { kind: "declined" } })), ["reopen"]);
  assert.deepEqual(can(asked(), { workOrders: false }), ["decline"]);
  assert.deepEqual(can(asked(), { canEdit: false }), []);
  assert.deepEqual(can(asked({ expired: true })), []);
});

test("a job that waits for approval is said while the request has no other answer", () => {
  const approval = { id: "a1", status: "waiting", after: false };
  assert.equal(jobWaiting(asked({ approval })), approval);
  assert.equal(outcome(asked({ approval }), day).text, "job waiting for approval");
  assert.equal(jobWaiting(raised(job({ status: "cancelled" }), { approval })), approval);
  for (const r of [asked(), asked({ approval: null }), asked({ approval: { ...approval, status: "approved" } }),
    asked({ approval: { ...approval, after: true } }), raised(job(), { approval }), asked({ state: "declined", answer: { kind: "declined" }, approval })]) {
    assert.equal(jobWaiting(r), null);
  }
  assert.equal(insteadText("decline", approval), "Decline this and that approval is withdrawn, so its job isn't raised.");
  assert.equal(insteadText("link", approval), "Add this to an open job and that approval is withdrawn, so its job isn't raised.");
  assert.equal(insteadText("done", { ...approval, draft_id: "d1", asked_by: { name: "Alex" } }),
    "Mark this done and that approval is withdrawn, so its job isn't raised. The rest of its draft goes back to Alex.");
});

test("the day a request's words go is said once the server says it's near, and not before", () => {
  const near = asked({ deletes_soon_on: "2027-04-03" });
  assert.equal(goesText(near, "2027-03-20", day), "Words deleted on <2027-04-03>");
  assert.equal(goesText(near, "2027-04-03", day), "Words deleted today");
  assert.equal(goesText(near, "2027-04-04", day), "Words deleted today", "the night's run hasn't been yet");
  assert.equal(goesText(asked({ deletes_soon_on: null, expires_on: "2027-04-03" }), "2027-04-02", day), "");
  assert.equal(goesNotice(near, { today: "2027-03-20", fmt: day, workOrders: true }),
    "Nobody has answered this yet. Its words and photos are deleted on <2027-04-03> unless they go on a job or you keep them.");
  assert.equal(goesNotice(near, { today: "2027-04-03", fmt: day, workOrders: false }),
    "Nobody has answered this yet. Its words and photos are deleted today unless you keep them.");
  assert.equal(goesNotice(asked(), { today: "2027-04-03", fmt: day, workOrders: true }), "");
});

test("above the list: how many are near their last day, and the first", () => {
  assert.equal(soonText({ count: 0, first_on: null }, "2027-03-20", day), "");
  assert.equal(soonText(undefined, "2027-03-20", day), "");
  assert.equal(soonText({ count: 1, first_on: "2027-04-03" }, "2027-03-20", day),
    "1 request nobody has answered loses its words and photos on <2027-04-03>. Open it to answer it or keep it.");
  assert.equal(soonText({ count: 3, first_on: "2027-03-20" }, "2027-03-20", day),
    "3 requests nobody has answered lose their words and photos soon, the first today. Open one to answer it or keep it.");
});

test("the form needs what's wrong, and nothing else", () => {
  assert.equal(reportMissing("  ", 10), "Say what's wrong.");
  assert.equal(reportMissing("Leaking", 10), null);
  assert.match(reportMissing("Leaking a lot", 10), /Shorten/);
});

test("ten photos at most, and it says how many were left off", () => {
  assert.deepEqual(withPhotos([1], [2, 3], 3), { files: [1, 2, 3], note: "" });
  assert.deepEqual(withPhotos([1, 2], [3, 4], 3), { files: [1, 2, 3], note: "A report holds 3 photos, so 1 was left off." });
  assert.match(withPhotos([1, 2, 3], [4, 5], 3).note, /so 2 were left off/);
});

test("what's said once it's sent", () => {
  assert.equal(sentText(3, 0), "Request #3 sent.");
  assert.equal(sentText(3, 1), "Request #3 sent with 1 photo.");
  assert.equal(sentText(3, 2, { failed: 1 }), "Request #3 sent with 2 photos. 1 photo couldn't be sent.");
});

// Somebody took "Urgent" to mean that somebody would come.
test("in a team, what was sent says that nobody is messaged, and where its answer shows", () => {
  assert.equal(sentText(3, 1, { team: true }),
    "Request #3 sent with 1 photo. Nobody is messaged: it waits in Requests for an answer, and My work shows what becomes of it.");
  assert.equal(sentText(3, 0, { team: true, priority: "urgent" }),
    "Request #3 sent. Nobody is messaged, so tell somebody directly as well. My work shows what becomes of it.");
});

test("one that's still waiting says who reported it, when, and on what where that's not the asset asked about", () => {
  const r = { made_on: "2027-01-03", by_name: "Kim", on: { id: "g", name: "Gearbox" } };
  assert.equal(waitingText({ ...r, where: "here" }, day), "reported <2027-01-03> by Kim");
  assert.equal(waitingText({ ...r, where: "inside" }, day), "reported <2027-01-03> by Kim on Gearbox");
  assert.equal(waitingText({ ...r, by_name: "", on: { id: "h", name: "Filling hall" }, where: "around" }, day), "reported <2027-01-03> on Filling hall, which it's in");
});

test("a job starts from what the request says, never on an asset that's gone", () => {
  assert.deepEqual(jobFrom(asked()), { title: "Seal leaking", on_id: "p1", priority: "high" });
  assert.equal(jobFrom(asked({ on: { id: "p1", name: "Pump", retired: true } })).on_id, "");
  assert.equal(jobFrom(asked({ on: null, priority: null })).priority, "");
});

test("a job to add it to: those on the same asset first, each job once", () => {
  const near = [{ id: "a", number: 1, title: "Seal", here: true, on: { name: "Pump" } }, { id: "b", number: 2, title: "Motor hot", here: false, on: { name: "Motor" } }];
  const all = [{ id: "a", number: 1, title: "Seal" }, { id: "c", number: 3, title: "Paint", subject: { name: "Shed" } }];
  assert.deepEqual(jobChoices(near, all, "Pump"), [{ heading: "On Pump" }, { value: "a", label: "#1 Seal" }, { value: "b", label: "#2 Motor hot", hint: "Motor" },
    { heading: "Other open jobs" }, { value: "c", label: "#3 Paint", hint: "Shed" }]);
  assert.deepEqual(jobChoices([], all), [{ value: "a", label: "#1 Seal" }, { value: "c", label: "#3 Paint", hint: "Shed" }]);
  assert.deepEqual(jobChoices([], []), []);
});

test("found by its words, number, asset, who asked or its job", () => {
  const r = raised(job());
  for (const q of ["seal", "#3", "cup a day", "pump", "sam", "replace the seal", "#12", ""]) assert.ok(requestMatches(r, q), q);
  assert.ok(!requestMatches(r, "motor"));
  assert.equal(requestPath("a b"), "/maintenance/inbox/a%20b");
});

test("what's open already is said only where there's something", () => {
  assert.equal(anyAlready(null), false);
  assert.equal(anyAlready({ jobs: [], waiting: [] }), false);
  assert.equal(anyAlready({ jobs: [], waiting: [1] }), true);
});

test("on a phone: the open jobs, the soonest first, then what's due with no job, a package as its one visit", () => {
  const view = {
    work_orders: [job({ id: "late", due: "2027-01-09" }), job({ id: "done", status: "closed" }), job({ id: "soon", planned_for: "2027-01-02", due: "2027-02-01" }), job({ id: "undated" })],
    tasks: [
      { id: "t1", name: "Grease", next_due: "2027-01-03" }, { id: "t2", name: "Later", next_due: "2027-01-04" }, { id: "t3", name: "On a job", next_due: "2027-01-01", open_work_order: { id: "w" } },
      { id: "t4", name: "Check the coupling", next_due: "2027-01-02", overdue: true, package: { id: "k", name: "Pump service" } }, { id: "t5", name: "Change the oil", next_due: "2027-01-02", package: { id: "k", name: "Pump service" } },
      { id: "t6", name: "By hours", next_due: null },
    ],
    item_tasks: [{ id: "t7", name: "Test the relief valve", next_due: "2026-12-30", overdue: true }],
  };
  const { open, due } = workHere(view, "2027-01-03");
  assert.deepEqual(open.map((w) => w.id), ["soon", "late", "undated"]);
  assert.deepEqual(due.map((d) => [d.name, d.due, d.overdue, d.tasks, !!d.package]), [["Test the relief valve", "2026-12-30", true, 1, false], ["Pump service", "2027-01-02", true, 2, true], ["Grease", "2027-01-03", false, 1, false]]);
  assert.deepEqual(workHere({}, "2027-01-03"), { open: [], due: [] });
});

test("a job is mine to start when it's mine or nobody's", () => {
  assert.equal(mayStart({ people: [] }, "me"), true);
  assert.equal(mayStart({}, "me"), true);
  assert.equal(mayStart({ people: [{ uid: "x" }, { uid: "me" }] }, "me"), true);
  assert.equal(mayStart({ people: [{ uid: null, name: "Acme" }] }, undefined), false);
});
