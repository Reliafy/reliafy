import test from "node:test";
import assert from "node:assert/strict";
import { markSeparate, repeatFixFor, turnIntoRepeat } from "./rbdRepeats.js";

const EXP = { distribution_id: "exponential", params: [{ name: "failure_rate", value: 2.5e-5 }] };
const comp = (id, label, extra = {}) => ({ id, type: "component", data: { label, model: EXP, ...extra }, position: { x: 0, y: 0 } });

test("a copied supply becomes a repeat of the original where it stands", () => {
  const nodes = [comp("psu", "Power supply"), { ...comp("psu2", "Power supply 2"), position: { x: 5, y: 9 } }];
  const out = turnIntoRepeat(nodes, "psu", "psu2");
  assert.deepEqual(out[1], { id: "psu2", type: "component", data: { label: "Power supply", repeat_of: "psu" }, position: { x: 5, y: 9 } });
  assert.equal(out[0], nodes[0]);
  // Never a repeat of a repeat, nor of something that isn't a component.
  assert.equal(turnIntoRepeat([comp("a", "A", { repeat_of: "x" }), comp("b", "B")], "a", "b")[1].data.label, "B");
  assert.equal(turnIntoRepeat([{ id: "k", type: "knode", data: {} }, comp("b", "B")], "k", "b")[1].data.label, "B");
});

test("the Repeat fix is found only beside its own warning", () => {
  const copies = [{ ids: ["psu", "psu2"], labels: ["Power supply", "Power supply 2"], message: "M" }];
  assert.deepEqual(repeatFixFor("M", copies).ids, ["psu", "psu2"]);
  assert.equal(repeatFixFor("other", copies), null);
  assert.equal(repeatFixFor("M", undefined), null);
});

test("They're separate units: the copy remembers the original, once", () => {
  const nodes = [comp("psu", "Power supply"), comp("psu2", "Power supply 2")];
  const out = markSeparate(nodes, "psu", "psu2");
  assert.deepEqual(out[1].data.separate_from, ["psu"]);
  assert.equal(out[0], nodes[0]);
  assert.equal(markSeparate(out, "psu", "psu2")[1], out[1]);
  assert.equal(markSeparate(nodes, "psu", "gone"), nodes);
});
