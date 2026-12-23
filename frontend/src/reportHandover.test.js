import test from "node:test";
import assert from "node:assert/strict";
import {
  attachAsk, checkPlanText, closingText, giveStart, isMe, leavesApp, ownPart, positionPath, shortPath, sinceDays, whoDidWhat, withFact, workRecorded, youOr,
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
    ["Taken up by", "Alex Reid", "2027-01-19"],
    ["Cause found by", "Robin Vale", "2027-01-22"],
    ["Done by", "Alex Reid", "2027-02-10"],
    ["Still to do", "Nobody named", null],
    ["Dropped by", "Lee Carter", "2027-02-01"],
    ["Checked by", "Robin Vale", "2027-03-01"],
    ["Checked by", "Alex Reid", "2027-08-09"],
    ["Signed off by", "Lee Carter", "2027-08-10"],
  ]);
  // Still open: it says nobody has signed it, even a report closed once and opened again.
  assert.deepEqual(whoDidWhat({ ...REPORT, status: "verifying" }).at(-1), { step: "Signed off by", what: "1 action still open", who: "Nobody yet", on: null });
  // What was asked and what was done, and the day it was entered when that was later.
  const late = { ...REPORT, actions: [{ what: "Rewrite the procedure", status: "done", done_on: "2027-02-10", done_note: "Issue C is out", ended: { on: "2027-08-09", by: "Alex Reid" } }] };
  const row = whoDidWhat(late).find((r) => r.step === "Done by");
  assert.deepEqual([row.what, row.on, row.recorded], ["Rewrite the procedure\nDone: Issue C is out", "2027-02-10", "2027-08-09"]);
  assert.deepEqual(whoDidWhat(null), []);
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
  assert.equal(closingText({ closed: 3, median_days: 0, longest_days: 0 }), "3 closed, each on the day it was reported");
  assert.equal(closingText({ closed: 1, median_days: 0, longest_days: 0 }), "1 closed, on the day it was reported");
  assert.equal(closingText({ closed: 1, median_days: 1, longest_days: 1 }), "1 closed, 1 day from report to sign-off");
  assert.equal(closingText({ closed: 3, median_days: 41, longest_days: 205 }), "3 closed, 41 days from report to sign-off (median; longest 205 days)");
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
