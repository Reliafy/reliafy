import test from "node:test";
import assert from "node:assert/strict";
import {
  Cancelled, askWords, changeMissing, decisionTouches, fixBody, fixChoices, lawAsked, modesNote, openingAnswer, settleBodies, skippedVisit, startFix, takesOff, taskFacts, timingChange, toAsk,
  totalFacts, totalsNote, withFixes,
} from "./taskImpact.js";
import { saveErrorText } from "./confirm.js";
import { sendErrorText } from "./components/ui/useSendOnce.js";

const PKG = { id: "p1", name: "500 hour service", every_nth: 1, visits: "every visit", visited: "every 500 hours" };
const JOB = { id: "w1", number: 12, started: false, needed: false, can_take_off: true, taken_off: false, alone: false, text: "Work order #12 hasn't started." };
// Oil made 1,000 h in a 500 h package, on an open work order.
const OIL = {
  task: { id: "oil", name: "Change the oil" }, what: "changed",
  before: { how_often: "every 500 hours", unit: "hours", next_due: "2026-12-28", times: 8, package: PKG },
  after: { how_often: "every 1,000 hours", unit: "hours", next_due: "2026-12-28", times: 8, package: PKG },
  fit: { kind: "more_often", text: "It's wanted every 1,000 hours…" },
  fixes: [{ do: "every_nth", every_nth: 2, text: "Do it on every 2nd visit", gives: "every 1,000 hours", suggested: true },
    { do: "move", package_id: "p2", every_nth: 1, text: "Move it to 1,000 hour service", gives: "every 1,000 hours" },
    { do: "own", text: "Take it out of the package", gives: "every 1,000 hours", next_due: "2027-02-11" }],
  jobs: [JOB], modes: [],
};

test("only a change to a task's timing is asked about", () => {
  const task = { interval: 500, unit: "hours", rule: null };
  assert.equal(timingChange("t", { name: "Change the oil", outcome: "fixed_interval" }), null);
  assert.deepEqual(timingChange("t", { name: "x", interval: 1000, unit: "hours" }, task), { task_id: "t", interval: 1000, unit: "hours" });
  // A form that sends every field back, unchanged, asks nothing.
  assert.equal(timingChange("t", { name: "New name", interval: 500, unit: "hours", also_interval: 0, also_unit: null, rule: null, start: "", season: null, excluding: null }, task), null);
  const ruled = { interval: 1, unit: "years", rule: { nth: 1, kind: "yearly", every: 1, month: 9, weekday: "Monday" } };
  assert.equal(timingChange("t", { interval: 1, unit: "years", rule: { kind: "yearly", every: 1, month: 9, weekday: "Monday", nth: 1 } }, ruled), null);
  assert.ok(timingChange("t", { interval: 500, unit: "hours", trigger: null }, task)); // sent only when it changed
  assert.ok(timingChange("t", { start: "2027-01-04" }, task));
  // What the next one counts from is only sent when it changed, and moves its dates like the rest.
  assert.deepEqual(timingChange("t", { name: "x", interval: 500, unit: "hours", counts_from: "plan" }, task), { task_id: "t", interval: 500, unit: "hours", counts_from: "plan" });
  // Changed from a failure mode's decision: the change says which.
  assert.deepEqual(timingChange("t", { interval: 1000 }, null, "fm"), { task_id: "t", failure_mode_id: "fm", interval: 1000 });
});

