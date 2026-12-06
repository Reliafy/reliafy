import { test } from "node:test";
import assert from "node:assert/strict";
import { atTimeLabel, AT_TIME_NOTE } from "./rbdAtTime.js";

test("the label says the time and where it starts", () => {
  assert.equal(atTimeLabel({ t: 50 }, "hours", false), "Availability at 50 hours from new");
  assert.equal(atTimeLabel({ t: 720 }, "", true), "Availability at 720 from now");
});

test("the note says exact, and names the 90% two-sided range elsewhere", () => {
  assert.match(AT_TIME_NOTE, /^Exact/);
  assert.match(AT_TIME_NOTE, /90% two-sided/);
});

test("a safety function labels PFD(t) and its peak before a test", async () => {
  const { pfdAtLabel, peakPfdText } = await import("./rbdAtTime.js");
  assert.equal(pfdAtLabel({ t: 8759 }, "hours", false), "PFD at 8,759 hours from new");
  assert.deepEqual(peakPfdText({ value: 0.006029042933, t: 8760 }, "hours"),
    { value: "0.006029", where: "just before the test at 8,760 hours" });
  assert.equal(peakPfdText(null, "hours"), null);
  assert.equal(peakPfdText({ value: null, t: 1 }, "hours"), null);
});
