import test from "node:test";
import assert from "node:assert/strict";
import { couldBeOnePeriod, onePeriodNote, onePeriodWords, periodState } from "./onePeriod.js";

test("the question stands open where at least half the units are still running, counted from new", () => {
  const x = { x: "hours", c: "status" };
  assert.equal(couldBeOnePeriod(x, { failed: 9, running: 31 }), true);
  assert.equal(couldBeOnePeriod(x, { failed: 0, left: 1, running: 1 }), true);
  assert.equal(couldBeOnePeriod(x, { failed: 18, running: 7 }), false);
  assert.equal(couldBeOnePeriod(x, { failed: 5, running: 0 }), false);
  // The age each was first watched at is given, or the times are ranges.
  assert.equal(couldBeOnePeriod({ ...x, tl: "from" }, { failed: 9, running: 31 }), false);
  assert.equal(couldBeOnePeriod({ xl: "a", xr: "b" }, { failed: 9, running: 31 }), false);
  assert.equal(couldBeOnePeriod(x, null), false);
});

test("what the rows add up to, against what was run in the one period they cover", () => {
  const past = onePeriodWords(258000, "61299.9", "hours");
  assert.equal(past.over, true);
  assert.equal(past.title, "The rows add up to 258,000 hours; 61,299.9 hours were run in the period.");
  assert.match(past.text, /^The other 196,700 hours were run before it/);
  assert.equal(onePeriodWords(60000, "61299.9").over, false);
  for (const none of ["", "0", "abc"]) assert.equal(onePeriodWords(258000, none), null);
});

test("the note beside the life: until it's answered, and while one period's rows count from new", () => {
  assert.equal(periodState(true, { said: "", run: "" }, 1000), "unanswered");
  assert.equal(periodState(true, { said: "no", run: "" }, 1000), null);
  assert.equal(periodState(true, { said: "yes", run: "" }, 1000), "yes");
  assert.equal(periodState(true, { said: "yes", run: "400" }, 1000), "yes");
  assert.equal(periodState(true, { said: "yes", run: "1000" }, 1000), null); // no more than the period's own
  assert.equal(periodState(false, { said: "", run: "" }, 1000), null); // most units failed: a line to open
  assert.equal(onePeriodNote("unanswered").title, "Not answered: do the rows cover one period only?");
  assert.equal(onePeriodNote("yes").tone, "warning");
  assert.equal(onePeriodNote(null), null);
  assert.equal(onePeriodNote(undefined), null);
});
