import test from "node:test";
import assert from "node:assert/strict";
import { retireBlocked, retireConfirm } from "./itemClassRetire.js";

test("an item class in use can't be retired, and says why", () => {
  assert.equal(retireBlocked({ name: "Drive bearing", all_items: 0, all_parts: 0, children: [] }), null);
  assert.match(retireBlocked({ all_items: 12, all_parts: 0 }), /still the class of 12 items: give them another class/);
  assert.match(retireBlocked({ all_items: 1, all_parts: 2 }), /1 item and 2 parts/);
  assert.match(retireBlocked({ all_items: 0, all_parts: 0, children: [{ id: "c" }] }), /Classes inside it/);
});

test("retiring asks first", () => {
  const run = () => true;
  const c = retireConfirm("Drive bearing", run);
  assert.equal(c.title, "Retire Drive bearing?");
  assert.equal(c.confirmLabel, "Retire the class");
  assert.equal(c.run, run);
});
