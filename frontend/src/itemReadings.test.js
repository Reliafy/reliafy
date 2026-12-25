import test from "node:test";
import assert from "node:assert/strict";
import { cellKey, headingMeters, pasteBlock, pasteText, pastedReadings, problemsByCell, readOn, typedCells } from "./itemReadings.js";

const meters = [{ key: "d:hours", unit: "hours", whole: true }, { key: "e:hours", unit: "hours", name: "Engine" }, { key: "t:km", unit: "km", name: "Tyres" }];
const item = (n, over = {}) => ({ top_position_id: `t${n}`, serial: `HT-0${n}`, cells: {
  "d:hours": { position_id: `t${n}` }, "e:hours": { position_id: `e${n}` }, "t:km": { position_id: `k${n}` }, ...over } });
const items = [item(1), item(2), item(3, { "t:km": { position_id: "k3", fed: true } })];
const at = (n, m) => cellKey(items[n], meters[m]);

test("one value is the box's own; a block fills right and down from it", () => {
  assert.equal(pasteBlock("8000"), null);
  assert.equal(pasteBlock("8000\n"), null);
  const block = pasteBlock("8000\t7900\r\n14600\t\r\n");
  assert.deepEqual(block, [["8000", "7900"], ["14600", ""]]);
  assert.deepEqual(pastedReadings(block, { items, meters, atItem: 1, atMeter: 0 }),
    { values: { [at(1, 0)]: "8000", [at(1, 1)]: "7900", [at(2, 0)]: "14600" }, filled: 3, left: 0, unread: false });
});

test("rows that start with a serial go to their own items, in any order, a heading row dropped", () => {
  const block = pasteBlock("Truck\tEngine hours\nht-03\t2,900\nHT-01\t8000\nHT-09\t1");
  const got = pastedReadings(block, { items, meters, atItem: 0, atMeter: 1 });
  assert.deepEqual(got, { values: { [at(2, 1)]: "2,900", [at(0, 1)]: "8000" }, filled: 2, left: 1, unread: false });
  assert.match(pasteText(got), /^2 readings filled in\. 1 figure in what was pasted had no box/);
  assert.equal(pasteText({ filled: 3, left: 0 }), "");
});

test("a heading row sends each column to its own meter, in any order, wherever it was pasted", () => {
  const block = pasteBlock("Truck\tTyres (km)\tEngine\tWhole item\nHT-02\t31000\t7900\t8000\nHT-01\t12000\t5000\t");
  const got = pastedReadings(block, { items, meters, atItem: 2, atMeter: 1 });
  assert.deepEqual(got.values, { [at(1, 2)]: "31000", [at(1, 1)]: "7900", [at(1, 0)]: "8000", [at(0, 2)]: "12000", [at(0, 1)]: "5000" });
  assert.deepEqual([got.filled, got.left, got.unread], [5, 0, false]);
  assert.equal(pasteText(got), "");
  // No serials: the rows go down from the box, the columns still by their headings.
  assert.deepEqual(pastedReadings(pasteBlock("Tyres\tEngine\n9\t8"), { items, meters, atItem: 1, atMeter: 0 }).values,
    { [at(1, 2)]: "9", [at(1, 1)]: "8" });
  // A column whose heading is no meter here isn't put under another part.
  const extra = pastedReadings(pasteBlock("Truck\tGearbox\tEngine\nHT-01\t1\t2"), { items, meters, atItem: 0, atMeter: 0 });
  assert.deepEqual([extra.values, extra.left], [{ [at(0, 1)]: "2" }, 1]);
  assert.match(pasteText(extra), /under a heading or beside a serial that isn't here/);
});

test("headings none of which is a meter: left to right from the box, and it says so", () => {
  const got = pastedReadings(pasteBlock("Truck\tMain\tAux\nHT-01\t1\t2"), { items, meters, atItem: 0, atMeter: 0 });
  assert.deepEqual([got.values, got.unread], [{ [at(0, 0)]: "1", [at(0, 1)]: "2" }, true]);
  assert.match(pasteText(got), /^None of the headings pasted is a meter here/);
  // Two meters of one part: the unit in the heading says which.
  const two = [{ key: "e:hours", unit: "hours", name: "Engine" }, { key: "e:starts", unit: "starts", name: "Engine" }];
  assert.deepEqual(headingMeters(["Engine starts", "Engine (hours)", "Engine"], two).map((m) => m?.key ?? null), ["e:starts", "e:hours", null]);
});

test("the one day every reading was taken, or none", () => {
  const read = (on) => ({ cells: { a: { value: 1, on }, b: { value: null, on: null } } });
  assert.equal(readOn([read("2026-12-23"), read("2026-12-23")]), "2026-12-23");
  assert.equal(readOn([read("2026-12-23"), read("2026-12-20")]), null);
  assert.equal(readOn([]), null);
});

test("a figure past the last meter, or for a meter a feed reads, is counted, not put somewhere else", () => {
  const got = pastedReadings([["1", "2", "3", "4"]], { items, meters, atItem: 2, atMeter: 0 });
  assert.deepEqual([got.filled, got.left], [2, 2]);
});

test("what's typed: grouped figures read, blanks skipped, words marked", () => {
  const { ready, bad } = typedCells({ items, meters }, { [at(0, 0)]: "8,000", [at(1, 1)]: " ", [at(1, 2)]: "lots", [at(2, 0)]: "-4" });
  assert.deepEqual(ready, [{ key: at(0, 0), position_id: "t1", unit: "hours", value: 8000 }]);
  assert.deepEqual([...bad], [at(1, 2), at(2, 0)]);
});

test("the server's problems go to their boxes", () => {
  assert.deepEqual(problemsByCell({ items, meters }, [{ position_id: "e2", unit: "hours", text: "Too low." }]), { [at(1, 1)]: "Too low." });
});
