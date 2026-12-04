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
