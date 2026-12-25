import { test } from "node:test";
import assert from "node:assert/strict";
import { arrangementsFrom, askProblem, needsK, onlyKText, setKey, setNames } from "./redundancyAsk.js";

const pumps = { position_ids: ["a", "b"], names: ["Pump set 1", "Pump set 2"] };
const bearings = { position_ids: ["w1", "w2", "w3", "w4"], names: ["Wheel 1", "Wheel 2", "Wheel 3", "Wheel 4"] };

test("every look-alike set must be answered before building", () => {
  assert.equal(askProblem([pumps], {}), "Say how Pump set 1 and Pump set 2 work together.");
  assert.equal(askProblem([pumps], { [setKey(pumps)]: { how: "standby" } }), null);
  assert.equal(setNames(bearings), "Wheel 1, Wheel 2, Wheel 3 and Wheel 4");
});

test("answers become the build's arrangements, k kept within 1 to n - 1", () => {
  const got = arrangementsFrom([pumps, bearings], {
    [setKey(pumps)]: { how: "series" }, [setKey(bearings)]: { how: "parallel", k: 3 } });
  assert.deepEqual(got, [{ position_ids: ["a", "b"], how: "series" },
                         { position_ids: ["w1", "w2", "w3", "w4"], how: "parallel", k: 3 }]);
  assert.deepEqual(arrangementsFrom([pumps], { [setKey(pumps)]: { how: "parallel", k: 9 } }),
                   [{ position_ids: ["a", "b"], how: "parallel", k: 1 }]);
});

test("fewer than all, or standby, among three or more needs how many: never a default of 1", () => {
  const motors = { position_ids: ["m1", "m2", "m3", "m4", "m5"], names: ["Motor 1", "Motor 2", "Motor 3", "Motor 4", "Motor 5"] };
  assert.equal(askProblem([motors], { [setKey(motors)]: { how: "parallel" } }),
               "Say how many of Motor 1, Motor 2, Motor 3, Motor 4 and Motor 5 are needed.");
  assert.equal(askProblem([motors], { [setKey(motors)]: { how: "standby" } }),
               "Say how many of Motor 1, Motor 2, Motor 3, Motor 4 and Motor 5 run at once.");
  assert.equal(askProblem([motors], { [setKey(motors)]: { how: "parallel", k: 4 } }), null);
  assert.equal(askProblem([motors], { [setKey(motors)]: { how: "series" } }), null);
  // Of two, 1 is the only answer: nothing more to ask.
  assert.equal(needsK(pumps, { how: "parallel" }), false);
  assert.equal(askProblem([pumps], { [setKey(pumps)]: { how: "parallel" } }), null);
  assert.equal(needsK(motors, { how: "parallel" }), true);
  assert.equal(needsK(motors, {}), false);
});

test("of two, the count is said beside the choice, not first seen later (#1012)", () => {
  assert.equal(onlyKText(pumps, { how: "parallel" }), "1 of 2 needed: either one can do the job.");
  assert.equal(onlyKText(pumps, { how: "standby" }), "1 of 2 runs at once; the other waits to take over.");
  assert.equal(onlyKText(pumps, { how: "series" }), null);
  assert.equal(onlyKText(pumps, {}), null);
  assert.equal(onlyKText(bearings, { how: "parallel" }), null);
});

test("a new mission saves the look-alike answers as sets (MNE-RED-01)", async () => {
  const { groupBodiesFrom } = await import("./redundancyAsk.js");
  const fans = { position_ids: ["f1", "f2", "f3"], names: ["Fan 1", "Fan 2", "Fan 3"] };
  const arr = arrangementsFrom([fans, pumps], { [setKey(fans)]: { how: "parallel", k: 2 }, [setKey(pumps)]: { how: "series" } });
  assert.deepEqual(groupBodiesFrom(arr), [
    { name: "", member_ids: ["f1", "f2", "f3"], k: 2, mode: "active", standby: "cold" },
    { name: "", member_ids: ["a", "b"], k: 2, mode: "active", standby: "cold" },
  ]);
  assert.deepEqual(groupBodiesFrom(arrangementsFrom([pumps], { [setKey(pumps)]: { how: "standby" } })),
                   [{ name: "", member_ids: ["a", "b"], k: 1, mode: "standby", standby: "cold" }]);
});
