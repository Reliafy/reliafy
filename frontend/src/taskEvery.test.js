import { test } from "node:test";
import assert from "node:assert/strict";
import { taskEveryText } from "./taskEvery.js";

test("an interval of 1 is singular, others plural with grouping", () => {
  assert.equal(taskEveryText({ interval: 1, unit: "months" }), "1 month");
  assert.equal(taskEveryText({ interval: 3, unit: "months" }), "3 months");
  assert.equal(taskEveryText({ interval: 2000, unit: "hours" }), "2,000 hours");
  assert.equal(taskEveryText({ interval: 6, unit: "months", also_interval: 1, also_unit: "years" }), "6 months or 1 year");
});

test("patterns and events say themselves", () => {
  assert.equal(taskEveryText({ rule_text: "the first Saturday of every month" }), "the first Saturday of every month");
  assert.equal(taskEveryText({ interval: 1, unit: "weeks", trigger: { text: "Lightning strike" } }), "on event: Lightning strike");
  assert.equal(taskEveryText({ interval: 1, unit: "weeks", trigger: { text: "Lightning strike", with_interval: true } }), "1 week or on event: Lightning strike");
});
