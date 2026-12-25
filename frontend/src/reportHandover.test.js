import test from "node:test";
import assert from "node:assert/strict";
import {
  attachAsk, checkPlanText, closingText, conversation, giveStart, isMe, keepRecorder, leavesApp, openNear, otherDay, ownPart, positionPath, shortPath, sinceDays, sitsIn, standing, whoDidWhat, withFact, workRecorded, youOr,
} from "./reportHandover.js";

const LEE = { uid: "u-lee", displayName: "Lee Carter", email: "lee@example.com" };

test("a name on a report is the person signed in by uid when picked from the team, else by name or email", () => {
  assert.equal(isMe("Lee Carter", LEE), true);
  assert.equal(isMe("  lee   carter ", LEE), true);
  assert.equal(isMe("lee@example.com", LEE), true);
  // Two people of one name: the uid says which.
  assert.equal(isMe("Lee Carter", LEE, "u-other"), false);
  assert.equal(isMe("Somebody", LEE, "u-lee"), true);
  assert.equal(isMe("", { uid: "x", displayName: "" }), false);
  assert.equal(isMe("Lee Carter", null), false);
  assert.equal(youOr("Lee Carter", LEE), "you");
  assert.equal(youOr("Alex", LEE), "Alex");
});

test("who has it: you or their name, by when, and who asked (the question is a card of its own, in full)", () => {
  assert.deepEqual(withFact(null, LEE), { value: "Nobody yet", bound: null });
  assert.deepEqual(withFact({ name: "Lee Carter", due: "2027-01-22", note: "Sign it off?", by: "Alex", on: "2027-01-19" }, LEE),
    { value: "You, by 2027-01-22", bound: "given by Alex, 2027-01-19" });
  assert.deepEqual(withFact({ name: "Robin", on: "2027-01-19" }, LEE), { value: "Robin", bound: "given by someone, 2027-01-19" });
  // Past its day: said here as Home says it.
  assert.equal(withFact({ name: "Lee Carter", due: "2027-01-22" }, null, (d) => d, "2027-02-01").value, "Lee Carter, was due 2027-01-22");
  assert.equal(withFact({ name: "Lee Carter", due: "2027-01-22" }, null, (d) => d, "2027-01-22").value, "Lee Carter, by 2027-01-22");
  // Their part done: what they did, not a day that's behind them.
  assert.deepEqual(withFact({ name: "Lee Carter", due: "2027-01-22", by: "Alex", on: "2027-01-19", answered: { at: "2027-01-21T09:00:00+00:00", what: "investigated" } },
    null, (d) => d, "2027-02-01"), { value: "Lee Carter", bound: "given by Alex, 2027-01-19 · recorded the investigation 2027-01-21" });
});

test("a position with the names above it, so two of one name can be told apart", () => {
  const seal = { id: "s", name: "Mechanical seal", path: [{ id: "l", name: "Line 2" }, { id: "p", name: "P-302" }, { id: "s", name: "Mechanical seal" }] };
  assert.equal(positionPath(seal), "Line 2 › P-302 › Mechanical seal");
  assert.equal(shortPath(seal), "P-302 › Mechanical seal");
  assert.equal(positionPath({ id: "x", name: "Alone" }), "Alone");
  assert.equal(positionPath(null), "");
});

test("what will show it worked, and how long it has run", () => {
  assert.equal(checkPlanText(null), "");
  assert.equal(checkPlanText({ text: "3,500 hours without a leak", since: "2027-02-10", due: "2027-08-10" }),
    "3,500 hours without a leak · counted from 2027-02-10, look on 2027-08-10");
  assert.equal(checkPlanText({ due: "2027-08-10" }), "look on 2027-08-10");
  assert.equal(sinceDays({ since: "2027-02-10" }, "2027-08-10"), "181 days");
  assert.equal(sinceDays({ since: "2027-08-09" }, "2027-08-10"), "1 day");
  assert.equal(sinceDays({ since: "2027-08-10" }, "2027-08-10"), "");
  assert.equal(sinceDays(null, "2027-08-10"), "");
});

