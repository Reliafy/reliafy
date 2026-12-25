import test from "node:test";
import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import {
  NO_RESTARTS, alsoDidMeta, alsoDidOpen, alsoDidSummary, canReplaceMeter, chooseVisit, closeRestarts, comingVisits, correctForm, countFromDone, dueWords,
  earlierUse, hasRestarts, jobKey, lifeSentence, linkChoices, linksBody, linksForm, linksProblem, linksSentence, meterBody, meterForm,
  meterProblem, meterReading, moveOf, openJobLabel, previewBody, replacedWords, restNotes, restartBody, restartForm, restartProblem,
  stepOptions, stillOffered, stillToCancel, tickAlsoDid, tickCancel, lifeBefore, visitChoice,
} from "./restarts.js";

test("when it's due, as a date, a reading or both", () => {
  assert.equal(dueWords({ on: "2027-10-01", at_reading: null }), "1 Oct 2027");
  assert.equal(dueWords({ on: null, at_reading: 10900, unit: "hours" }), "at 10,900 h");
  assert.equal(dueWords({ on: "2027-02-03", at_reading: 10900, unit: "h" }), "at 10,900 h, about 3 Feb 2027");
  assert.equal(dueWords(null), "");
});

test("an overhaul moves the inspection from 23 Jun to 1 Oct", () => {
  assert.deepEqual(moveOf({ before: { on: "2027-06-23" }, after: { on: "2027-10-01" } }), { from: "23 Jun 2027", to: "1 Oct 2027", same: false });
  assert.equal(moveOf({ before: { on: "2027-06-23" }, after: { on: "2027-06-23" } }).same, true);
});

test("a package's visits to come, by hours or by day", () => {
  assert.deepEqual(comingVisits({ coming: [{ hours: 10900, names: ["A"] }, { hours: 11400, names: ["A", "B"] }] }).map((v) => [v.when, v.tasks]),
    [["10,900 h", "A"], ["11,400 h", "A, B"]]);
  assert.equal(comingVisits({ coming: [{ on: "2027-04-10", names: [] }] })[0].when, "10 Apr 2027");
  assert.deepEqual(comingVisits({}), []);
});

const SEAL = {
  limit: "2028-11-23", needs_choice: true, choice: null, days_late: 30, own_job: "2028-11-23",
  before: { on: "2027-12-23" }, after: { on: "2028-12-23" }, words: "",
};
test("the seal's choice: its own job, wait 30 days, or do it again", () => {
  const c = visitChoice(SEAL);
  assert.equal(c.label, "Its limit is 23 Nov 2028, and no visit is on time for it");
  assert.equal(c.value, "own_job");
  assert.deepEqual(c.options.map((o) => o.label), [
    "Give it its own job on 23 Nov 2028", "Wait for the 23 Dec 2028 visit, 30 days after its limit", "Do it again on the 23 Dec 2027 visit"]);
  assert.equal(visitChoice({ ...SEAL, needs_choice: false }), null);
  assert.equal(visitChoice({ ...SEAL, needs_choice: false, choice: "wait" }).value, "wait");
  assert.equal(visitChoice(null), null);
  assert.deepEqual(visitChoice({ needs_choice: true, limit_reading: 10900, after: { hours: 11000 } }).options.map((o) => o.label),
    ["Give it its own job at 10,900 h", "Wait for the 11,000 h visit"]);
});

const JOB = { work_order_id: "w1", task_id: null, number: 41, title: "Inspect engine", tasks: ["Inspect engine"], started: false };
const LINE = { ...JOB, work_order_id: "w2", task_id: "t1", number: 44, title: "Yearly visit", tasks: ["Check pump"], started: true };
test("open jobs: cancel one, or take a line off", () => {
  assert.equal(openJobLabel(JOB), "Cancel #41, Inspect engine");
  assert.equal(openJobLabel(LINE), "Take Check pump off #44, Yearly visit (work on it has started)");
  assert.notEqual(jobKey(JOB), jobKey(LINE));
});

test("an ordinary close sends nothing new", () => {
  assert.equal(closeRestarts(NO_RESTARTS), undefined);
  assert.deepEqual(previewBody({ actions: [], on: "2027-04-01" }, NO_RESTARTS), { actions: [], on: "2027-04-01", not_done: [] });
});

