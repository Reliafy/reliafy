import { test } from "node:test";
import assert from "node:assert/strict";
import { backupDoneText, backupProblem, backupStart } from "./backup.js";

test("a new backup starts at 2 in all, any 1 running; a position in a set adds one more to it", () => {
  assert.deepEqual(backupStart(null), { total: "2", mode: "active" });
  assert.deepEqual(backupStart({ n: 2, k: 1, mode: "standby" }), { total: "3", mode: "standby" });
});

test("how many in all is above what there is now, up to 12", () => {
  assert.equal(backupProblem("2"), null);
  assert.match(backupProblem("1"), /from 2 to 12/);
  assert.match(backupProblem("2", 2), /from 3 to 12/);
  assert.match(backupProblem("13"), /from 2 to 12/);
  assert.match(backupProblem("2.5"), /whole number/);
});

test("what's said once added", () => {
  assert.equal(backupDoneText({ positions: [{ name: "Controller 2" }], mode: "active", set: { n: 2 }, undo: { created: true } }),
               "Added Controller 2: any 1 of 2 running.");
  assert.equal(backupDoneText({ positions: [{ name: "Fan B" }, { name: "Fan C" }], mode: "standby", set: { n: 3 }, undo: { created: true } }),
               "Added Fan B and Fan C: 1 running, 2 on cold standby.");
  assert.equal(backupDoneText({ positions: [{ name: "Pump 3" }], set: { name: "Pumps", n: 3 }, undo: { created: false } }), "Added Pump 3 to Pumps.");
});
