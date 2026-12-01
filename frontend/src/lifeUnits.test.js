import { test } from "node:test";
import assert from "node:assert/strict";
import { COUNTER_UNITS, LIFE_UNITS, USE_UNITS, listedUnit } from "./lifeUnits.js";

test("every use unit a life may be in has a counter to read it (#1004)", () => {
  for (const u of ["hours", "flight hours", "landings", "starts", "cycles", "km", "months"]) {
    assert.ok(LIFE_UNITS.includes(u), u);
  }
  for (const u of USE_UNITS) assert.ok(COUNTER_UNITS.includes(u), u);
  assert.ok(!COUNTER_UNITS.includes("months"));
});

test("a saved unit reads back as the list spells it", () => {
  assert.equal(listedUnit("Hours"), "hours");
  assert.equal(listedUnit("Flight  Hours"), "flight hours");
  assert.equal(listedUnit("parsecs"), "");
});
