import test from "node:test";
import assert from "node:assert/strict";
import { readMarks } from "./pasteNotation.js";
import { parsePastedValues } from "./lifeData.js";

const lines = (text) => text.split("\n").map((l, i) => ({ n: i + 1, cells: l.split(/[\s,;]+/).filter(Boolean) }));

test("still running, failed before, and copies are read into a time and a flag", () => {
  assert.deepEqual(readMarks(lines("<6000, 3*6000+, 6010+, 120")), [[6000, -1], [6000, 1], [6000, 1], [6000, 1], [6010, 1], [120, 0]]);
  assert.deepEqual(readMarks(lines("50-\n2*.5")), [[50, -1], [0.5, 0], [0.5, 0]]);
  assert.equal(readMarks(lines("120\n340")), null); // nothing marked: read as before
  assert.equal(readMarks(lines("120 0\n340 1")), null);
});

test("a mark it can't carry says where it does work; anything else, what to write", () => {
  assert.throws(() => readMarks(lines("120, [400, 450], 1000+")), /Line 1: this box can't read “\[400”\. Windows .*Type it in, under Data › New dataset/);
  assert.throws(() => readMarks(lines("[400, 450]")), /Type it in/);
  assert.throws(() => readMarks(lines("P1: 120, 1000+")), /Type it in/);
  assert.throws(() => readMarks(lines("300 | (50, inf]")), /Type it in/);
  assert.throws(() => readMarks(lines("1000+\nabout 50")), /Line 2: can't read “about”\. Write 1000\+/);
  assert.throws(() => readMarks(lines("<50+")), /can't read/);
  assert.throws(() => readMarks(lines("99999*200")), /past 10,000 units/);
});

test("the paste box takes them: a check that found a failure, and 45 that didn't", () => {
  const p = parsePastedValues("Hours\n<6000, 44*6000+, 6010+");
  assert.deepEqual([p.rows, p.cols, p.unit], [46, 2, "Hours"]);
  assert.equal(p.csv.split("\n").slice(0, 3).join("|"), "time,censored|6000,-1|6000,1");
  assert.equal(p.csv.split("\n")[46], "6010,1");
  assert.equal(parsePastedValues("120\n340").csv, "time\n120\n340\n"); // as before
  assert.throws(() => parsePastedValues("1000+"), /at least two/);
});
