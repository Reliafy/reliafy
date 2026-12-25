import { test } from "node:test";
import assert from "node:assert/strict";
import { chipPick, choiceStep, choiceTabStop, choiceToggle } from "./choiceChips.js";

test("choosing the chosen chip clears it only when the chips can be cleared", () => {
  assert.equal(chipPick("safety", "safety", true), "");
  assert.equal(chipPick("safety", "safety", false), "safety");
  assert.equal(chipPick("hidden", "safety", true), "hidden");
});

test("ChoiceChips, SegmentedControl and ChoiceTile: the arrows skip disabled options and go round the ends", () => {
  const opts = [{ value: "a" }, { value: "b", disabled: true }, { value: "c" }];
  assert.equal(choiceStep(opts, 0, "ArrowRight"), 2);
  assert.equal(choiceStep(opts, 2, "ArrowRight"), 0);
  assert.equal(choiceStep(opts, 0, "ArrowLeft"), 2);
  assert.equal(choiceStep(opts, 0, "Enter"), null);
  assert.equal(choiceStep([], 0, "ArrowRight"), null);
  assert.equal(choiceStep([{ value: "a" }, { value: "b", disabled: true }], 0, "ArrowDown"), null);
  assert.equal(choiceTabStop(opts, "c"), 2);
  assert.equal(choiceTabStop(opts, "b"), 0);
  assert.equal(choiceTabStop(opts, ""), 0);
  assert.equal(choiceTabStop([{ value: "a", disabled: true }, { value: "b" }], null), 1);
  assert.deepEqual(choiceToggle(["x"], "y"), ["x", "y"]);
  assert.deepEqual(choiceToggle(["x", "y"], "x"), ["y"]);
});
