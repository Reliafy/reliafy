import test from "node:test";
import assert from "node:assert/strict";
import { decisionTiming, isCalculated, newRcmHow, rcmHowProblem, rcmTaskBody, rcmUnits, seasonSummary, takesFirstDate, timingWords, withCalculated } from "./rcmHowOften.js";
import { formFromTask } from "./howOften.js";

const TODAY = "2026-12-23";
const SEPTEMBER = { kind: "yearly", every: 1, month: 9, weekday: "Monday", nth: 1 };

test("a decision's new task takes any timing a task can", () => {
  const plain = { ...newRcmHow({ interval_unit: "months" }), every: "6" };
  assert.deepEqual(decisionTiming(plain, TODAY), { interval: 6, interval_unit: "months" }); // as it always was
  const rule = { ...plain, type: "rule", step: "years:1", month: "9", pattern: "nth", weekday: "Monday", nth: "1" };
  assert.deepEqual(decisionTiming(rule, TODAY), { interval: 1, interval_unit: "years", rule: { ...SEPTEMBER, anchor: TODAY } });
  const both = { ...plain, type: "hours", every: "500", unit: "hours", also: "6", alsoUnit: "months" };
  assert.deepEqual(decisionTiming(both, TODAY), { interval: 500, interval_unit: "hours", also_interval: 6, also_unit: "months" });
  const summer = { ...plain, every: "1", season: { months: [6, 7, 8] }, excluding: [{ from: "2027-06-14", to: "" }] };
  assert.deepEqual(decisionTiming(summer, TODAY, "2027-06-07"),
    { interval: 1, interval_unit: "months", season: { months: [6, 7, 8] }, excluding: ["2027-06-14"], start: "2027-06-07" });
});

test("a rule's weeks count from the first due date typed", () => {
  const weekly = { ...newRcmHow({ interval_unit: "weeks" }), type: "rule", step: "weeks:4", pattern: "weekday", weekday: "Monday" };
  assert.equal(decisionTiming(weekly, TODAY, "2027-01-04").rule.anchor, "2027-01-04");
});

test("a saved task keeps what its rule counts from, and what it doesn't change", () => {
  const task = { interval: 1, unit: "years", rule: { ...SEPTEMBER, anchor: "2024-01-01" }, season: null };
  assert.deepEqual(rcmTaskBody(formFromTask(task), task, TODAY).rule, { ...SEPTEMBER, anchor: "2024-01-01" });
});

test("a calculated interval takes a pattern's place and leaves the second limit", () => {
  const form = formFromTask({ interval: 1, unit: "years", rule: SEPTEMBER, also_interval: 500, also_unit: "hours" });
  const months = withCalculated(form, 9, "months");
  assert.deepEqual([months.type, months.every, months.unit, months.also, months.alsoUnit], ["interval", "9", "months", "500", "hours"]);
  assert.equal(withCalculated(form, 800, "hours").also, ""); // the same unit: the calculated one is meant
  // The calculation is kept with the task only while the form still says its answer.
  const worked = { value: 9, unit: "months" };
  assert.ok(isCalculated(months, worked) && !isCalculated({ ...months, every: "10" }, worked));
  assert.ok(!isCalculated({ ...months, type: "rule" }, worked) && !isCalculated(months, null));
});

test("what's wrong is said in words", () => {
  assert.equal(rcmHowProblem(newRcmHow(null)), "Say how often: a number more than 0.");
  assert.equal(rcmHowProblem({ ...newRcmHow({ interval_unit: "months" }), every: "6" }), null);
  assert.match(rcmHowProblem({ ...newRcmHow({ interval_unit: "months" }), every: "6", excluding: [{ from: "", to: "2027-01-01" }] }), /first day/);
});

test("the units offered, and when a first due date can be set", () => {
  assert.equal(rcmUnits({ unit: "starts", alsoUnit: "months" })[0], "starts");
  assert.equal(rcmUnits({ unit: "hours", alsoUnit: "months" }).length, 7);
  assert.equal(takesFirstDate(formFromTask({ interval: 500, unit: "hours" })), false);
  assert.equal(takesFirstDate(formFromTask({ interval: 500, unit: "hours", also_interval: 6, also_unit: "months" })), true);
  assert.equal(takesFirstDate(formFromTask({ interval: 12, unit: "months", rule: { kind: "shutdowns", every: 12, unit: "months" } })), false);
});

test("its row says the timing; what an event raises is said on its own line", () => {
  assert.equal(timingWords({ interval: 6, unit: "months", trigger: { with_interval: true, text: "120 mm" } }), "every 6 months");
  assert.equal(timingWords(null), "");
  assert.equal(seasonSummary({ type: "interval", unit: "months", season: { months: [6, 7, 8] }, excluding: [{ from: "2027-01-01", to: "" }] }),
    "June to August only · 1 date left out");
  assert.equal(seasonSummary({ type: "hours", unit: "hours", season: { months: [6] } }), "");
});
