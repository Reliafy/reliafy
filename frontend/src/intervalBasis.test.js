import test from "node:test";
import assert from "node:assert/strict";
import { basisAction, basisLine, notesPf } from "./intervalBasis.js";

const task = { interval: 50, unit: "hours" };

test("Interval based on: the saved calculation's inputs, in one line", () => {
  const pf = basisLine(task, { previous: { kind: "on_condition_interval", inputs: { pf_interval: 120, pf_unit: "hours", detection_probability: 1 } } });
  assert.equal(pf.text, "Every 50 hours · from a P-F interval of 120 hours");
  assert.equal(basisAction(pf), "Change…");
  const miss = basisLine(task, { previous: { kind: "on_condition_interval", inputs: { pf_interval: 120, pf_unit: "hours", detection_probability: 0.8, act_time: 10 } } });
  assert.equal(miss.text, "Every 50 hours · from a P-F interval of 120 hours, 10 to act, a check finding 80%");
  const ff = basisLine({ interval: 6, unit: "months" }, { previous: { kind: "failure_finding_interval", inputs: { failure_rate: 0.1, target_unavailability: 0.01 } } });
  assert.equal(ff.text, "Every 6 months · from 0.1 failures a year, at most 1% unavailable");
});

test("Interval based on: other evidence by name; nothing yet says so and offers to work it out", () => {
  assert.equal(basisLine(task, {}, { artifact_name: "Belt life" }).text, "Every 50 hours · from Belt life");
  const none = basisLine(task, {});
  assert.equal(none.text, "Every 50 hours · not worked out yet");
  assert.equal(basisAction(none), "Calculate…");
});

test("Interval based on: a saved calculation's own answer leads (Check interval: 60 hours)", () => {
  const got = { previous: { kind: "on_condition_interval", inputs: { pf_interval: 120, pf_unit: "hours" } } };
  assert.equal(basisLine(task, got, { artifact_name: "Belt (P-F)", headline: "Check interval: 60 hours" }).text,
    "Check interval: 60 hours · from a P-F interval of 120 hours");
});

test("Interval based on: a copy with no calculation linked says what its notes hold, while the interval is the one it gave", () => {
  const notes = "Seen on two pumps.\n\nInterval from the P-F calculator (24 Dec 2026): P-F 8 weeks, time to act 1 week → 4 weeks (half the P-F interval; left to act, at the least: 4 weeks).\n"
    + "Interval from the replacement calculator (24 Dec 2026): Weibull model “Seal: life”, planned $350, unplanned $4,200 → 2,860 hours; cost rate $0.2/hour against $1/hour running to failure.";
  const check = basisLine({ interval: 4, unit: "weeks", outcome: "on_condition" }, { notes });
  assert.equal(check.text, "Every 4 weeks · from a P-F interval of 8 weeks, time to act 1 week, in its notes");
  assert.equal(basisAction(check), "Calculate…"); // not a saved calculation: it can still be worked out here
  assert.equal(basisLine({ interval: 2860, unit: "hours" }, { notes }, null, "fixed_interval").text,
    "Every 2,860 hours · from Weibull model “Seal: life”, planned $350, unplanned $4,200, in its notes");
  // Another interval now, or another kind of task: not this one's working.
  assert.match(basisLine({ interval: 2, unit: "weeks", outcome: "on_condition" }, { notes }).text, /not worked out yet/);
  assert.match(basisLine({ interval: 4, unit: "weeks", outcome: "fixed_interval" }, { notes }).text, /not worked out yet/);
  assert.match(basisLine({ interval: 4, unit: "weeks", outcome: "on_condition" }, { notes: "Interval from the worksheet: P-F 8 weeks → 40 weeks." }).text, /not worked out yet/);
  assert.equal(notesPf("Interval from the worksheet: P-F 1,200 hours, time to act 24 hours → 600 hours.").pf_interval, "1200");
  assert.deepEqual(notesPf(notes), { pf_interval: "8", pf_unit: "weeks", act_time: "1" });
  assert.equal(notesPf("Interval from the worksheet: P-F 8 weeks, time to act 7 days → 4 weeks.").act_time, ""); // another unit: typed, not converted
  assert.equal(notesPf("Seen on two pumps."), null);
});
