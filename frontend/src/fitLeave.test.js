import { test } from "node:test";
import assert from "node:assert/strict";
import { FIT_KEPT, fitLeaveConfirm, fitLeaveDirty } from "./fitLeave.js";

test("a fit not saved, or options chosen before fitting, holds the page; a saved fit doesn't", () => {
  const result = { distribution: "Weibull" };
  assert.equal(fitLeaveDirty({ step: 4, result, kept: null, fitOpts: {} }), true);
  assert.equal(fitLeaveDirty({ step: 4, result, kept: result, fitOpts: {} }), false);
  // A fresh fit after a save is unsaved again.
  assert.equal(fitLeaveDirty({ step: 4, result: { ...result }, kept: result, fitOpts: {} }), true);
  assert.equal(fitLeaveDirty({ step: 3, result: null, kept: null, fitOpts: { offset: true } }), true);
  assert.equal(fitLeaveDirty({ step: 3, result: null, kept: null, fitOpts: { correlated: { lives: [{ x: "nde" }] } } }), true);
  // Values typed in the paste box and not read yet: Back threw them away unasked.
  assert.equal(fitLeaveDirty({ step: 1, result: null, kept: null, fitOpts: {}, pasted: "120\n340" }), true);
  assert.equal(fitLeaveDirty({ step: 1, result: null, kept: null, fitOpts: {}, pasted: "  \n" }), false);
  assert.equal(fitLeaveDirty({ step: 2, result: null, kept: null, fitOpts: {}, pasted: "120\n340" }), false); // a dataset by now
  // The unit typed for data that has none isn't kept until the fit is saved.
  assert.equal(fitLeaveDirty({ step: 3, result: null, kept: null, fitOpts: {}, unit: "hours" }), true);
  // Nothing chosen yet: leaving loses nothing.
  assert.equal(fitLeaveDirty({ step: 2, result: null, kept: null, fitOpts: {} }), false);
  assert.equal(fitLeaveDirty({ step: 3, result: null, kept: null, fitOpts: { offset: false, fixed: {}, how: "" } }), false);
});

test("the question says what happens to the work, and is red only when something goes", () => {
  const result = { distribution: "Weibull" };
  // A fit on the Result step is kept for the Models page: the page says so, and so does the dialog.
  const kept = fitLeaveConfirm({ step: 4, result, fitKept: true, setupKept: true });
  assert.equal(kept.body, FIT_KEPT);
  assert.equal(kept.destructive, false);
  // One that couldn't be kept (with a prior, or a browser that keeps nothing).
  const lost = fitLeaveConfirm({ step: 4, result, fitKept: false, setupKept: true });
  assert.match(lost.body, /^This fit isn't kept\. This tab keeps what you've set/);
  assert.equal(lost.destructive, true);
  assert.equal(fitLeaveConfirm({ step: 4, result }).body, "This fit isn't kept.");
  // The Model step's choices.
  const setup = fitLeaveConfirm({ step: 3, fitOpts: { lfp: true }, setupKept: true });
  assert.match(setup.body, /fit the same dataset again and it's as you left it/);
  assert.equal(setup.destructive, false);
  assert.doesNotMatch(setup.title + setup.confirmLabel, /without saving/i);
  assert.equal(fitLeaveConfirm({ step: 3, fitOpts: { lfp: true }, setupKept: false }).destructive, true);
  // Values pasted and not read yet go.
  assert.deepEqual([fitLeaveConfirm({ step: 1, pasted: "120" }).body, fitLeaveConfirm({ step: 1, pasted: "120" }).destructive],
    ["The values you've pasted aren't kept.", true]);
});