const REPORT = {
  status: "closed", found_by: "Jo Mason", occurred_on: "2027-01-18", filed_on: "2027-01-18",
  history: [
    { change: "Reported", by: "Jo Mason", at: "2027-01-18T06:00:00Z" },
    { change: "Changed the details", by: "Jo Mason", at: "2027-01-18T06:10:00Z" },
    { change: "Given to Robin Vale", by: "Alex Reid", at: "2027-01-19T09:00:00Z" },
  ],
  investigation: { root_cause_category: "wear", root_cause: "Coating wears by 4,000 h", by: "Robin Vale", on: "2027-01-22" },
  actions: [
    { what: "Fit the new seal", owner: "Alex Reid", status: "done", done_on: "2027-02-10", ended: { by: "Alex Reid", on: "2027-08-09" } },
    { what: "Tell nights", owner: "", status: "open" },
    { what: "Buy a spare pump", status: "dropped", ended: { by: "Lee Carter", on: "2027-02-01" } },
  ],
  earlier_checks: [{ result: "unclear", by: "Robin Vale", verified_on: "2027-03-01" }],
  verification: { result: "worked", by: "Alex Reid", verified_on: "2027-08-09" },
  closed: { by: "Lee Carter", on: "2027-08-10", note: "No leak in 3,600 h" },
};

