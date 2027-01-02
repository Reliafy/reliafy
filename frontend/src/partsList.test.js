import { test } from "node:test";
import assert from "node:assert/strict";
import { addLabel, MAX_PARTS, partsDoneText, pastedParts, readParts, startRows, withRoom } from "./partsList.js";

const row = (name, alpha = "", beta = "") => ({ name, alpha, beta });

test("a block from a spreadsheet fills the list, its heading row dropped", () => {
  const got = pastedParts(startRows(), "Part\tScale (h)\tShape\nEngine\t14,000\t1.8\nTransmission\t10,000\t2.4\r\n", 0, "name");
  assert.deepEqual(got.rows.slice(0, 2), [row("Engine", "14,000", "1.8"), row("Transmission", "10,000", "2.4")]);
  assert.equal(got.left, 0);
  // Names alone, one a line, are all names (no row is taken for a heading).
  const names = pastedParts(startRows(), "Engine\nTransmission\nPump", 0, "name");
  assert.deepEqual(names.rows.slice(0, 3).map((r) => r.name), ["Engine", "Transmission", "Pump"]);
  // Figures pasted from the second column.
  const figures = pastedParts([row("Engine"), row("Pump")], "14000\t1.8\n8000\t2", 0, "alpha");
  assert.deepEqual(readParts(figures.rows).parts, [{ name: "Engine", life: { alpha: 14000, beta: 1.8 } }, { name: "Pump", life: { alpha: 8000, beta: 2 } }]);
  // One value is the box's own to take; a fourth column has no box.
  assert.equal(pastedParts(startRows(), "Engine", 0, "name"), null);
  assert.equal(pastedParts(startRows(), "Engine\t14000\t1.8\tx\nPump\t8000\t2\ty", 0, "name").left, 2);
  assert.equal(pastedParts(startRows(), Array.from({ length: MAX_PARTS + 3 }, (_, i) => `P${i}`).join("\n"), 0, "name").left, 3);
});

test("there's always a blank row to type the next part in", () => {
  assert.equal(withRoom([row("Engine")]).length, 2);
  assert.equal(withRoom([row("Engine"), row("")]).length, 2);
});

test("what was typed, and what to put right", () => {
  const { parts, problems } = readParts([row("Engine", "14,000", "1.8"), row(""), row("Cab"), row("Pump", "8000"), row("", "1", "2"),
    row("cab"), row("Motor", "-1", "2"), row("Seal", "x", "2")]);
  assert.deepEqual(parts, [{ name: "Engine", life: { alpha: 14000, beta: 1.8 } }, { name: "Cab", life: null }]);
  assert.match(problems[3], /shape is missing/);
  assert.match(problems[4], /name/);
  assert.match(problems[5], /twice/);
  assert.match(problems[6], /above 0/);
  assert.match(problems[7], /above 0/);
});

test("the button and the result say how many of each", () => {
  const parts = [{ name: "Engine", life: { alpha: 1, beta: 1 } }, { name: "Cab", life: null }];
  assert.equal(addLabel(parts), "Add 2 parts and 1 life model");
  assert.equal(addLabel(parts.slice(1)), "Add 1 part");
  assert.equal(partsDoneText({ added: 2, lives: 1 }, "TR-90"), "Added 2 positions and 1 life model inside TR-90.");
  assert.equal(partsDoneText({ added: 1, lives: 0, skipped: ["Engine"], failed: [{ name: "Pump", why: "offline" }] }, "TR-90"),
    "Added 1 position inside TR-90. Already there, left as it is: Engine. No life saved for Pump (offline): add it on the part.");
});
