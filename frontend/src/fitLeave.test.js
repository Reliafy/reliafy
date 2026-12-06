import { test } from "node:test";
import assert from "node:assert/strict";
import { fitLeaveDirty } from "./fitLeave.js";

test("a fit not saved, or options chosen before fitting, holds the page; a saved fit doesn't", () => {
  const result = { distribution: "Weibull" };
  assert.equal(fitLeaveDirty({ step: 4, result, kept: null, fitOpts: {} }), true);
  assert.equal(fitLeaveDirty({ step: 4, result, kept: result, fitOpts: {} }), false);
  // A fresh fit after a save is unsaved again.
  assert.equal(fitLeaveDirty({ step: 4, result: { ...result }, kept: result, fitOpts: {} }), true);
  assert.equal(fitLeaveDirty({ step: 3, result: null, kept: null, fitOpts: { offset: true } }), true);
  assert.equal(fitLeaveDirty({ step: 3, result: null, kept: null, fitOpts: { correlated: { lives: [{ x: "nde" }] } } }), true);
  // Nothing chosen yet: leaving loses nothing.
  assert.equal(fitLeaveDirty({ step: 2, result: null, kept: null, fitOpts: {} }), false);
  assert.equal(fitLeaveDirty({ step: 3, result: null, kept: null, fitOpts: { offset: false, fixed: {}, how: "" } }), false);
});