test("who did what, in the order it's done, with the day the work was done and not the day it was typed in", () => {
  assert.deepEqual(whoDidWhat(REPORT).map((r) => [r.step, r.who, r.on]), [
    ["Found by", "Jo Mason", "2027-01-18"],
    ["Reported by", "Jo Mason", "2027-01-18"],
    ["Passed on by", "Alex Reid", "2027-01-19"],
    ["Cause found by", "Robin Vale", "2027-01-22"],
    ["Dropped by", "Lee Carter", "2027-02-01"],
    ["Done by", "Alex Reid", "2027-02-10"],
    ["Checked by", "Robin Vale", "2027-03-01"],
    ["Checked by", "Alex Reid", "2027-08-09"],
    ["Still to do", "Nobody named", null],
    ["Signed off by", "Lee Carter", "2027-08-10"],
  ]);
  // Handed on: who looked at it and passed it on, and to whom. That isn't taking it up.
  const handed = { ...REPORT, history: [REPORT.history[0], { change: "Given to Alex Reid, by 2027-01-20: Was it run dry?", by: "Jo Mason", at: "2027-01-18T06:20:00Z" }] };
  assert.deepEqual(whoDidWhat(handed)[2], { step: "Passed on by", what: "To Alex Reid", who: "Jo Mason", on: "2027-01-18", at: "2027-01-18T06:20:00Z" });
  assert.deepEqual(whoDidWhat(REPORT)[2], { step: "Passed on by", what: "To Robin Vale", who: "Alex Reid", on: "2027-01-19", at: "2027-01-19T09:00:00Z" });
  const moved = { ...REPORT, history: [REPORT.history[0], { change: "Investigating", by: "Alex Reid", at: "2027-01-19T09:00:00Z" }] };
  assert.deepEqual(whoDidWhat(moved)[2], { step: "Reviewed and taken up by", what: "Investigating", who: "Alex Reid", on: "2027-01-19", at: "2027-01-19T09:00:00Z" });
  // The moment is said for what's done in the app; a day somebody typed, or a report brought in with days alone, has none.
  assert.equal("at" in whoDidWhat(REPORT).find((r) => r.step === "Done by"), false);
  assert.equal("at" in whoDidWhat({ ...REPORT, history: [{ change: "Reported", by: "", at: "2027-01-18T00:00:00+00:00" }] })[1], false);
  const signed = { ...REPORT, history: [...REPORT.history, { change: "Closed: No leak in 3,600 h", by: "Lee Carter", at: "2027-08-10T14:05:00Z" }] };
  assert.equal(whoDidWhat(signed).at(-1).at, "2027-08-10T14:05:00Z");
  // Handed over, taken up, then handed on by each person who had it: each time it was passed on is there, in
  // the order it happened, and after that person's own work of the same day. The question put another way isn't one.
  const both = { ...REPORT, history: [REPORT.history[0], ...handed.history.slice(1),
    { change: "Investigating", by: "Alex Reid", at: "2027-01-18T09:00:00Z" }, { change: "Given to Robin Vale: Why?", by: "Alex Reid", at: "2027-01-18T09:01:00Z" },
    { change: "Given to Lee Carter: Is it fixed?", by: "Robin Vale", at: "2027-01-22T09:01:00Z" }, { change: "Given to Lee Carter: Has it worked?", by: "Robin Vale", at: "2027-01-22T09:05:00Z" }, { change: "Given to Jo Mason", by: "Alex Reid", at: "2027-01-23T09:01:00Z" }] };
  assert.deepEqual(whoDidWhat(both).slice(2, 7).map((r) => [r.step, r.who, r.what]), [["Passed on by", "Jo Mason", "To Alex Reid"], ["Reviewed and taken up by", "Alex Reid", "Investigating"],
    ["Passed on by", "Alex Reid", "To Robin Vale"], ["Cause found by", "Robin Vale", "Wear: Coating wears by 4,000 h"], ["Passed on by", "Robin Vale", "To Lee Carter"]]);
  assert.deepEqual(whoDidWhat(both).filter((r) => r.step === "Passed on by" && r.who === "Alex Reid").map((r) => [r.on, r.what]), [["2027-01-18", "To Robin Vale"], ["2027-01-23", "To Jo Mason"]]);
  // Two hand-overs on the day the part went in: the one who fitted it passes it on after that, and the next after them.
  const sameDay = { ...REPORT, fitted_since: { from: "2027-01-18", recorded_by: "Jo Mason", item: { name: "Mechanical seal" } }, history: [REPORT.history[0],
    { change: "Given to Alex Reid", by: "Jo Mason", at: "2027-01-18T06:40:00Z" }, { change: "Given to Robin Vale", by: "Alex Reid", at: "2027-01-18T09:20:00Z" }] };
  assert.deepEqual(whoDidWhat(sameDay).slice(2, 5).map((r) => [r.step, r.who]), [["Replaced by", "Jo Mason"], ["Passed on by", "Jo Mason"], ["Reviewed and passed on by", "Alex Reid"]]);
  // Who filed it taking it up isn't somebody reviewing it.
  assert.equal(whoDidWhat({ ...moved, history: [REPORT.history[0], { ...moved.history[1], by: "Jo Mason" }] })[2].step, "Taken up by");
  // No day for when it was found: still first.
  assert.equal(whoDidWhat({ ...REPORT, occurred_on: null })[0].step, "Found by");
  // The part that went in: recorded on its position, so it isn't in the report's own changes.
  const swapped = { ...REPORT, fitted_since: { fitment_id: "f2", from: "2027-01-18", recorded_by: "Jo Mason", item: { name: "Mechanical seal", serial: "MS-122" } } };
  assert.deepEqual(whoDidWhat(swapped)[2], { step: "Replaced by", what: "Mechanical seal · serial MS-122", who: "Jo Mason", on: "2027-01-18" });
  // Still open: it says nobody has signed it, even a report closed once and opened again.
  assert.deepEqual(whoDidWhat({ ...REPORT, status: "verifying" }).at(-1), { step: "Signed off by", what: "1 action still open", who: "Nobody yet", on: null });
  // What was asked and what was done, and the day it was entered when that was later.
  const late = { ...REPORT, actions: [{ what: "Rewrite the procedure", status: "done", done_on: "2027-02-10", done_note: "Issue C is out", ended: { on: "2027-08-09", by: "Alex Reid" } }] };
  const row = whoDidWhat(late).find((r) => r.step === "Done by");
  assert.deepEqual([row.what, row.on, row.recorded], ["Rewrite the procedure\nDone: Issue C is out", "2027-02-10", "2027-08-09"]);
  // Still to do: by when, and whether that's gone; a check in its own words.
  const waiting = { ...REPORT, actions: [{ what: "Fit the cut-out", status: "open", owner: "Jo Marsh", due: "2027-02-05" }],
    verification: { result: "worked", notes: "On P-302 only.", by: "Lee Carter", verified_on: "2027-08-09" } };
  const todo = whoDidWhat(waiting, "2027-08-10").find((r) => r.step === "Still to do");
  assert.deepEqual([todo.who, todo.due, todo.late], ["Jo Marsh", "2027-02-05", true]);
  assert.equal(whoDidWhat(waiting, "2027-02-05").find((r) => r.step === "Still to do").late, false);
  assert.equal(whoDidWhat(waiting).filter((r) => r.step === "Checked by").at(-1).what, "It worked\nOn P-302 only.");
  assert.deepEqual(whoDidWhat(null), []);
});

