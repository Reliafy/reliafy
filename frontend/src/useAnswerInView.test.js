import { test } from "node:test";
import assert from "node:assert/strict";
import { howFar } from "./useAnswerInView.js";

test("the page moves only as far as the answer's first part needs, never past its top", () => {
  assert.equal(howFar(100, 600, 900), 0); // already showing
  assert.equal(howFar(1053, 650, 900), 1053 + 460 + 16 - 900); // a long card: its first 460 px
  assert.equal(howFar(880, 120, 900), 116); // a short one: all of it
  assert.equal(howFar(700, 900, 420), 624); // a small window: its top stops under the page's bar
});
