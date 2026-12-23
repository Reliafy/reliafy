import { test } from "node:test";
import assert from "node:assert/strict";
import { exportItems } from "./exportItems.js";

const ids = (o) => exportItems(o).filter((it) => it.id).map((it) => it.id);

test("each tab lists what it can be taken out as, then the one workbook", () => {
  assert.deepEqual(ids({ tasksOn: true }), ["mt-csv", "mt-needs", "mt-tools", "all"]);
  assert.deepEqual(ids({ tasksOn: true, parts: true }), ["mt-csv", "mt-needs", "mt-tools", "parts", "all"]);
  assert.deepEqual(ids({}), ["export-csv", "all"]);
  assert.deepEqual(ids({ fmeaOn: true, excel: true }), ["export-csv", "export-excel", "print", "all"]);
  assert.deepEqual(ids({ fmeaOn: true }), ["export-csv", "print", "all"]);
});

test("an account with the FME(C)A alone isn't offered a workbook of tasks", () => {
  assert.deepEqual(ids({ fmeaOn: true, excel: true, all: false }), ["export-csv", "export-excel", "print"]);
});

test("the menu says what it takes out: the row and what's inside it", () => {
  assert.deepEqual(exportItems({ name: "Pump set 1" })[0], { heading: true, label: "Pump set 1 and everything inside it" });
});
