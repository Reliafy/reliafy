import assert from "node:assert/strict";
import test from "node:test";
import {
  answerText, askedSummary, checklistBody, checklistForm, checklistSummary, formProblem, limitsText, lineRepair, pointsAsked, retyped, rowProblem,
  typedProblem, unansweredLines, withRow, wrongText,
} from "./checklistAnswers.js";

const TASK = {
  checklist: ["Isolate power", "Vibration", "Guard fitted", "Belt"],
  checklist_answers: [
    { text: "Vibration", kind: "number", unit: "mm/s", highest: 4.5, point_id: "mp-1" },
    { text: "Guard fitted", kind: "pass_fail" },
    { text: "Belt", kind: "choice", choices: ["Good, no wear", "Worn"] },
  ],
};

test("a checklist of ticks is sent as its words, as before", () => {
  const form = retyped(checklistForm(null), "Isolate power\n\n Drain 10 L \n");
  assert.deepEqual(checklistBody(form), ["Isolate power", "Drain 10 L"]);
  assert.deepEqual(checklistBody(checklistForm({ checklist: ["Drain"] }), { checklist: ["Drain"] }), ["Drain"]);
  assert.equal(askedSummary(form), "");
});

test("a task's lines open as they are and are sent back the same", () => {
  const form = checklistForm(TASK);
  assert.equal(askedSummary(form), "3 lines ask for more than a tick");
  assert.equal(checklistSummary(form), "4 steps, 3 ask for more than a tick");
  assert.equal(checklistSummary(checklistForm({ checklist: ["Drain"] })), "1 step");
  assert.equal(checklistSummary(checklistForm(null)), "");
  assert.deepEqual(checklistBody(form, TASK), [
    { text: "Isolate power", kind: "tick" }, { text: "Vibration", kind: "number", point_id: "mp-1", highest: 4.5 },
    { text: "Guard fitted", kind: "pass_fail" }, { text: "Belt", kind: "choice", choices: ["Good, no wear", "Worn"] },
  ]);
  // Every line put back to a tick is said, or the server would keep what they asked.
  const ticks = form.rows.reduce((f, _, i) => withRow(f, i, { kind: "tick" }), form);
  assert.deepEqual(checklistBody(ticks, TASK).map((r) => r.kind), ["tick", "tick", "tick", "tick"]);
});

test("correcting a line's words keeps what it asks; taking the line off drops it", () => {
  const form = checklistForm(TASK);
  const typed = retyped(form, TASK.checklist.join("\n").replace("Vibration", "Vibration at the drive end"));
  assert.deepEqual(typed.rows.map((r) => r.kind), ["tick", "number", "pass_fail", "choice"]);
  assert.deepEqual(retyped(form, "Isolate power\nBelt").rows.map((r) => [r.text, r.kind]), [["Isolate power", "tick"], ["Belt", "choice"]]);
  assert.deepEqual(retyped(form, "New first step\n" + form.text).rows.map((r) => r.kind), ["tick", "tick", "number", "pass_fail", "choice"]);
});

test("what's missing in a line is said before it's sent", () => {
  const row = checklistForm({ checklist: ["A"] }).rows[0];
  assert.equal(rowProblem(row), "");
  assert.match(rowProblem({ ...row, kind: "choice", choices: "Good" }), /at least two/);
  assert.match(rowProblem({ ...row, kind: "choice", choices: "Good\ngood" }), /the same/);
  assert.match(rowProblem({ ...row, kind: "number", lowest: "5", highest: "4" }), /above the highest/);
  assert.match(formProblem({ rows: [row, { ...row, kind: "number", lowest: "x" }] }), /numbers/);
});

test("an answer in words, and what's wrong with it", () => {
  const ask = { kind: "number", unit: "mm/s", highest: 4.5 };
  assert.equal(limitsText(ask), "at most 4.5 mm/s");
  assert.equal(limitsText({ lowest: 2, highest: 4, unit: "bar" }), "2 to 4 bar");
  assert.equal(limitsText({ lowest: 2 }), "at least 2");
  assert.equal(wrongText({ ask, answer: { value: 7.2, ok: false } }), "7.2 mm/s is outside its limits: it should be at most 4.5 mm/s.");
  assert.equal(wrongText({ ask, answer: { value: 3, ok: true } }), "");
  assert.equal(wrongText({ ask: { kind: "pass_fail" }, answer: { value: "fail", ok: false } }), "Failed.");
  assert.equal(answerText({ ask: { kind: "pass_fail" }, answer: { value: "pass", ok: true } }), "Passed");
  assert.equal(answerText({ ask }), "");
  assert.equal(typedProblem("7,2x"), "Enter a number.");
  assert.equal(typedProblem(" "), "");
});

test("the lines still without an answer: ticks don't count, nor a line marked not done", () => {
  const wo = {
    lines: [{ task_id: "t1", state: "not_done" }, { task_id: "t2", state: "todo" }],
    checklist: [{ text: "Tick", done: false }, { text: "Guard", ask: { kind: "pass_fail" }, task_id: "t1" },
      { text: "Level", ask: { kind: "number", point_id: "mp-1" }, task_id: "t2" },
      { text: "Belt", ask: { kind: "choice" }, answer: { value: "Good" }, task_id: "t2" }],
  };
  assert.deepEqual(unansweredLines(wo), ["Level"]);
  assert.deepEqual([...pointsAsked(wo)], ["mp-1"]);
  assert.deepEqual(unansweredLines({ checklist: [{ text: "Tick" }] }), []);
});

test("a line's repair job: the one raised, or the finding to raise it from", () => {
  const job = { id: "w2", number: 7, title: "Fix it" };
  assert.deepEqual(lineRepair({}, { key: "k", work_order: job }), { job });
  assert.deepEqual(lineRepair({ follow_ups: [{ key: "check:k", work_order: null }] }, { key: "k" }), { job: null, key: "check:k" });
  assert.equal(lineRepair({ follow_ups: [] }, { key: "k" }), null);
});
