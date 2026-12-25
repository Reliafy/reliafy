import { test } from "node:test";
import assert from "node:assert/strict";
import { lookAlike, lookAlikeGroups, lookAlikesOf, nameParts, namesAlike } from "./lookAlike.js";

test("names that differ only by a trailing number or letter look alike (the backend's rule)", () => {
  // The same cases as backend test_redundancy_on_tree.py test_names_alike.
  const cases = [
    ["Controller", "Controller 2", true], ["Oil-cooler fan", "Oil-cooler fan 2", true], ["Pump A", "Pump B", true],
    ["Motor 1", "Motor 2", true], ["Pump set 1", "Pump set 2", true], ["Motor", "Motor housing", false],
    ["Motor", "Gearbox", false], ["Controller", "Controller", false],
  ];
  for (const [a, b, want] of cases) assert.equal(namesAlike(a, b), want, `${a} / ${b}`);
  assert.deepEqual(nameParts("Pump B (standby)"), ["pump", "b"]);
  assert.deepEqual(nameParts("Fan left"), ["fan", "left"]);
});

test("the same class or the same part looks alike too", () => {
  assert.equal(lookAlike({ name: "Feed pump", position_class: "Centrifugal pump" }, { name: "Return pump", position_class: "centrifugal pump" }), "class");
  assert.equal(lookAlike({ name: "Left drive", part_id: "gb7" }, { name: "Rear drive", part_id: "gb7" }), "part");
  assert.equal(lookAlike({ name: "Valve" }, { name: "Frame" }), null);
});

test("groups join pair by pair, biggest first", () => {
  const kids = ["Motor 1", "Motor 2", "Motor 3", "Controller", "Controller 2", "Frame"].map((name) => ({ name }));
  assert.deepEqual(lookAlikeGroups(kids).map((g) => g.map((k) => k.name)), [["Motor 1", "Motor 2", "Motor 3"], ["Controller", "Controller 2"]]);
});

test("a new row's look-alikes: siblings in no set; none when it's in one", () => {
  const ctl = { id: "c", name: "Controller" };
  const ctl2 = { id: "c2", name: "Controller 2" };
  const fan = { id: "f", name: "Fan A", redundancy: { id: "g" } };
  assert.deepEqual(lookAlikesOf(ctl2, [ctl, ctl2, { id: "x", name: "Frame" }]), [ctl]);
  assert.deepEqual(lookAlikesOf({ id: "f2", name: "Fan B" }, [fan]), []);
  assert.deepEqual(lookAlikesOf({ ...ctl2, redundancy: { id: "g" } }, [ctl]), []);
});
