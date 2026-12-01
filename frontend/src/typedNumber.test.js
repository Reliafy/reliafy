import assert from "node:assert/strict";
import test from "node:test";
import { typedNumber, ungroup } from "./typedNumber.js";

test("2,900, 2900 and 2 900 are all 2,900; nothing is ever multiplied", () => {
  for (const t of ["2,900", "2900", "2 900", "2 900", "2 900", " 2,900 "]) assert.equal(typedNumber(t), 2900, t);
  assert.equal(typedNumber("12,345,678"), 12345678);
  assert.equal(typedNumber("1,234.5"), 1234.5);
  assert.equal(typedNumber("0.25"), 0.25);
  assert.equal(typedNumber("-3"), -3);
  assert.equal(typedNumber("1e3"), 1000);
});

test("separators in the wrong place aren't a number (never 2.9 or 29,000)", () => {
  for (const t of ["2,90", "29,00", "1,5", "2,9000", "1,2,3", "2.900,5", "abc", "2 9", "12 h"]) {
    assert.ok(Number.isNaN(typedNumber(t)), t);
  }
  assert.equal(typedNumber(""), null);
  assert.equal(typedNumber("   "), null);
});

test("ungroup keeps units and other words", () => {
  assert.equal(ungroup("2,900 hours"), "2900 hours");
  assert.equal(ungroup("1,5 years"), "1,5 years");
  assert.equal(ungroup("300–1,200"), "300–1200");
});
