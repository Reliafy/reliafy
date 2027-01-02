import test from "node:test";
import assert from "node:assert/strict";
import { onFitting, requestFitting, takeFitting, fitInsideNote } from "./fittingRequest.js";

test("a fitting ask is held for its position, taken once, and heard by an open panel", () => {
  const heard = [];
  const off = onFitting((id) => heard.push(id));
  requestFitting("p1", "replace");
  assert.deepEqual(heard, ["p1"]);
  assert.equal(takeFitting("p2"), null);
  assert.equal(takeFitting("p1"), "replace");
  assert.equal(takeFitting("p1"), null);
  off();
  requestFitting("p3", "fit");
  assert.deepEqual(heard, ["p1"]);
});

test("Fit an item names where it goes: a pump with an impeller inside says the impeller has its own position", () => {
  const pump = { name: "Dredge pump P-201", children: [{ id: "i", name: "Impeller" }] };
  assert.equal(fitInsideNote(pump), "This fits the item at Dredge pump P-201 itself. A part inside it (Impeller) is fitted at its own position: open that position and fit it there.");
  assert.equal(fitInsideNote({ name: "Impeller", children: [] }), "");
  assert.equal(fitInsideNote(null), "");
  const many = { name: "Rig", children: ["A", "B", "C", "D", "E"].map((name) => ({ name })) };
  assert.match(fitInsideNote(many), /\(A, B, C and 2 more\)/);
});