test("ticks, choices and the jobs to cancel go with the close, and with its preview", () => {
  let v = tickAlsoDid(NO_RESTARTS, "t9", true);
  v = chooseVisit(v, "t2", "wait");
  v = tickCancel(v, JOB, true);
  assert.deepEqual(closeRestarts(v), { also_did: ["t9"], choices: { t2: "wait" }, cancel: [{ work_order_id: "w1", task_id: null }] });
  assert.deepEqual(previewBody({ actions: [], on: "d", not_done: [] }, v).restarts, closeRestarts(v));
  assert.equal(closeRestarts(tickCancel(chooseVisit(tickAlsoDid(NO_RESTARTS, "t9", false), "t2", "wait"), JOB, false)).cancel, undefined);
  assert.deepEqual(NO_RESTARTS, { also_did: [], choices: {}, cancel: [], from_done: [] });
});

test("ticks the preview no longer offers go", () => {
  const v = { also_did: ["a", "b"], choices: {}, cancel: [{ work_order_id: "w1", task_id: null }], from_done: [] };
  const same = stillOffered(v, { also_did: [{ id: "a" }, { id: "b" }], open_jobs: [JOB] });
  assert.equal(same, v);
  assert.deepEqual(stillOffered(v, { also_did: [{ id: "a" }], open_jobs: [] }), { also_did: ["a"], choices: {}, cancel: [], from_done: [] });
  // An answer that couldn't work the close out says nothing about its jobs.
  assert.equal(stillOffered(v, { also_did: [{ id: "a" }, { id: "b" }], open_jobs: [], error: "Which way did it fail?" }), v);
});

test("this also did: what each planned task is, and when the list opens", () => {
  const row = { id: "t", name: "Check pump", subject: { id: "p2", name: "Pump" }, next: { on: "2027-06-23" }, package: { id: "k", name: "Yearly visit" } };
  assert.equal(alsoDidMeta(row, "p1"), "due 23 Jun 2027 · Pump · in Yearly visit");
  assert.equal(alsoDidMeta({ ...row, package: null, next: {} }, "p2"), "");
  const many = [1, 2, 3, 4].map((id) => ({ id }));
  assert.equal(alsoDidOpen({ type: "corrective" }, many), true);
  assert.equal(alsoDidOpen({ type: "preventive" }, many), false);
  assert.equal(alsoDidSummary(many, []), "4 planned tasks here aren't on this job");
  assert.equal(alsoDidSummary([row], []), "1 planned task here isn't on this job");
  assert.equal(alsoDidSummary(many, [row]), "1 ticked");
});

test("what stays as it is, and why", () => {
  assert.deepEqual(restNotes({ quiet: [{ task: { name: "Overhaul" }, why: "not_done" }], kept: [{ name: "Statutory test" }],
    skipped: [{ name: "Oil", why: "it was done on 2 Apr 2027." }] }),
  ["Overhaul restarts nothing this time: it's marked not done.", "Statutory test keeps its dates.", "Oil isn't restarted: it was done on 2 Apr 2027."]);
  assert.deepEqual(restNotes({ kept: ["A", "B", "C", "D", "E"].map((name) => ({ name })) }), ["A, B, C and 2 more keep their dates."]);
  assert.deepEqual(restNotes({ kept: ["A", "B", "C"].map((name) => ({ name })) }), ["A, B and C keep their dates."]);
  assert.equal(hasRestarts({ restarted: [] }), false);
  assert.equal(hasRestarts({ restarted: [{}] }), true);
});

test("what the law requires stays as it is: one line for its tasks, one for each package with some in it", () => {
  const task = (name) => ({ kind: "task", name, by_law: true, why: "Required by law: it keeps its dates until it's done." });
  const visit = { kind: "package", name: "Yearly visit", by_law: true,
    why: "It has a task required by law, Pressure test: it keeps its dates until that is done." };
  assert.deepEqual(restNotes({ kept: [task("Vessel certificate"), { kind: "task", name: "Oil" }, visit] }), [
    "Oil keeps its dates.",
    "Vessel certificate isn't restarted. Required by law: it keeps its dates until it's done.",
    "Yearly visit isn't restarted. It has a task required by law, Pressure test: it keeps its dates until that is done."]);
  assert.deepEqual(restNotes({ kept: ["A", "B", "C", "D"].map(task) }),
    ["A, B, C and 1 more aren't restarted. Required by law: they keep their dates until they're done."]);
  assert.equal(hasRestarts({ restarted: [], kept: [visit] }), true);
});