test("a picked position says where it sits, the nearest with its tag", () => {
  const rows = [{ id: "a", name: "Raw materials" }, { id: "b", name: "Mixer 2", tag: "MX-2", parent_id: "a" }, { id: "c", name: "Gearbox", parent_id: "b" }];
  assert.equal(sitsIn(rows, "c"), "Raw materials › Mixer 2 (MX-2)");
  assert.equal(sitsIn(rows, "a"), "");
  assert.equal(sitsIn(null, "c"), "");
  assert.equal(sitsIn([{ id: "x", name: "X", parent_id: "y" }, { id: "y", name: "Y", parent_id: "x" }], "x"), "X › Y"); // a loop ends
});

test("who recorded the replacement stays on the page when a change answers without it", () => {
  const was = { id: "r", fitted_since: { fitment_id: "f2", from: "2027-01-18", recorded_by: "Jo Mason" } };
  assert.equal(keepRecorder(was, { id: "r", fitted_since: { fitment_id: "f2", from: "2027-01-18" } }).fitted_since.recorded_by, "Jo Mason");
  // Another replacement since, or none: nothing carried over.
  assert.equal(keepRecorder(was, { id: "r", fitted_since: { fitment_id: "f3" } }).fitted_since.recorded_by, undefined);
  const none = { id: "r", fitted_since: null };
  assert.equal(keepRecorder(was, none), none);
  assert.equal(keepRecorder(null, none), none);
});

test("the person signing off is told what of it they did themselves", () => {
  const alex = { uid: "a", displayName: "Alex Reid" };
  assert.equal(ownPart(REPORT, alex), "did 1 action and checked the fix");
  assert.equal(ownPart(REPORT, LEE), "");
  assert.equal(ownPart(REPORT, { uid: "j", displayName: "Jo Mason" }), "reported it");
  assert.equal(ownPart({ ...REPORT, found_by: "Alex Reid", investigation: { by: "Alex Reid" }, verification: null }, alex), "reported it, recorded the cause and did 1 action");
});

test("how long the closed ones took", () => {
  assert.equal(closingText(null), "");
  assert.equal(closingText({ closed: 0 }), "");
  assert.equal(closingText({ closed: 3, median_days: 0, longest_days: 0 }), "3 failures closed, each on the day it was reported");
  assert.equal(closingText({ closed: 1, median_days: 0, longest_days: 0 }), "1 failure closed, on the day it was reported");
  assert.equal(closingText({ closed: 1, median_days: 1, longest_days: 1 }), "1 failure closed, 1 day from report to sign-off");
  assert.equal(closingText({ closed: 3, median_days: 41, longest_days: 205 }), "3 failures closed. From report to sign-off: median 41 days, longest 205 days");
});

test("an address pasted to attach, or words to look for", () => {
  const at = "https://app.example.com";
  assert.deepEqual(attachAsk("  ", at), { url: null, q: "" });
  assert.deepEqual(attachAsk(`${at}/compare?data=d1&group=make`, at), { url: "/compare?data=d1&group=make", q: "" });
  assert.deepEqual(attachAsk("/models/m1", at), { url: "/models/m1", q: "" });
  assert.deepEqual(attachAsk("https://files.example.com/a.pdf", at), { url: "https://files.example.com/a.pdf", q: "" });
  // Another site's address written without its scheme, or words: looked for, never opened.
  assert.deepEqual(attachAsk("//evil.example.com/x", at), { url: null, q: "//evil.example.com/x" });
  assert.deepEqual(attachAsk("seal life", at), { url: null, q: "seal life" });
  assert.equal(leavesApp("https://files.example.com/a.pdf"), true);
  assert.equal(leavesApp("/models/m1"), false);
});

