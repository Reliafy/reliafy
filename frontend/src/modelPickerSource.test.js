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

test("a half-typed or worded number is refused, never read as the last number (NEW-J22)", async () => {
  const { numberEntryError } = await import("./modelPickerSource.js");
  // "12 years" typed into the Mean box: "12e" stood there while the model kept 12 hours.
  for (const bad of ["12e", "12 years", "1,000", "12e+", "abc"]) assert.ok(numberEntryError(bad), bad);
  for (const ok of ["", "  ", "105120", "1.2e5", "0.000035", " 42 "]) assert.equal(numberEntryError(ok), null, ok);
  // What the picker emits for it: nothing (Number("12e") is NaN), so the block can't be saved.
  assert.ok(Number.isNaN(Number("12e")));
});

test("the picker holds the block while a newly picked saved model loads, and has no number boxes", async () => {
  const { readFileSync } = await import("node:fs");
  const src = readFileSync(new URL("./components/ModelPicker.jsx", import.meta.url), "utf8");
  // NEW-J10: the dialog kept the previous model until the new one loaded, and Save saved it.
  const pick = src.slice(src.indexOf("const onPickSaved = async"));
  const firstAwait = pick.indexOf("await ");
  assert.ok(pick.indexOf("onChange(null);") > 0 && pick.indexOf("onChange(null);") < firstAwait);
  // NEW-J22: number boxes let a half-typed "12e" stand while the model kept the last number.
  assert.doesNotMatch(src, /type="number"/);
});
