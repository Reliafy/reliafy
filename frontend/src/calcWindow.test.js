import test from "node:test";
import assert from "node:assert/strict";
import { windowWords } from "./lifeResults.js";

// the further time is shown as the window it covers, both ends as ages,
// so a user who types the end age where the further time goes sees it at once.
test("the window from the age now to the end of the further time", () => {
  assert.equal(windowWords(2610, 440, "Hours"), "2,610 → 3,050 hours");
  assert.equal(windowWords("2674", "280", "hours"), "2,674 → 2,954 hours");
  assert.equal(windowWords(1.5, 0.25, null), "1.5 → 1.75");
});

test("typing the end age as the further time shows a window past it", () => {
  // The persona's slip: 2,954 typed as the further time from 2,674 h.
  assert.equal(windowWords(2674, 2954, "hours"), "2,674 → 5,628 hours");
});

test("no window for a new unit or a missing value", () => {
  assert.equal(windowWords(0, 100, "hours"), null);
  assert.equal(windowWords("", 100, "hours"), null);
  assert.equal(windowWords(100, "", "hours"), null);
  assert.equal(windowWords(100, null, "hours"), null);
  assert.equal(windowWords(100, -5, "hours"), null);
  assert.equal(windowWords("abc", 5, "hours"), null);
});
