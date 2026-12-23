import test from "node:test";
import assert from "node:assert/strict";
import { itemBars, partBars } from "./missionRisk.js";

const item = (serial, chance, more = {}) => ({ rbd_id: serial, serial, chance, start: "today", ...more });

test("a design's items: the chance of not completing, the least likely to complete first", () => {
  const { rows, of } = itemBars([item("HT-01", 0.9556), item("HT-02", 0.91167, { weakest: { label: "Transmission", share: 0.302 },
    drivers: [{ label: "Transmission", share: 0.302 }, { label: "Hydraulic pump", share: 0.301 }] }), item("HT-03", 0.9757)]);
  assert.equal(of, 3);
  assert.deepEqual(rows.map((r) => [r.name, r.text]), [["HT-02", "8.83%"], ["HT-01", "4.44%"], ["HT-03", "2.43%"]]);
  assert.ok(Math.abs(rows[0].value - 0.08833) < 1e-9);
  assert.equal(rows[0].tip, "HT-02: 8.83% not completing<br>Transmission 30.2%, Hydraulic pump 30.1% of it");
});

test("an item with no figure, or only the from-new one, has no bar; one item has nothing beside it", () => {
  assert.deepEqual(itemBars([item("A", 0.9), item("B", null), item("C", 0.998, { no_ages: true })]).rows, []);
  assert.deepEqual(itemBars([item("A", 0.9), item("B", 0.8), item("C", 0.998, { no_ages: true })]).rows.map((r) => r.name), ["B", "A"]);
  assert.deepEqual(itemBars(undefined), { rows: [], of: 0 });
});

test("a mission's parts: each one's share, up to twelve", () => {
  const got = partBars({ shares: [{ id: "a", label: "Transmission", share: 0.302 }, { id: "b", label: "Engine", share: 0.123 }] });
  assert.deepEqual(got.rows.map((r) => [r.key, r.name, r.text]), [["a", "Transmission", "30.2%"], ["b", "Engine", "12.3%"]]);
  assert.deepEqual(partBars({ shares: [{ id: "a", label: "Only", share: 1 }] }).rows, []);
  assert.deepEqual(partBars(null).rows, []);
  assert.equal(partBars({ shares: Array.from({ length: 12 }, (_, i) => ({ id: `${i}`, label: `P${i}`, share: 0.05 })) }).rows.length, 12);
});
