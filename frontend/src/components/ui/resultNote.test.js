import test from "node:test";
import assert from "node:assert/strict";
import { createElement } from "react";
import { hasNote } from "./resultNote.js";

test("conditional notes that all came out false are no note (no empty warning box)", () => {
  assert.equal(hasNote([false, false]), false);
  assert.equal(hasNote([null, undefined, ""]), false);
  assert.equal(hasNote(undefined), false);
  assert.equal(hasNote("  "), false);
});

test("a note with text or an element shows", () => {
  assert.equal(hasNote([false, "The inputs changed: Calculate again to update."]), true);
  assert.equal(hasNote(createElement("span", null, "x")), true);
  assert.equal(hasNote(0), true);
});