test("Give to… opens on the hand-over as it stands, to put right; one that's with you starts empty", () => {
  const given = { name: "Robin Vale", uid: "u-robin", note: "Is it running dry?", due: "2027-01-22" };
  assert.deepEqual(giveStart(given, LEE), { to: { name: "Robin Vale", uid: "u-robin" }, note: "Is it running dry?", due: "2027-01-22" });
  const empty = { to: { name: "", uid: null }, note: "", due: "" };
  assert.deepEqual(giveStart({ ...given, name: "Lee Carter", uid: LEE.uid }, LEE), empty);
  assert.deepEqual(giveStart(null, LEE), empty);
});

test("a stage is done when something was recorded at it, not because the report was closed past it", () => {
  const closed = { status: "closed", investigation: null, links: [], actions: [], verification: null };
  assert.deepEqual(["reported", "investigating", "corrective_action", "verifying"].map((s) => workRecorded(closed, s)), [true, false, false, false]);
  const worked = { investigation: { root_cause: "Runs dry" }, actions: [{ id: "a" }], verification: { result: "worked" } };
  assert.ok(["investigating", "corrective_action", "verifying"].every((s) => workRecorded(worked, s)));
  assert.ok(workRecorded({ investigation: {}, links: [{ id: "l" }] }, "investigating"));
});

test("where a report stands: one cell a step, what's recorded at it, and which one it's at", () => {
  const bare = { status: "reported", filed_on: "2027-01-18", history: [{ by: "Sam", change: "Reported" }], actions: [] };
  const cells = (r, today) => standing(r, today).map((x) => [x.label, x.value, x.bound].filter(Boolean).join(" | "));
  assert.deepEqual(cells(bare, "2027-01-18"),
    ["Reported | 2027-01-18 | Sam", "Investigation | Not recorded", "Corrective actions | None", "Verification | Not checked", "Sign-off | Not signed off"]);
  assert.deepEqual(standing(bare, "2027-01-18").map((x) => x.now), [true, false, false, false, false]);
  const going = {
    ...bare, status: "corrective_action", investigation: { root_cause_category: "operation", by: "Robin", on: "2027-01-20", notes: "Run dry" },
    actions: [{ status: "done" }, { status: "open", due: "2027-02-01" }, { status: "open", due: "2027-03-01" }, { status: "dropped" }],
    repeat_check: { since: "2027-01-19", repeats: 0 }, check: { due: "2027-04-19" },
  };
  // A dropped action isn't one still to do, and is said; one past its day is counted, and marked late.
  const mid = standing(going, "2027-02-10");
  assert.deepEqual([mid[2].value, mid[2].bound, mid[2].late, mid[2].now], ["1 done, 1 dropped, 2 open", "1 overdue", true, true]);
  assert.equal(standing(going, "2027-01-25")[2].bound, "next by 2027-02-01");
  // The count runs from the day set, with work still to do or not: that's said beside it.
  assert.equal(mid[3].bound, "0 repeat failures in 22 days since 2027-01-19 · 2 of 4 actions still open · check on 2027-04-19");
  assert.equal(standing({ ...going, actions: [{ status: "done" }] }, "2027-02-10")[3].bound, "0 repeat failures in 22 days since 2027-01-19 · check on 2027-04-19");
  // The last action was in on another day than the one set: both days.
  const late = { ...going, actions: [{ status: "done", done_on: "2027-01-17" }], repeat_check: { since: "2027-01-19", repeats: 0, set: true } };
  assert.equal(standing(late, "2027-02-10")[3].bound,
    "0 repeat failures in 22 days since 2027-01-19, the day set for the check · last action done 2027-01-17 · check on 2027-04-19");
  assert.equal(otherDay({ ...late, repeat_check: { since: "2027-01-19" } }), null); // counted from the action itself
  // The day somebody chose for the check, not the day of a fix: said.
  assert.match(standing({ ...going, repeat_check: { since: "2027-01-19", repeats: 0, set: true } }, "2027-02-10")[3].bound,
    /^0 repeat failures in 22 days since 2027-01-19, the day set for the check · 2 of 4 actions still open/);
  assert.equal(mid[3].late, false);
  assert.equal(standing(going, "2027-05-01")[3].late, true);
  assert.equal(mid[1].bound, "Robin, 2027-01-20");
  // Ended: who by and when, under the way it ended.
  const closed = standing({ ...going, status: "closed", closed: { by: "Lee", on: "2027-05-02" }, verification: { result: "worked", by: "Jo", verified_on: "2027-05-01" } }, "2027-05-03");
  assert.deepEqual([closed[4].label, closed[4].value, closed[4].bound, closed[4].now], ["Sign-off", "Lee", "2027-05-02", true]);
  assert.equal(closed[3].late, false);
  // It was called a fix, and it failed again: both are said.
  assert.equal(standing({ ...bare, status: "closed", verification: { result: "worked", by: "Alex", verified_on: "2026-05-24" }, repeat_check: { since: "2026-05-24", repeats: 2, latest: "2027-01-18" } }, "2027-01-20")[3].bound,
    "Alex, 2026-05-24 · 2 repeat failures since, the last on 2027-01-18");
  assert.equal(standing({ ...bare, status: "rejected", rejected: { by: "Lee", on: "2027-01-19" } }, "2027-01-20")[4].label, "Rejected");
  assert.deepEqual(standing(null), []);
});

