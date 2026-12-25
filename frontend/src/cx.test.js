import test from "node:test";
import assert from "node:assert/strict";
import cx from "./cx.js";

test("names are joined with one space, in order", () => {
  assert.equal(cx("a"), "a");
  assert.equal(cx("a", "b", "c d"), "a b c d");
});

test("empty and unset names are left out", () => {
  assert.equal(cx("a", "", null, undefined, false, 0, "b"), "a b");
  assert.equal(cx(), "");
  assert.equal(cx(undefined, false), "");
});

test("a base with an optional extra reads as base, or base and extra", () => {
  // The form the text controls use: a base that is always there and the caller's className.
  for (const extra of [undefined, null, "", "wide", "wide tall"]) {
    assert.equal(cx("ctl ctl-sm", extra), "ctl ctl-sm" + (extra ? ` ${extra}` : ""));
  }
});
