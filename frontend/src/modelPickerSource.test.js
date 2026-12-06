import { test } from "node:test";
import assert from "node:assert/strict";
import { exponentialMean, pickerStartSource } from "./modelPickerSource.js";

test("the picker reopens on the tab the user chose, not Mean (NET-J04)", () => {
  // A new RBD block: Mean first, as before.
  assert.equal(pickerStartSource({ meanEntry: "Mean life, MTBF" }), "mean");
  // Two failure modes ticked then unticked, after picking Type parameters: back on Type parameters.
  assert.equal(pickerStartSource({ meanEntry: "Mean life, MTBF", initialSource: "params" }), "params");
  // A typed model with parameters opens on them; a saved one on Saved model.
  const typed = { source: "params", distribution_id: "weibull",
    params: [{ name: "alpha", value: 100 }, { name: "beta", value: 2 }] };
  assert.equal(pickerStartSource({ meanEntry: "Mean", value: typed }), "params");
  assert.equal(pickerStartSource({ meanEntry: "Mean", value: { source: "saved", modelId: "m1" } }), "saved");
  assert.equal(pickerStartSource({ oneShot: true, value: { kind: "per_demand" } }), "oneshot");
});

test("a typed exponential reopens as its mean where Mean is offered (NET-J07)", () => {
  // A repair saved as MTTR 240 h (rate 1/240): reopens on Mean showing 240, not "Failure rate λ",
  // so a 72 typed next is an MTTR of 72 h, not a rate of 72 per hour.
  const repair = { source: "params", distribution_id: "exponential", params: [{ name: "failure_rate", value: 1 / 240 }] };
  assert.equal(pickerStartSource({ meanEntry: "Mean repair time, MTTR", value: repair }), "mean");
  assert.ok(Math.abs(exponentialMean(repair) - 240) < 1e-9);
  // No Mean choice: the parameters, as before; the tab the user chose still wins.
  assert.equal(pickerStartSource({ value: repair }), "params");
  assert.equal(pickerStartSource({ meanEntry: "Mean", value: repair, initialSource: "params" }), "params");
  assert.equal(exponentialMean({ source: "params", distribution_id: "weibull", params: [] }), null);
  assert.equal(exponentialMean({ source: "params", distribution_id: "exponential", params: [{ name: "failure_rate", value: 0 }] }), null);
});
