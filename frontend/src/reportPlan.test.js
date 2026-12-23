import test from "node:test";
import assert from "node:assert/strict";
import { formFromTask } from "./howOften.js";
import { newRcmHow } from "./rcmHowOften.js";
import {
  freeActions, modeInRcm, planActions, planOutcome, planWas, planWho, proposalBody, proposalChange, proposalWhy, taskKinds, taskOption,
} from "./reportPlan.js";

const TODAY = "2026-12-23";
const SEAL = { id: "t1", name: "Replace the seal", interval: 12, unit: "months" };
const PLAN = { kind: "interval", state: "proposed", about: { id: "t1", name: "Replace the seal" }, from: "every 12 months", to: "every 6 months",
  proposed: { on: "2026-12-23", by: "Sam" }, made: null };

test("a task's new timing, a new task and a new decision, as the server takes them", () => {
  const how = { ...formFromTask(SEAL), every: "6" };
  assert.deepEqual(proposalChange({ kind: "interval", task: SEAL, how }, TODAY),
    { task_id: "t1", interval: 6, unit: "months", also_interval: 0, also_unit: null, rule: null, start: "" });
  const weekly = { ...newRcmHow({ interval_unit: "weeks" }), every: "1" };
  assert.deepEqual(proposalChange({ kind: "task", modeId: "m1", how: weekly, name: " Look for a leak ", outcome: "on_condition", first: "2027-01-04" }, TODAY),
    { failure_mode_id: "m1", add_task: { name: "Look for a leak", outcome: "on_condition", interval: 1, unit: "weeks", start: "2027-01-04" } });
  const answer = { consequence: "operational", decision: { outcome: "rtf", rtf_basis: "random" } };
  assert.deepEqual(proposalChange({ kind: "decision", modeId: "m1", answer }, TODAY), { failure_mode_id: "m1", ...answer });
});

test("it goes on an open action that proposes nothing yet, or on a new one", () => {
  const change = { task_id: "t1", interval: 6 };
  assert.deepEqual(proposalBody(change, { actionId: "a1", owner: "Priya", due: "2027-01-15" }), { change, action_id: "a1" });
  assert.deepEqual(proposalBody(change, { owner: " Priya ", due: "2027-01-15" }), { change, owner: "Priya", due: "2027-01-15" });
  const report = { actions: [{ id: "a", status: "open" }, { id: "b", status: "done" }, { id: "c", status: "open", plan: PLAN }] };
  assert.deepEqual(freeActions(report).map((a) => a.id), ["a"]);
  assert.deepEqual(planActions(report).map((a) => a.id), ["c"]);
});

test("what's missing is said", () => {
  const how = { ...newRcmHow({ interval_unit: "weeks" }), every: "1" };
  assert.equal(proposalWhy({ kind: "interval", taskId: "" }), "Choose the task.");
  assert.equal(proposalWhy({ kind: "task", outcome: "", name: "x", how }), "Choose the kind of task.");
  assert.equal(proposalWhy({ kind: "task", outcome: "on_condition", name: " ", how }), "Name the task.");
  assert.equal(proposalWhy({ kind: "task", outcome: "on_condition", name: "Look", how: { ...how, every: "" } }), "Say how often: a number more than 0.");
  assert.equal(proposalWhy({ kind: "task", outcome: "on_condition", name: "Look", how }), null);
  assert.equal(proposalWhy({ kind: "decision" }), null);
});

test("failure finding is offered for a hidden failure only", () => {
  assert.deepEqual(taskKinds({ hidden: false, consequence: "operational" }).map((k) => k.id), ["on_condition", "fixed_interval"]);
  assert.equal(taskKinds({ hidden: true }).length, 3);
});

test("a report's change says now and after, who, and what came of it", () => {
  assert.deepEqual(planWas(PLAN), { about: "Replace the seal", now: "Every 12 months", after: "Every 6 months" });
  assert.equal(planWho(PLAN), "Proposed 23 Dec 2026 by Sam");
  assert.deepEqual(planOutcome(PLAN), []);
  const made = { ...PLAN, state: "made", made: { on: "2027-01-04", by: "Ana" } };
  assert.equal(planWho(made), "Made 4 Jan 2027 by Ana");
  const task = { id: "t1", name: "Replace the seal", how_often: "every 6 months", last_done: null, done_since: false, retired: false };
  assert.equal(planOutcome({ ...made, tasks: [task] })[0].text, "Every 6 months now. Not done since.");
  assert.equal(planOutcome({ ...made, tasks: [{ ...task, done_since: true, last_done: "2027-06-23" }] })[0].text, "Every 6 months now. Done since, last on 23 Jun 2027.");
  assert.equal(planOutcome({ ...made, tasks: [{ ...task, retired: true }] })[0].text, "Not in the plan any more.");
  assert.equal(planOutcome({ ...made, kind: "decision", tasks: [] })[0].text, "No task is scheduled for it.");
});

test("a failure mode is found wherever it sits in its position's RCM", () => {
  const at = (where) => modeInRcm({ positions: [{ unassigned: [], functions: [{ modes: [], failures: [{ modes: [] }] }], ...where }] }, "m1");
  assert.ok(at({ unassigned: [{ id: "m1" }] }));
  assert.ok(at({ functions: [{ modes: [{ id: "m1" }], failures: [] }] }));
  assert.ok(at({ functions: [{ failures: [{ modes: [{ id: "m1" }] }] }] }));
  assert.equal(at({}), null);
  assert.equal(taskOption({ ...SEAL, rule_text: null }), "Replace the seal, every 12 months");
});