test("a decision is asked about when it changes or drops a task it has", () => {
  const oil = { id: "oil", interval: 500, unit: "hours" };
  const ref = { tasks: [oil], decision: { outcome: "fixed_interval", interval: 500, interval_unit: "hours", task_id: "oil" } };
  const same = { outcome: "fixed_interval", task: "Change the oil", interval: 500, interval_unit: "hours", evidence: { type: "report", id: "r" } };
  assert.equal(decisionTouches(ref, same), false);
  assert.equal(decisionTouches(ref, { ...same, interval: 1000 }), true);
  assert.equal(decisionTouches(ref, { ...same, rule: { kind: "yearly" } }), true);
  assert.equal(decisionTouches(ref, { outcome: "rtf", rtf_basis: "uneconomic" }), true);
  assert.equal(decisionTouches(ref, null), true);
  assert.equal(decisionTouches(ref, undefined), false); // only the consequence
  // Another task beside it, by its task: nothing it has changes.
  assert.equal(decisionTouches(ref, { outcomes: [{ outcome: "fixed_interval", task_id: "oil" }, { outcome: "on_condition", task: "Look", interval: 1, interval_unit: "weeks" }] }), false);
  // One of two taken off.
  const two = { tasks: [oil, { id: "look", interval: 1, unit: "weeks" }], decision: { outcomes: [{ outcome: "fixed_interval", task_id: "oil" }, { outcome: "on_condition", task_id: "look" }] } };
  assert.equal(decisionTouches(two, { outcomes: [{ outcome: "fixed_interval", task_id: "oil" }] }), true);
  assert.equal(decisionTouches({ tasks: [] }, { outcome: "rtf" }), false);
});

test("nothing is asked where the package still suits it and its work orders still want it", () => {
  assert.deepEqual(toAsk(null), []);
  assert.deepEqual(toAsk({ tasks: [{ ...OIL, fit: null, fixes: [], jobs: [{ ...JOB, needed: true }] }] }), []);
  assert.equal(toAsk({ tasks: [OIL] }).length, 1);
  // A started work order keeps the line, and says so.
  assert.equal(toAsk({ tasks: [{ ...OIL, fit: null, fixes: [], jobs: [{ ...JOB, started: true, can_take_off: false }] }] }).length, 1);
});

test("the fixes offered, the one the server suggests picked", () => {
  assert.deepEqual(fixChoices(OIL).map((c) => c.label),
    ["Do it on every 2nd visit", "Move it to 1,000 hour service", "Take it out of the package", "Leave it as it is in “500 hour service”"]);
  assert.equal(fixChoices(OIL)[2].hint, "every 1,000 hours, next due 11 Feb 2027");
  const late = { ...OIL, fixes: [{ do: "own", text: "Take it out of the package", gives: "every 13 months", next_due: "2026-02-02", overdue: true }] };
  assert.equal(fixChoices(late)[0].hint, "every 13 months, overdue since 2 Feb 2026");
  const planned = { ...OIL, fixes: [{ ...OIL.fixes[2], counts_from: "plan" }] };
  assert.equal(fixChoices(planned)[0].hint, "every 1,000 hours, next due 11 Feb 2027, counted from the plan's dates");
  assert.equal(startFix(OIL), "0");
  assert.equal(startFix({ ...OIL, fixes: OIL.fixes.slice(1) }), "");
  assert.equal(fixChoices(OIL)[3].hint, "every 500 hours");
  assert.deepEqual(fixBody(OIL, "0"), { do: "every_nth", every_nth: 2 });
  assert.deepEqual(fixBody(OIL, "1"), { do: "move", every_nth: 1, package_id: "p2" });
  assert.equal(fixBody(OIL, ""), null);
  assert.deepEqual(withFixes({ task_id: "oil", interval: 1000 }, [OIL], { oil: "0" }),
    [{ task_id: "oil", interval: 1000 }, { task_id: "oil", package: { do: "every_nth", every_nth: 2 }, take_off: ["w1"] }]);
  assert.equal(withFixes([{ task_id: "a" }, { task_id: "b" }], [OIL], { oil: "" }, { w1: false }).length, 2);
});

