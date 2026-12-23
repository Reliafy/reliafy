import test from "node:test";
import assert from "node:assert/strict";
import { crewLimit } from "./constants.js";

test("the limit on repair crews, in either shape a diagram keeps it, or none", () => {
  assert.equal(crewLimit({ repair_crews: { crews: 2 } }), 2);
  assert.equal(crewLimit({ repair_crews: 3 }), 3);
  assert.equal(crewLimit({}), 0);
  assert.equal(crewLimit({ repair_crews: null }), 0);
});
