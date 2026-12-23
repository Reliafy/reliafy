import test from "node:test";
import assert from "node:assert/strict";
import { attachLabel, attachedText, nameMatcher, placesFor, placesFromTree } from "./useOnSeveral.js";

test("a name pattern: * is any text over the whole name; plain words are contained (#1011)", () => {
  const motor = nameMatcher("Motor *");
  assert.ok(motor("Motor 1") && motor("motor 12") && !motor("Spray pump") && !motor("Rear Motor 1"));
  const legs = nameMatcher("landing leg");
  assert.ok(legs("Landing leg 3") && legs("Rear landing leg") && !legs("Brake"));
  assert.ok(nameMatcher("")("anything"));
  // Regex characters are taken as text.
  assert.ok(nameMatcher("Pump (A*)")("Pump (A1)") && !nameMatcher("Pump (A*)")("Pump A1"));
});

test("the positions a model can go on, in tree order, with where each sits and whether it has it", () => {
  const rows = new Map([
    ["d", { key: "d", type: "pos", kids: ["m1", "m2", "loc"], ref: { name: "Drone" } }],
    ["m1", { key: "m1", type: "pos", parent: "d", kids: [], ref: { name: "Motor 1" } }],
    ["m2", { key: "m2", type: "pos", parent: "d", kids: ["b"], ref: { name: "Motor 2" } }],
    ["b", { key: "b", type: "pos", parent: "m2", kids: [], ref: { name: "Bearing" } }],
    ["loc", { key: "loc", type: "loc", parent: "d", kids: [], ref: { name: "Hangar" } }],
  ]);
  const link = { model_id: "mod", model_type: "model" };
  const got = placesFor(rows, ["d"], link, [{ position_id: "m1", model_id: "mod", model_type: "model" },
    { position_id: "m2", model_id: "other", model_type: "model" }]);
  assert.deepEqual(got.map((p) => [p.name, p.path, p.has]), [
    ["Drone", "", false], ["Motor 1", "Drone", true], ["Motor 2", "Drone", false], ["Bearing", "Drone › Motor 2", false]]);
});

test("the same from the register's flat list, on a page with no tree: assets in order, a design's marked", () => {
  const got = placesFromTree([
    { id: "u1", name: "U01", parent_id: "f" }, { id: "f", name: "Fleet", parent_id: null },
    { id: "d1", name: "Door 1", parent_id: "u1" }, { id: "t", name: "TR-90", parent_id: null, design: { rev: "A" } },
    { id: "e", name: "Engine", parent_id: "t" },
  ], { model_id: "mod", model_type: "model" }, [{ position_id: "d1", model_id: "mod", model_type: "model" }]);
  assert.deepEqual(got.map((p) => [p.name, p.path, p.has]), [
    ["Fleet", "", false], ["U01", "Fleet", false], ["Door 1", "Fleet › U01", true], ["TR-90 (design)", "", false], ["Engine", "TR-90 (design)", false]]);
  assert.deepEqual(placesFromTree([], { model_id: "mod", model_type: "model" }), []);
});

test("the words: attach to one by name, to several by count", () => {
  assert.equal(attachLabel([]), "Attach");
  assert.equal(attachLabel([{ name: "Motor 3" }]), "Attach to Motor 3");
  assert.equal(attachLabel(new Array(8).fill({ name: "x" })), "Attach to 8 positions");
  assert.equal(attachedText(["Motor 3"], "Motor life"), "Attached Motor life to Motor 3.");
  assert.equal(attachedText(new Array(8).fill("x"), "Motor life"), "Attached Motor life to 8 positions.");
});
