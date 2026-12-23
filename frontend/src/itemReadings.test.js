import test from "node:test";
import assert from "node:assert/strict";
import { cellKey, pasteBlock, pasteText, pastedReadings, problemsByCell, typedCells } from "./itemReadings.js";

const meters = [{ key: "d:hours", unit: "hours", whole: true }, { key: "e:hours", unit: "hours" }, { key: "t:km", unit: "km" }];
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
    { values: { [at(1, 0)]: "8000", [at(1, 1)]: "7900", [at(2, 0)]: "14600" }, filled: 3, left: 0 });
});

test("rows that start with a serial go to their own items, in any order, a heading row dropped", () => {
  const block = pasteBlock("Truck\tEngine hours\nht-03\t2,900\nHT-01\t8000\nHT-09\t1");
  const got = pastedReadings(block, { items, meters, atItem: 0, atMeter: 1 });
  assert.deepEqual(got, { values: { [at(2, 1)]: "2,900", [at(0, 1)]: "8000" }, filled: 2, left: 1 });
  assert.match(pasteText(got), /^2 readings filled in\. 1 figure in what was pasted had no box/);
  assert.equal(pasteText({ filled: 3, left: 0 }), "");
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