test("the visits a package can restart at", () => {
  const steps = { length: 4, steps: [{ step: 1, tasks: [{ name: "A" }] }, { step: 2, tasks: [{ name: "A" }, { name: "B" }] }, { step: 3, tasks: [] }] };
  assert.deepEqual(stepOptions(steps).map((o) => o.label), ["Step 1 of 4: A", "Step 2 of 4: A, B", "Step 3 of 4: nothing due"]);
  assert.deepEqual(stepOptions({ length: 1, steps: [{ step: 1, tasks: [] }] }), []);
  assert.deepEqual(stepOptions(null), []);
});

test("a restart by hand: what's missing, and what's sent", () => {
  const f = restartForm("2027-04-01");
  assert.equal(restartProblem(f), "Say why it's restarted.");
  assert.equal(restartProblem(f, { reasonNeeded: false }), null);
  assert.equal(restartProblem({ ...f, on: "" }), "Pick the day it counts from.");
  assert.equal(restartProblem({ ...f, by: "reading" }), "Enter the reading it counts from.");
  assert.equal(restartProblem({ ...f, by: "reading", reading: "x" }), "The reading is a number, 0 or more.");
  assert.deepEqual(restartBody("package", "k", { ...f, by: "reading", reading: "10,400", step: "2", reason: " Swapped " }),
    { kind: "package", id: "k", reason: "Swapped", reading: 10400, step: 2 });
  assert.deepEqual(restartBody("task", "t", { ...f, step: "2", cancel: [{ work_order_id: "w1" }] }, { preview: true }),
    { kind: "task", id: "t", reason: "", on: "2027-04-01", cancel: [{ work_order_id: "w1" }], dry_run: true });
});

// The dialog's form has none of a close's other ticks: asking about those lost the whole page as its preview came back.
test("a restart by hand: jobs ticked to cancel that are no longer offered go", () => {
  const f = tickCancel(restartForm("2027-04-01"), JOB, true);
  assert.equal(f.cancel.length, 1);
  assert.deepEqual(stillToCancel(f.cancel, { open_jobs: [JOB] }), f.cancel);
  assert.deepEqual(stillToCancel(f.cancel, { open_jobs: [] }), []);
  assert.equal(stillToCancel(f.cancel, { open_jobs: [], error: "Pick a day." }), f.cancel);
  assert.deepEqual(stillToCancel([], null), []);
});

const DATA = {
  task: { id: "t0", name: "Overhaul engine" }, links: [{ kind: "task", id: "t1", name: "Inspect engine", subject: { name: "Engine" } }],
  everything: false, on_problem: false, on_not_done: false, asset: { id: "p", name: "Generator" },
  candidates: { tasks: [{ id: "t1", name: "Inspect engine", subject: { name: "Engine" } }, { id: "t2", name: "Change oil", subject: { name: "Engine" } }],
    packages: [{ id: "k1", name: "Quarterly service", subject: { name: "Generator" }, cadence: "every 3 months" }] },
};
test("what finishing a task restarts, in words and as sent", () => {
  assert.equal(linksSentence(DATA), "Finishing it restarts Inspect engine.");
  assert.equal(linksSentence({ ...DATA, links: [] }), "Finishing it restarts nothing else.");
  assert.equal(linksSentence({ ...DATA, links: [...DATA.links, { name: "Change oil" }], on_problem: true }),
    "Finishing it restarts Inspect engine and Change oil, also when it finds a problem.");
  assert.equal(linksSentence({ ...DATA, everything: true, on_problem: true, on_not_done: true }),
    "Finishing it restarts everything on Generator, also when it finds a problem or when it's marked not done.");
  const f = linksForm(DATA);
  assert.deepEqual(linksBody({ ...f, picked: [...f.picked, "package:k1"], onProblem: true }),
    { links: [{ kind: "task", id: "t1" }, { kind: "package", id: "k1" }], everything: false, on_problem: true, on_not_done: false });
  assert.deepEqual(linksBody({ ...f, what: "none", onProblem: true }), { links: [], everything: false, on_problem: false, on_not_done: false });
  assert.equal(linksProblem({ ...f, picked: [] }), "Pick at least one task or package.");
  assert.equal(linksProblem({ ...f, what: "none", picked: [] }), null);
});