test("notes and what each person was asked, in the order they were said; a question put another way replaces the first", () => {
  const report = {
    notes: [{ id: "n1", by: "Jo", at: "2027-01-18T06:56:00Z", text: "New seal in" }],
    history: [
      { at: "2027-01-18T05:50:00Z", by: "Sam", change: "Reported" },
      { at: "2027-01-18T06:55:00Z", by: "Jo", change: "Given to Alex: How long did it run dry?" },
      { at: "2027-01-18T06:56:00Z", by: "Jo", change: "Note: New seal in" },
      { at: "2027-01-18T09:03:00Z", by: "Alex", change: "Given to Robin, by 2027-01-22: Why do seals keep going?" },
      { at: "2027-01-18T09:05:00Z", by: "Alex", change: "Changed what Robin is asked, by 2027-01-22: Why do the seals fail?" },
      { at: "2027-01-19T09:05:00Z", by: "Robin", change: "Given to Lee" },
    ],
  };
  assert.deepEqual(conversation(report).map((n) => [n.by, n.to, n.text]),
    [["Jo", "Alex", "How long did it run dry?"], ["Jo", null, "New seal in"], ["Alex", "Robin", "Why do the seals fail?"]]);
  assert.deepEqual(conversation(null), []);
});

test("what's already open near a new report: on it, on what it's in, and inside it", () => {
  const seal = { id: "seal", name: "Seal", path: [{ id: "skid" }, { id: "pump" }] };
  const pump = { id: "pump", name: "Pump", path: [{ id: "skid" }] };
  const skid = { id: "skid", name: "Skid", path: [] };
  const reports = [{ id: 1, position: { id: "pump" } }, { id: 2, position: { id: "skid" } }, { id: 3, position: { id: "other" } }, { id: 4, position: { id: "seal" } }];
  const inside = [{ id: "pump", path: [] }, { id: "seal", path: ["Pump"] }];
  assert.deepEqual(openNear(reports, seal, inside).map((r) => r.id), [1, 4]);
  assert.deepEqual(openNear(reports, pump, inside).map((r) => r.id), [1, 2, 4]);
  assert.deepEqual(openNear(reports, pump, []).map((r) => r.id), [1, 2]);
  assert.deepEqual(openNear(reports, skid, []).map((r) => r.id), [2]);
  assert.deepEqual(openNear(reports, null), []);
  assert.deepEqual(openNear(null, seal), []);
});