test("asked for more often than its package visits: what gives that is picked, and leaving it says it doesn't", () => {
  const rare = { ...OIL, after: { ...OIL.after, how_often: "every 250 hours" }, fit: { kind: "less_often", text: "It's wanted every 250 hours…" },
    fixes: [{ do: "own", text: "Take it out of the package", gives: "every 250 hours", next_due: "2027-01-12", suggested: true }] };
  assert.equal(startFix(rare), "0");
  assert.deepEqual(fixBody(rare, "0"), { do: "own" });
  assert.deepEqual(fixChoices(rare).map((c) => c.hint), ["every 250 hours, next due 12 Jan 2027", "every 500 hours: less often than every 250 hours"]);
});

test("a task never recorded as done says the day it's counted to, not a dash beside a fix with a date", () => {
  const row = { ...OIL, after: { ...OIL.after, next_due: null, next_at_reading: null, next_counted: "2027-01-12" } };
  assert.equal(taskFacts(row, 12).find((r) => r.label === "Next due").after, "12 Jan 2027, counted from the day it was added");
});

test("a visit that has passed and is still to do is late, before and after", () => {
  const owed = { ...OIL, before: { ...OIL.before, next_due: "2026-09-01", late: true }, after: { ...OIL.after, next_due: "2026-10-01" } };
  const row = taskFacts(owed, 12).find((r) => r.label === "Next due");
  assert.deepEqual([row.now, row.after], ["1 Sep 2026, late", "1 Oct 2026"]);
});

test("the question opens on the answer with its fix picked, read until the lines that come off agree", async () => {
  const job = (needed) => ({ id: "w1", number: 1, needed, can_take_off: true, taken_off: false });
  const answer = (needed) => ({ tasks: [{ ...OIL, jobs: [job(needed)] }] });
  const asked = [];
  // The change alone doesn't want it on the work order; on every 2nd visit it's still due on this one.
  const at = await openingAnswer({ task_id: "oil", interval: 1000 }, answer(false), async (x) => { asked.push(x); return answer(true); });
  assert.deepEqual(asked.map((x) => x[1]), [
    { task_id: "oil", package: { do: "every_nth", every_nth: 2 }, take_off: ["w1"] },
    { task_id: "oil", package: { do: "every_nth", every_nth: 2 } },
  ]);
  assert.equal(at.key, JSON.stringify(asked[1]));
  assert.equal(at.out.tasks[0].jobs[0].needed, true);
  // It can't be read: it opens on the change's own figures and tries again.
  const off = await openingAnswer({ task_id: "oil" }, answer(false), async () => { throw new Error("offline"); });
  assert.equal(off.key, null);
  assert.equal(off.out.tasks[0].jobs[0].needed, false);
});

test("a line comes off a work order that doesn't want it, unless the person says otherwise", () => {
  assert.equal(takesOff(JOB), true);
  assert.equal(takesOff({ ...JOB, needed: true }), false);
  assert.equal(takesOff({ ...JOB, needed: true }, { w1: true }), true);
  assert.equal(takesOff({ ...JOB, can_take_off: false }, { w1: true }), false);
  // Read again with the line off: it stays picked, and can be put back.
  const off = { ...JOB, can_take_off: false, taken_off: true };
  assert.ok(takesOff(off) && !takesOff(off, { w1: false }) && takesOff({ ...off, needed: true }, { w1: true }));
  assert.deepEqual(settleBodies([OIL], { oil: "0" }, {}), [{ task_id: "oil", package: { do: "every_nth", every_nth: 2 }, take_off: ["w1"] }]);
  assert.deepEqual(settleBodies([OIL], { oil: "" }, { w1: false }), []);
});

