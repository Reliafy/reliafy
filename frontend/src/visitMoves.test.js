import test from "node:test";
import assert from "node:assert/strict";
import {
  NON_WORKING, deferBody, deferEffect, deferMissing, deferralRows, deferredText, dueText, lastSkipText, lawTasks, moveRange,
  movedFrom, movedText, newMove, passedLabel, settingsBody, settingsForm, settingsLaw, settingsProblem, settingsText, skipBlocked, skipBody,
  skipEffect, skipMissing, skippedText, stillDueText, undoLabel, visitHeldOn,
} from "./visitMoves.js";

const TODAY = "2027-01-03";
const once = { from: "2027-01-23", to: "2027-01-30", to_reading: null, reason: "Waiting for the seal kit", on: "2027-01-20", by: "u1", by_name: "Sam" };
const VISIT = {
  can: true, kind: "task", id: "t1", name: "Check the seal", original_due: "2027-01-23", due: "2027-01-23", on_time_until: "2027-01-23",
  moved: null, original_reading: null, reading: null, unit: null, deferrals: [], last_skipped: null, before: "2027-02-23",
  after_skip: "2027-02-23", skip_misses: 0, law: [], work_order: null, started: false,
};

test("nothing moved: no words", () => {
  assert.equal(movedText(null), "");
  assert.equal(movedText(VISIT), "");
  assert.equal(movedFrom(undefined), "");
  assert.equal(lastSkipText(VISIT), "");
  assert.equal(undoLabel(VISIT), null);
});

test("a deferral keeps the original date, how many, why, who and when", () => {
  const v = { ...VISIT, moved: "deferred", due: "2027-01-30", deferrals: [once] };
  assert.equal(movedText(v), "Deferred from 23 Jan 2027 to 30 Jan 2027: Waiting for the seal kit (Sam, 20 Jan 2027).");
  assert.equal(movedFrom(v), "moved from 23 Jan 2027");
  const twice = { ...v, due: "2027-02-05", deferrals: [once, { ...once, from: "2027-01-30", to: "2027-02-05", reason: "Still waiting.", by_name: null, on: "2027-01-29" }] };
  assert.equal(movedText(twice), "Deferred 2 times, from 23 Jan 2027 to 5 Feb 2027. The last time: Still waiting (29 Jan 2027).");
  assert.deepEqual(deferralRows(twice).map((r) => r.text), ["23 Jan 2027 to 30 Jan 2027", "30 Jan 2027 to 5 Feb 2027"]);
  assert.equal(undoLabel(v), "Undo the deferral");
  assert.equal(undoLabel(twice), "Undo the last deferral");
});

test("by use, a deferral is in readings", () => {
  const v = { ...VISIT, moved: "deferred", unit: "hours", original_reading: 4000, reading: 4200, deferrals: [{ ...once, to_reading: 4200 }] };
  assert.equal(movedText(v), "Deferred from 4,000 h to 4,200 h: Waiting for the seal kit (Sam, 20 Jan 2027).");
  assert.equal(deferralRows(v)[0].text, "To 4,200 h");
  assert.equal(dueText(v), "Due 23 Jan 2027 (at 4,200 h).");
  assert.equal(deferredText(VISIT, v), "Check the seal is deferred to 4,200 h.");
});

test("off a non-working day, and after a time out of service", () => {
  assert.equal(movedText({ moved: "non_working", original_due: "2027-01-01", due: "2027-01-04", deferrals: [] }),
    "Due Fri 1 Jan 2027, which isn't a working day, so it's on Mon 4 Jan 2027.");
  const law = { moved: "non_working", original_due: "2027-01-02", due: "2026-12-31", deferrals: [], by_law: "task" };
  assert.equal(movedText(law), "Due Sat 2 Jan 2027, which isn't a working day. It's required by law, a regulation or a standard, so it's on Thu 31 Dec 2026.");
  assert.equal(dueText({ ...VISIT, ...law }), movedText(law)); // never "first due" for one brought forward
  assert.equal(movedText({ ...law, by_law: "package" }),
    "Due Sat 2 Jan 2027, which isn't a working day. A task on it is required by law, a regulation or a standard, so it's on Thu 31 Dec 2026.");
  assert.equal(movedText({ moved: "returned", original_due: "2027-01-23", due: "2027-06-19", deferrals: [] }),
    "Due 23 Jan 2027 before it was out of service, now 19 Jun 2027.");
});

