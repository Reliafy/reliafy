import { test } from "node:test";
import assert from "node:assert/strict";
import { boxProblem, clearSent, mergeValues, progressText, readingRows, readingsToSend, rowDetail, startValues, takenText, whyText } from "./workOrderReadings.js";

const WO = {
  reading_points: [
    { id: "chl", name: "Chlorinator output", unit: "%", kind: "setting", reading: 45, task_id: "t1", task: { id: "t1", name: "Change-over" }, why: ["setting"], recorded: null },
    { id: "salt", name: "Salt", unit: "ppm", kind: "condition", reading: 3100, task_id: "t1", task: { id: "t1", name: "Change-over" }, why: ["tool"], recorded: { value: 3200 } },
  ],
  measurements: [{ id: "salt", name: "Salt", unit: "ppm", kind: "condition", reading: 3100 }, { id: "temp", name: "Water", unit: "°C", kind: "condition", reading: null }],
};

test("the rows: asked first, then the other points there, each once", () => {
  const rows = readingRows(WO);
  assert.deepEqual(rows.map((r) => [r.id, r.group]), [["chl", "asked"], ["salt", "asked"], ["temp", "other"]]);
  assert.equal(whyText(["tool", "setting"]), "a tool the task uses reads it · a setting here");
  assert.equal(rowDetail(rows[0]), "a setting here · for Change-over · now 45%");
  assert.equal(rowDetail(rows[1]), "recorded 3,200 ppm here · a tool the task uses reads it · for Change-over · last 3,100 ppm");
  assert.equal(rowDetail(rows[2]), "never read");
});

test("a setting starts with its value; only edited boxes are sent", () => {
  const rows = readingRows(WO);
  const start = startValues(rows);
  assert.deepEqual(start.chl, { value: "45", dirty: false });
  assert.deepEqual(readingsToSend(rows, start), []);
  const edited = { ...start, chl: { value: "60", dirty: true }, temp: { value: "", dirty: true }, salt: { value: "abc", dirty: true } };
  assert.deepEqual(readingsToSend(rows, edited), [{ point_id: "chl", value: 60, task_id: "t1" }]);
});

test("progress and what was taken, in words", () => {
  assert.equal(progressText({ asked: 3, recorded: 2 }), "Readings: 2 of 3 recorded");
  assert.equal(progressText({ asked: 0, recorded: 0 }), "");
  assert.equal(takenText({ point: { name: "Chlorinator output", unit: "%", kind: "setting" }, value: 60, from: 45 }),
    "Chlorinator output set to 60% (from 45%)");
  assert.equal(takenText({ point: { name: "Salt", unit: "ppm", kind: "condition" }, value: 3200 }), "Salt 3,200 ppm");
});

test("a reload keeps a box being typed in; a Record clears only what it sent", () => {
  const rows = readingRows(WO);
  const typed = { ...startValues(rows), chl: { value: "60", dirty: true }, temp: { value: "24", dirty: true } };
  const merged = mergeValues(rows, typed);
  assert.deepEqual(merged.chl, { value: "60", dirty: true });
  assert.deepEqual(merged.salt, { value: "", dirty: false });
  const after = mergeValues(rows, clearSent(typed, [{ point_id: "temp" }]));
  assert.deepEqual(after.temp, { value: "", dirty: false });
  assert.deepEqual(after.chl, { value: "60", dirty: true });
});

test("a point the task names (a vibration check, the Vibration point) is asked for first", () => {
  const wo = {
    task: { id: "t", name: "Vibration check on the pump" },
    reading_points: [{ id: "s", name: "Speed setting", kind: "setting", why: ["setting"] }],
    measurements: [
      { id: "v", name: "Vibration (DE bearing)", kind: "condition", unit: "mm/s" },
      { id: "h", name: "Pump hours", kind: "counter", unit: "hours" },
    ],
  };
  const rows = readingRows(wo);
  assert.deepEqual(rows.map((r) => [r.id, r.group]), [["s", "asked"], ["v", "asked"], ["h", "other"]]);
  // "pump" alone ties nothing: it says what, not what's read.
  assert.equal(readingRows({ ...wo, task: { name: "Pump check" } }).find((r) => r.id === "v").group, "other");
});

test("boxProblem: a counter below its last reading is flagged as typed", () => {
  const r = { kind: "counter", last: 1200, unit: "hours", range: [null, null] };
  assert.match(boxProblem(r, "1100"), /only goes up/);
  assert.equal(boxProblem(r, "1300"), "");
  assert.equal(boxProblem(r, ""), "");
  assert.equal(boxProblem({ kind: "condition", range: [0, 50] }, "60"), "Above its range (at most 50).");
});

test("a measurement the checklist asks for isn't asked for again under Readings", () => {
  const wo = {
    reading_points: [{ id: "mp-1", name: "Vibration", unit: "mm/s", kind: "condition", why: ["trigger"] }],
    measurements: [{ id: "mp-1", name: "Vibration", unit: "mm/s", kind: "condition" }, { id: "mp-2", name: "Level", unit: "L", kind: "condition" }],
    checklist: [{ text: "Vibration", ask: { kind: "number", point_id: "mp-1" } }],
  };
  assert.deepEqual(readingRows(wo).map((r) => r.id), ["mp-2"]);
  assert.deepEqual(readingRows({ ...wo, checklist: [] }).map((r) => r.id), ["mp-1", "mp-2"]);
});
