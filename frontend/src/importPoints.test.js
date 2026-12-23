import test from "node:test";
import assert from "node:assert/strict";
import { likeName, pointRows, pointThere, pointWords } from "./importPoints.js";

test("a point is named with its unit and alarm limits", () => {
  assert.equal(pointWords({ name: "P-1-VIB", unit: "mm/s", alarm_above: 7.1 }), "P-1-VIB, alarm above 7.1 mm/s");
  assert.equal(pointWords({ name: "Oil temp", unit: "°C", alarm_above: 80, alarm_below: 10 }), "Oil temp, alarm above 80 °C, alarm below 10 °C");
  assert.equal(pointWords({ name: "Belt wear", unit: "mm" }), "Belt wear, mm");
  assert.equal(pointWords({ name: "Noise" }), "Noise");
});

test("this position's own name: the words that differ between the two positions, swapped", () => {
  assert.equal(likeName("HLP-01-DE-VIB", "HLP-01 High-lift pump", "HLP-02 High-lift pump"), "HLP-02-DE-VIB");
  assert.equal(likeName("Vibration", "Pump P-1", "Pump P-2"), "Vibration");
  assert.equal(likeName("P-1 vibration", "Pump P-1", "Standby pump P-2"), "P-1 vibration"); // not alike: as it was
  assert.equal(likeName("P-1 vibration", "", "Pump P-2"), "P-1 vibration");
});

test("one row a point, with every check that reads it", () => {
  const position = { id: "two", name: "Pump P-2" };
  const rows = pointRows([{ name: "P-1-VIB", unit: "mm/s", alarm_above: 7.1, task: "Vibration check", task_id: "t1", position },
    { name: "P-1-VIB", unit: "mm/s", alarm_above: 7.1, task: "Alignment check", task_id: "t2", position }], "Pump P-1", "Pump P-2");
  assert.equal(rows.length, 1);
  assert.deepEqual([rows[0].name, rows[0].unit, rows[0].alarm_above, rows[0].alarm_below], ["P-2-VIB", "mm/s", 7.1, ""]);
  assert.deepEqual(rows[0].tasks.map((t) => t.id), ["t1", "t2"]);
  assert.equal(pointThere([{ id: "x", name: "p-2-vib" }], "P-2-VIB ").id, "x");
  assert.equal(pointThere([], "P-2-VIB"), null);
});