test("a finished job says whether it was inside its original window", () => {
  const v = { moved: "deferred", original_due: "2027-01-23", due: "2027-01-30", on_time_until: "2027-01-26", deferrals: [once] };
  assert.match(movedText({ ...v, in_window: true }), /Done inside its original window\.$/);
  assert.match(movedText({ ...v, in_window: false }), /Done after its original window, which ended 26 Jan 2027\.$/);
});

test("skips: on the job skipped, and before the next visit", () => {
  const s = { original_due: "2027-01-23", reason: "Off for overhaul", on: "2027-01-20", by_name: "Sam", missed: 0 };
  assert.equal(movedText({ moved: null, original_due: "2027-01-23", deferrals: [], skipped: { reason: s.reason, on: s.on, by_name: "Sam" } }),
    "The one due 23 Jan 2027 was skipped: Off for overhaul (Sam, 20 Jan 2027).");
  const next = { ...VISIT, due: "2027-02-23", last_skipped: s };
  assert.equal(lastSkipText(next), "The one due 23 Jan 2027 was skipped: Off for overhaul (Sam, 20 Jan 2027).");
  assert.match(lastSkipText({ ...next, last_skipped: { ...s, missed: 2 } }), /was skipped, with the 2 after it:/);
  assert.equal(undoLabel(next), "Undo the skip");
  assert.equal(undoLabel({ ...next, work_order: { id: "w", number: 4 } }), null);
});

test("Defer says what's missing, in order", () => {
  const f = newMove();
  assert.equal(deferMissing(VISIT, f, TODAY), "Pick the new date.");
  assert.equal(deferMissing(VISIT, { ...f, to: "2027-01-02" }, TODAY), "Pick today or a later date.");
  assert.equal(deferMissing(VISIT, { ...f, to: "2027-01-23" }, TODAY), "Pick a date after 23 Jan 2027.");
  assert.equal(deferMissing(VISIT, { ...f, to: "2027-02-23" }, TODAY), "Pick a date before 23 Feb 2027, when the next one is due.");
  assert.equal(deferMissing(VISIT, { ...f, to: "2027-01-30", reason: " " }, TODAY), "Say why.");
  assert.equal(deferMissing(VISIT, { ...f, to: "2027-01-30", reason: "Parts" }, TODAY), null);
  assert.deepEqual(deferBody(VISIT, { ...f, to: "2027-01-30", reason: " Parts " }), { to: "2027-01-30", reason: "Parts" });
  assert.deepEqual(moveRange(VISIT, TODAY), { min: "2027-01-24", max: "2027-02-22" });
  assert.deepEqual(moveRange({ ...VISIT, due: "2026-12-20", before: null }, TODAY), { min: TODAY, max: undefined });
});

test("by use, a reading after the one it's due at", () => {
  const v = { ...VISIT, reading: 4000, unit: "hours" };
  const f = { ...newMove(), how: "reading", reason: "Parts" };
  assert.equal(deferMissing(v, f, TODAY), "Enter the new reading.");
  assert.equal(deferMissing(v, { ...f, reading: "4000" }, TODAY), "Enter a reading after 4,000 h.");
  assert.equal(deferMissing(v, { ...f, reading: "4200" }, TODAY), null);
  assert.deepEqual(deferBody(v, { ...f, reading: "4200" }), { to_reading: 4200, reason: "Parts" });
});