test("the tasks and packages to pick from, found by name or place", () => {
  assert.deepEqual(linkChoices(DATA, "oil eng").tasks.map((x) => x.name), ["Change oil"]);
  assert.equal(linkChoices(DATA).packages[0].meta, "Generator · every 3 months");
  // One required by law says so beside its tick box; the rest say nothing.
  const note = "Required by law. A restart doesn't record it as done.";
  const [first, ...rest] = DATA.candidates.tasks;
  const rows = linkChoices({ ...DATA, candidates: { ...DATA.candidates, tasks: [{ ...first, note }, ...rest] } }).tasks;
  assert.deepEqual(rows.map((x) => x.note), [note, ...rest.map(() => "")]);
  // One linked earlier that isn't on the asset any more can still be unticked.
  assert.ok(linkChoices({ ...DATA, links: [...DATA.links, { kind: "task", id: "t7", name: "Old task" }] }).tasks.some((x) => x.key === "task:t7"));
});

test("a meter replaced at 9,000 h, the new one reading 3 h: 9,003 h", () => {
  const point = { kind: "counter", unit: "h", reading: 9000 };
  const f = meterForm(point, "2026-12-23");
  assert.equal(f.last, "9000");
  assert.equal(meterProblem(f), null);
  assert.equal(lifeSentence({ ...f, first: "3" }, "h"), "9,000 h so far and 3 h on the new meter: 9,003 h in all.");
  assert.deepEqual(meterBody({ ...f, first: "3" }), { last_reading: 9000, first_reading: 3, started_at: 0, on: "2026-12-23", note: "" });
  // A second-hand meter counts only what it's run here.
  const used = { ...f, first: "1,203", used: true, started: "1,200" };
  assert.equal(lifeSentence(used, "h"), "9,000 h so far and 3 h on the new meter: 9,003 h in all.");
  assert.match(meterProblem({ ...used, first: "1,100" }), /can't have read more/);
  assert.equal(meterProblem({ ...f, last: "" }), "Enter the old meter's last reading.");
});

test("a counter on its second meter", () => {
  const row = { id: "x", on: "2026-12-23", last_reading: 9000, first_reading: 3, started_at: 0, life: 9003 };
  const point = { kind: "counter", unit: "h", reading: 9050, meter: { reading: 50, since: "2026-12-23", replaced: [row] } };
  assert.equal(meterReading(point), 50);
  assert.equal(earlierUse(point), 9000);
  assert.equal(lifeBefore(row), 0);
  assert.equal(lifeSentence({ ...meterForm(point, "2027-06-01"), first: "0" }, "h", earlierUse(point)), "9,050 h so far and 0 h on the new meter: 9,050 h in all.");
  assert.equal(replacedWords(row, "h"), "Replaced 23 Dec 2026: the old one stopped at 9,000 h, the new one first read 3 h.");
  const fix = { ...correctForm(row), last: "9,010" };
  assert.equal(meterProblem(fix, { correcting: true }), "Say why it's corrected.");
  assert.deepEqual(meterBody({ ...fix, reason: "Misread" }, { correcting: true }), { last_reading: 9010, first_reading: 3, started_at: 0, reason: "Misread" });
  assert.equal(canReplaceMeter(point), true);
  assert.equal(canReplaceMeter({ ...point, retired: true }), false);
  assert.equal(canReplaceMeter({ kind: "condition" }), false);
});

test("each call uses the method its route takes", async () => {
  const text = await readFile(new URL("./api/maintenance/restarts.js", import.meta.url), "utf8");
  const helper = (name) => text.match(new RegExp(`function ${name}\\([^]*?return (\\w+)\\(`))[1];
  assert.deepEqual(["setTaskRestarts", "correctMeterReplaced", "recordMeterReplaced", "restartSchedule", "previewClose",
    "undoMeterReplaced", "getTaskRestarts"].map(helper),
  ["putJson", "patchJson", "postJson", "postJson", "postJson", "postJson", "request"]);
});

test("a task it also did that a law requires: counted from the day it was done while that's still asked", () => {
  const v = countFromDone(tickAlsoDid(tickAlsoDid(NO_RESTARTS, "a", true), "b", true), "a", true);
  assert.deepEqual(previewBody({ actions: [], on: "d" }, v), { actions: [], on: "d", not_done: [], restarts: { also_did: ["a", "b"] }, count_from_done: ["a"] });
  const shown = { also_did: [{ id: "a" }, { id: "b" }], later: [{ task_id: "a" }], open_jobs: [] };
  assert.equal(stillOffered(v, shown), v);
  assert.deepEqual(stillOffered(v, { ...shown, later: [] }).from_done, []); // done on another day: its date isn't late
  assert.deepEqual(tickAlsoDid(v, "a", false).from_done, []);
  assert.deepEqual(countFromDone(v, "a", false).from_done, []);
  assert.equal("count_from_done" in previewBody({ actions: [], on: "d" }, NO_RESTARTS), false);
});
