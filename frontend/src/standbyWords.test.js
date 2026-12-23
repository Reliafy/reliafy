import test from "node:test";
import assert from "node:assert/strict";
import { describeStandby, hasOwnUnits, kindOf, spareSteps, standbyCounts, standbyUnits, standbyWaiting, tidyOwn } from "./standbyWords.js";

const W = (a, b) => ({ distribution_id: "weibull", params: [{ name: "alpha", value: a }, { name: "beta", value: b }] });

test("describes the arrangement in plant words", () => {
  assert.equal(describeStandby({ k: 2, spares: 1, dormancy: 0.3 }), "2 running, 1 warm spare ageing at 30% while waiting");
  assert.equal(describeStandby({ k: 2, spares: 1, dormancy: 0.3, startProb: 0.95 }),
    "2 running, 1 warm spare ageing at 30% while waiting; each spare starts 95% of the time");
  assert.equal(describeStandby({ spares: 2, dormancy: 0 }), "1 running, 2 cold spares (not ageing while waiting)");
  assert.equal(describeStandby({ spares: 1, dormancy: 1 }), "1 running, 1 hot spare (ageing as if running)");
  assert.equal(describeStandby({ spares: 1, cold: true }), "1 running, 1 cold spare (not ageing while waiting)");
});

test("names the units with models of their own", () => {
  assert.match(describeStandby({ k: 2, spares: 2, dormancy: 0, spareModels: [W(50, 1.5)] }), /spare 1 has its own model$/);
  assert.match(describeStandby({ k: 2, spares: 1, dormancy: 0, runningModels: [null, W(1, 2)], spareModels: [W(3, 1)] }),
    /running unit 2 and spare 1 have their own models$/);
  assert.match(describeStandby({ spares: 2, dormancy: 0, standbyModel: W(3, 1) }), /the spares have their own models$/);
});

test("lists the units in order, each on its own model or the default", () => {
  const units = standbyUnits({ model: W(100, 2), standbyModel: W(80, 2), k: 2, spares: 2, spareModels: [null, W(50, 1)],
    runningModels: [W(90, 2)] });
  assert.deepEqual(units.map((u) => [u.label, u.own, u.model.params[0].value]), [
    ["Running unit 1", true, 90], ["Running unit 2", false, 100], ["Spare 1", false, 80], ["Spare 2", true, 50],
  ]);
  assert.equal(hasOwnUnits({ spareModels: [null] }), false);
  assert.equal(hasOwnUnits({ spareModels: [null, W(1, 1)] }), true);
  assert.equal(kindOf({ dormancy: 0.5 }), "warm");
});

test("tidies a per-unit list to its count", () => {
  assert.deepEqual(tidyOwn([W(1, 1), null, null], 3), [W(1, 1)]);
  assert.equal(tidyOwn([null, null], 2), null);
  assert.deepEqual(tidyOwn([null, W(1, 1), W(2, 2)], 2), [null, W(1, 1)]);
});

test("a standby block's line leads with its counts when several run", () => {
  assert.equal(standbyCounts({ k: 4, spares: 3, dormancy: 0 }), "4 running + 3 spares");
  assert.equal(standbyCounts({ k: 2, spares: 1, dormancy: 0.3 }), "2 running + 1 spare");
  assert.equal(standbyCounts({ spares: 2, dormancy: 1 }), "2 spares");
  assert.equal(standbyCounts({ cold: true }), "1 spare");
  assert.deepEqual([{ dormancy: 0 }, { dormancy: 0.3 }, { dormancy: 1 }, { cold: true }].map(standbyWaiting), ["cold", "warm (0.3)", "hot", "cold"]);
});

test("one more spare is counted in spares, not in the group's units", () => {
  const nodes = [{ id: "sb1", data: { kind: "standby", k: 4, spares: 2 } }, { id: "sb2", data: { kind: "standby", spares: 1 } }];
  const row = (block_id, from, lever = "standby.units") => ({ lever, block_id, shown_value: from, shown_to: from + 1 });
  assert.deepEqual(spareSteps(row("sb1", 6), nodes), [2, 3]);
  assert.deepEqual(spareSteps(row("sb2", 2), nodes), [1, 2]);
  assert.equal(spareSteps(row("sb3", 2), nodes), null);
  assert.equal(spareSteps(row("sb1", 1, "repair_crews"), nodes), null);
});