test("one a law requires says so, and is ticked first", () => {
  const v = { ...VISIT, law: [{ id: "a", name: "Pressure test", reference: "AS/NZS 3788" }, { id: "b", name: "Relief valve", reference: "" }] };
  const f = { ...newMove(), to: "2027-01-30", reason: "Parts" };
  assert.deepEqual(lawTasks(v), ["Pressure test (AS/NZS 3788)", "Relief valve"]);
  assert.equal(deferMissing(v, f, TODAY), "Tick that it may be deferred first.");
  assert.equal(skipMissing(v, f), "Tick that it may be skipped first.");
  assert.equal(deferMissing(v, { ...f, ok: true }, TODAY), null);
  assert.deepEqual(skipBody(v, { ...f, ok: true }), { reason: "Parts", legal_ok: true });
  assert.equal(lawTasks({ law: Array.from({ length: 7 }, (_, i) => ({ name: `T${i}` })) }).at(-1), "and 2 more");
});

test("what a deferral and a skip will do is said first", () => {
  assert.equal(dueText({ ...VISIT, due: "2027-01-30" }), "Due 30 Jan 2027. It was first due 23 Jan 2027.");
  const job = { ...VISIT, work_order: { id: "w", number: 12 }, on_time_until: "2027-01-26" };
  assert.equal(deferEffect(job), "Job #12 moves with it. Lists and counts go by the new date. On the record it's on time only if it's done by 26 Jan 2027.");
  assert.equal(skipEffect(job), "The one due 23 Jan 2027 isn't held, and counts as missed. The next one is due 23 Feb 2027. Job #12 is cancelled.");
  assert.match(skipEffect({ ...VISIT, skip_misses: 1 }), /1 more has gone by since and is missed with it\./);
  assert.match(skipEffect({ ...VISIT, after_skip: null }), /no date yet/);
  assert.equal(skipBlocked(VISIT), null);
  assert.equal(skipBlocked({ ...job, started: true }), "Job #12 has been started: close it with what was done");
  assert.equal(skippedText(VISIT, { due: "2027-02-23" }), "Skipped the one due 23 Jan 2027. The next is due 23 Feb 2027.");
});

test("a package's visits that have passed since stay due, unless they're skipped too", () => {
  const v = { ...VISIT, kind: "package", due: "2027-01-01", passed: { count: 2, first: "2027-01-02", last: "2027-01-03", after: "2027-01-04" }, work_order: { id: "w", number: 12 } };
  const f = { ...newMove(), reason: "Nobody on site" };
  assert.equal(passedLabel(v), "Skip the 2 since as well");
  assert.equal(skipEffect(v, f), "The one due 1 Jan 2027 isn't held, and counts as missed. Job #12 is cancelled. "
    + "The 2 since (2 Jan 2027 to 3 Jan 2027) are still due: a new work order is raised on the next run.");
  assert.equal(skipEffect(v, { ...f, passed: true }),
    "The one due 1 Jan 2027 and the 2 after it aren't held, and count as missed. The next one is due 4 Jan 2027. Job #12 is cancelled.");
  assert.deepEqual(skipBody(v, f), { reason: "Nobody on site" });
  assert.deepEqual(skipBody(v, { ...f, passed: true }), { reason: "Nobody on site", passed_too: true });
  assert.equal(skippedText(v, { due: "2027-01-04" }, { ...f, passed: true }), "Skipped the one due 1 Jan 2027 and the 2 after it. The next is due 4 Jan 2027.");
  const one = { ...v, passed: { count: 1, first: "2027-01-02", last: "2027-01-02", after: "2027-01-03" }, work_order: null };
  assert.equal(passedLabel(one), "Skip the one since as well");
  assert.match(skipEffect(one), /The one since \(2 Jan 2027\) is still due: /);
  assert.equal(passedLabel(VISIT), "");
  assert.deepEqual(skipBody(VISIT, { ...f, passed: true }), { reason: "Nobody on site" }); // nothing passed to take with it
});

