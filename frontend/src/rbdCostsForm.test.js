import { test } from "node:test";
import assert from "node:assert/strict";
import { contractFieldsMissing, costsFromForm } from "./rbdCostsForm.js";

test("the costs stored: blanks left out, the contract only with a target", () => {
  assert.equal(costsFromForm({ rate: "", horizon: "", discount: "0", threshold: "" }), null);
  assert.deepEqual(costsFromForm({ rate: "200", horizon: "", discount: "", threshold: "24",
    contract: { target: "95", penalty_per_point: "1000", cap: "" } }),
  { downtime_rate: 200, downtime_threshold: 24, contract: { target: 95, penalty_per_point: 1000 } });
});

test("the contract says what it still needs", () => {
  assert.equal(contractFieldsMissing({}), null);
  assert.match(contractFieldsMissing({ penalty_per_point: "10" }), /target availability/);
  assert.match(contractFieldsMissing({ target: "120", penalty_per_point: "10" }), /up to 100/);
  // A target alone is a guarantee to check (FLT-J07): no penalty needed.
  assert.equal(contractFieldsMissing({ target: "92" }), null);
  assert.match(contractFieldsMissing({ target: "95", penalty_per_point: "1", cap: "0" }), /cap/);
  assert.equal(contractFieldsMissing({ target: "95", penalty_per_point: "0" }), null);
});
