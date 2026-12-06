import { test } from "node:test";
import assert from "node:assert/strict";
import { pickerStartSource } from "./modelPickerSource.js";

test("the picker reopens on the tab the user chose, not Mean (NET-J04)", () => {
  // A new RBD block: Mean first, as before.
  assert.equal(pickerStartSource({ meanEntry: "Mean life, MTBF" }), "mean");
  // Two failure modes ticked then unticked, after picking Type parameters: back on Type parameters.
  assert.equal(pickerStartSource({ meanEntry: "Mean life, MTBF", initialSource: "params" }), "params");
  // A typed model with parameters opens on them; a saved one on Saved model.
  const typed = { source: "params", distribution_id: "exponential", params: [{ name: "failure_rate", value: 0.1 }] };
  assert.equal(pickerStartSource({ meanEntry: "Mean", value: typed }), "params");
  assert.equal(pickerStartSource({ meanEntry: "Mean", value: { source: "saved", modelId: "m1" } }), "saved");
  assert.equal(pickerStartSource({ oneShot: true, value: { kind: "per_demand" } }), "oneshot");
});