test("cancelling a planned visit's job: it's still due, and when its next job is raised", () => {
  const settings = { notice_days: null, notice_default: 14 };
  assert.equal(stillDueText({ ...VISIT, due: "2027-01-10", settings }, TODAY), "It's still due: a new work order is raised on the next run.");
  assert.equal(stillDueText({ ...VISIT, due: "2027-01-17", settings }, TODAY), "It's still due: a new work order is raised on the next run.");
  assert.equal(stillDueText({ ...VISIT, due: "2027-01-23", settings }, TODAY), "It's still due: a new work order is raised on 9 Jan 2027.");
  assert.equal(stillDueText({ ...VISIT, due: "2027-01-04", settings: { ...settings, notice_days: 0 } }, TODAY), "It's still due: a new work order is raised on 4 Jan 2027.");
  assert.equal(stillDueText(null, TODAY), "It's still due: a new work order is raised on the next run.");
});

test("the day an open visit is held", () => {
  assert.equal(visitHeldOn({ visit_on: "2027-01-01", moved_to: "2027-01-04" }), "2027-01-04");
  assert.equal(visitHeldOn({ visit_on: "2027-01-01" }), "2027-01-01");
  assert.equal(visitHeldOn(null), null);
});

test("notice and non-working days", () => {
  const s = { notice_days: null, notice_default: 14, non_working: null, non_working_there: "stay", working_days_set: false };
  assert.equal(settingsText(s), "Its job is raised 14 days before it's due.");
  assert.equal(settingsText({ ...s, notice_days: 0, working_days_set: true, non_working_there: "after" }),
    "Its job is raised on the day it's due. On a non-working day it moves to the working day after.");
  assert.equal(settingsText({ ...s, notice_days: 1, working_days_set: true, non_working: "stay", non_working_there: "after" }),
    "Its job is raised 1 day before it's due. On a non-working day it stays on its day.");
  const law = { ...s, working_days_set: true, non_working_there: "after", law: [{ id: "t1", name: "Pressure test", reference: "AS/NZS 3788" }] };
  assert.equal(settingsText({ ...law, kind: "task" }),
    "Its job is raised 14 days before it's due. On a non-working day it moves to the working day before: it's required by law, a regulation or a standard.");
  assert.equal(settingsText({ ...law, kind: "package" }),
    "Its job is raised 14 days before it's due. On a non-working day it moves to the working day after, or before when a task required by law, a regulation or a standard is on it.");
  assert.match(settingsText({ ...law, kind: "task", non_working: "stay" }), /it stays on its day\.$/);
  assert.equal(settingsLaw({ ...law, law: [] }), null);
  assert.match(settingsLaw({ ...law, kind: "task" }).text, /^Pressure test \(AS\/NZS 3788\)\. It never moves later: /);
  assert.match(settingsLaw({ ...law, kind: "package" }).title, /^A task on it is required by law/);
  assert.deepEqual(settingsForm({ ...s, notice_days: 30, non_working: "before" }), { notice: "30", moves: "before" });
  assert.deepEqual(settingsBody({ notice: "", moves: "" }), { notice_days: null, non_working: null });
  assert.equal(settingsProblem({ notice: "2.5" }), "Notice is a whole number of days, 0 to 366.");
  assert.equal(settingsProblem({ notice: "" }), null);
  assert.ok(!NON_WORKING.some((o) => o.value === "nearest"));
});

test("one done with another package's visit says whose; one linked to it that stays says why", () => {
  const v = { moved: "joined", original_due: "2027-10-25", due: "2027-11-02", deferrals: [], with: { id: "a", name: "Annual overhaul" } };
  assert.equal(movedText(v), "Due 25 Oct 2027, done with Annual overhaul on 2 Nov 2027.");
  assert.equal(movedFrom(v), "done with Annual overhaul, moved from 25 Oct 2027");
  assert.equal(movedText({ ...v, due: v.original_due }), "Done with Annual overhaul that day.");
  assert.equal(movedFrom({ ...v, due: v.original_due }), "done with Annual overhaul");
  const alone = { moved: null, original_due: "2027-10-25", due: "2027-10-25", deferrals: [], none_in_time: [{ id: "s", name: "Shutdown" }] };
  assert.equal(movedText(alone), "On its own date: Shutdown has no visit before it's due.");
  assert.equal(movedFrom(alone), "on its own date: Shutdown has no visit before it's due");
});
