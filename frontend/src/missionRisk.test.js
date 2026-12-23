import test from "node:test";
import assert from "node:assert/strict";
import { itemDots, partBars } from "./missionRisk.js";

const item = (serial, chance, more = {}) => ({ rbd_id: serial, serial, chance, start: "today", ...more });

test("a design's items: the chance of completing, the least likely first", () => {
  const { rows, of, from } = itemDots([item("HT-01", 0.9556), item("HT-02", 0.91167, { weakest: { label: "Transmission", share: 0.302 },
    drivers: [{ label: "Transmission", share: 0.302 }, { label: "Hydraulic pump", share: 0.301 }] }), item("HT-03", 0.9757)]);
  assert.equal(of, 3);
  assert.deepEqual(rows.map((r) => [r.name, r.text]), [["HT-02", "91.17%"], ["HT-01", "95.56%"], ["HT-03", "97.57%"]]);
  assert.ok(from < rows[0].value && from > 0.9);
  assert.equal(rows[0].tip, "HT-02: 91.17% completing<br>Not completing: Transmission 30.2%, Hydraulic pump 30.1% of it");
});

test("an item with no figure, or only the from-new one, has no dot; one item has nothing beside it", () => {
  assert.deepEqual(itemDots([item("A", 0.9), item("B", null), item("C", 0.998, { no_ages: true })]).rows, []);
  assert.deepEqual(itemDots([item("A", 0.9), item("B", 0.8), item("C", 0.998, { no_ages: true })]).rows.map((r) => r.name), ["B", "A"]);
  assert.deepEqual(itemDots(undefined), { rows: [], of: 0 });
  assert.equal(itemDots([item("A", 0), item("B", 0.8)]).from, 0);
});

test("a mission's parts: each one's share, up to twelve", () => {
  const got = partBars({ shares: [{ id: "a", label: "Transmission", share: 0.302 }, { id: "b", label: "Engine", share: 0.123 }] });
  assert.deepEqual(got.rows.map((r) => [r.key, r.name, r.text]), [["a", "Transmission", "30.2%"], ["b", "Engine", "12.3%"]]);
  assert.deepEqual(partBars({ shares: [{ id: "a", label: "Only", share: 1 }] }).rows, []);
  assert.deepEqual(partBars(null).rows, []);
  assert.equal(partBars({ shares: Array.from({ length: 12 }, (_, i) => ({ id: `${i}`, label: `P${i}`, share: 0.05 })) }).rows.length, 12);
});
