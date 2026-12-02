import { test } from "node:test";
import assert from "node:assert/strict";
import { chipPick, chipStep, chipTabStop } from "./choiceChips.js";

test("the arrows move round the chips; other keys don't", () => {
  assert.equal(chipStep(0, "ArrowRight", 5), 1);
  assert.equal(chipStep(4, "ArrowRight", 5), 0);
  assert.equal(chipStep(0, "ArrowLeft", 5), 4);
  assert.equal(chipStep(2, "ArrowUp", 5), 1);
  assert.equal(chipStep(2, "ArrowDown", 5), 3);
  assert.equal(chipStep(2, "Tab", 5), null);
  assert.equal(chipStep(0, "ArrowRight", 0), null);
});

test("choosing the chosen chip clears it only when the chips can be cleared", () => {
  assert.equal(chipPick("safety", "safety", true), "");
  assert.equal(chipPick("safety", "safety", false), "safety");
  assert.equal(chipPick("hidden", "safety", true), "hidden");
});

test("Tab lands on the chosen chip, else the first", () => {
  const opts = [{ value: "a" }, { value: "b" }, { value: "c" }];
  assert.equal(chipTabStop(opts, "b"), 1);
  assert.equal(chipTabStop(opts, ""), 0);
});

test("SegmentedControl and ChoiceTile: the arrows skip disabled options and go round the ends", async () => {
  const { choiceStep, choiceTabStop, choiceToggle } = await import("./choiceChips.js");
  const opts = [{ value: "a" }, { value: "b", disabled: true }, { value: "c" }];
  assert.equal(choiceStep(opts, 0, "ArrowRight"), 2);
  assert.equal(choiceStep(opts, 2, "ArrowRight"), 0);
  assert.equal(choiceStep(opts, 0, "ArrowLeft"), 2);
  assert.equal(choiceStep(opts, 0, "Enter"), null);
  assert.equal(choiceStep([{ value: "a" }, { value: "b", disabled: true }], 0, "ArrowDown"), null);
  assert.equal(choiceTabStop(opts, "c"), 2);
  assert.equal(choiceTabStop(opts, "b"), 0);
  assert.equal(choiceTabStop([{ value: "a", disabled: true }, { value: "b" }], null), 1);
  assert.deepEqual(choiceToggle(["x"], "y"), ["x", "y"]);
  assert.deepEqual(choiceToggle(["x", "y"], "x"), ["y"]);
});
