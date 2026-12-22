import { test } from "node:test";
import assert from "node:assert/strict";
import { TAB_DEFAULTS, decimalsBelow, keepTab, tabSettings } from "./tabSettings.js";

test("only what was typed is kept, and it opens over the defaults", () => {
  assert.deepEqual(tabSettings(null, "design"), { ...TAB_DEFAULTS.design });
  const row = { include: true, cost: "6000", max: "3" };
  const goal = keepTab(null, "design", { goal: "target", target: "98" });
  const kept = keepTab(goal, "design", { blocks: { c1: row, gone: row } }, new Set(["c1"]));
  assert.deepEqual(kept, { design: { goal: "target", target: "98", blocks: { c1: row } } });
  assert.equal(tabSettings(kept, "design").target, "98");
  assert.equal(tabSettings({ design: { budget: { cost: "45000" } } }, "design").budget.weight, "");
});

test("the two tabs are kept apart, and one set back to where it started leaves nothing", () => {
  const both = keepTab(keepTab(null, "design", { t: "500" }), "targets", { t: "800", method: "equal" });
  assert.deepEqual(both, { design: { t: "500" }, targets: { t: "800", method: "equal" } });
  assert.deepEqual(keepTab(both, "design", { t: "" }), { targets: { t: "800", method: "equal" } });
  assert.equal(keepTab({ design: { goal: "target" } }, "design", { goal: "budget" }), null);
});

test("a reliability just under its target isn't rounded up to it", () => {
  assert.equal(decimalsBelow(0.979977, 0.98), 5);
  assert.equal(decimalsBelow(0.9865, 0.98), 4);
  assert.equal(decimalsBelow(0.97, 0.98), 4);
  assert.equal(decimalsBelow(0.9799999, 0.98), 7);
});