test("a line off a visit it's still due on skips it, and one a law requires is ticked first", () => {
  const skips = { ...JOB, skips: "2027-01-10", by_law: false };
  assert.equal(skippedVisit(skips), "Its visit on 10 Jan 2027 is then skipped.");
  assert.equal(skippedVisit(skips, { w1: false }), ""); // it stays on
  assert.equal(skippedVisit(JOB), "");
  const row = (job) => ({ ...OIL, jobs: [job] });
  const law = row({ ...skips, by_law: true });
  assert.ok(lawAsked(law) && !lawAsked(law, { w1: false }) && !lawAsked(row(skips)));
  assert.equal(changeMissing([row(skips)], {}, {}), null);
  assert.equal(changeMissing([law], {}, {}), "Tick that it may be skipped first.");
  assert.equal(changeMissing([OIL, law], {}, {}), "Tick that “Change the oil” may be skipped first.");
  assert.equal(changeMissing([law], {}, { oil: true }), null);
  const body = { task_id: "oil", take_off: ["w1"] };
  assert.deepEqual(settleBodies([law], { oil: "" }, {}), [body]); // the figures are read without it
  assert.deepEqual(settleBodies([law], { oil: "" }, {}, { oil: true }), [{ ...body, legal_ok: true }]);
  assert.deepEqual(settleBodies([row(skips)], { oil: "" }, {}, { oil: true }), [body]);
});

test("a task before and after, in rows", () => {
  const halved = { ...OIL, after: { ...OIL.after, times: 4, package: { ...PKG, visits: "every 2nd visit" } } };
  assert.deepEqual(taskFacts(halved, 12).map((r) => [r.label, r.now, r.after]), [
    ["How often", "Every 500 hours", "Every 1,000 hours"],
    ["Done on", "500 hour service, every visit", "500 hour service, every 2nd visit"],
    ["Next due", "28 Dec 2026", "28 Dec 2026"],
    ["In the next 12 months", "8 times", "4 times"],
  ]);
  // What the next one counts from is a row only when it changes.
  const counted = (now, after) => taskFacts({ ...OIL, before: { ...OIL.before, counts_from: now }, after: { ...OIL.after, counts_from: after } }, 12).slice(2, -2);
  assert.deepEqual(counted("The plan's dates", "The plan's dates"), []);
  assert.deepEqual(counted("The day it was done", "The plan's dates"), [{ label: "The next one counts from", now: "The day it was done", after: "The plan's dates" }]);
  const gone = taskFacts({ ...OIL, what: "retired", after: null }, 12);
  assert.deepEqual(gone.map((r) => r.after), ["Retired", "–", "None"]);
});

test("the work before and after, with what it leaves out", () => {
  const out = { totals: { before: { hours: 16, cost: 1920, no_dates: [], no_cost: [] }, after: { hours: 8, cost: 1200, no_dates: [], no_cost: ["Look"] } }, counts: { same_visits: 1 } };
  assert.deepEqual(totalFacts(out, (v) => `$${v}`), [{ label: "Labour", now: "16 h", after: "8 h" }, { label: "Cost", now: "$1920", after: "$1200" }]);
  assert.equal(totalsNote(out), "Labour and cost count the other task on the same visits. No cost set: Look.");
  assert.deepEqual(totalFacts(null, String), []);
});

test("the dialog names the task, and closing it says nothing", () => {
  assert.equal(askWords([OIL]).title, "Change how often “Change the oil” is done?");
  assert.equal(askWords([OIL, OIL]).title, "Change 2 tasks?");
  assert.equal(saveErrorText(new Cancelled()), "");
  assert.equal(sendErrorText(new Cancelled()), null);
});

test("the other failure modes a task is done for are named, or all of them where the change names none", () => {
  const row = { after: {}, modes: [{ id: "a", text: "Bearings wear" }] };
  assert.equal(modesNote(row, true), "It's also done for Bearings wear, so it changes there too.");
  assert.equal(modesNote(row), "It's done for Bearings wear: that decision changes with it.");
  assert.match(modesNote({ ...row, modes: [{ text: "A" }, { text: "B" }] }), /^It's done for A, B: those decisions change/);
  assert.equal(modesNote({ ...row, after: null }), "");
  assert.equal(modesNote({ after: {}, modes: [] }, true), "");
});
