import { test } from "node:test";
import assert from "node:assert/strict";
import { linkedWearId, meanWear, wearEcho, wearFromSaved, wearLine, wearModel } from "./wear.js";

test("a gamma wear model from typed settings", () => {
  const m = wearModel({ process: "gamma", a: "1.2", b: "4", threshold: "12", unit: "Months", levelUnit: "mm" });
  assert.deepEqual(m, { kind: "wear", source: "params", process: "gamma", alpha: 1.2, beta: 4, threshold: 12,
    unit: "Months", level_unit: "mm" });
  assert.equal(meanWear(m), 0.3);
  assert.equal(wearLine(m), "Wear · 0.3 mm a month · fails at 12 mm");
  assert.equal(wearEcho(m), "Wears 0.3 mm a month on average: a new part reaches 12 mm after about 40 months.");
});

test("a Wiener wear model, and what's refused", () => {
  assert.equal(wearModel({ process: "wiener", a: "0.3", b: "0.2", threshold: "12" }).mu, 0.3);
  assert.equal(wearModel({ process: "gamma", a: "1", b: "", threshold: "12" }), null);
  assert.equal(wearModel({ process: "gamma", a: "1", b: "4", threshold: "2", y0: "3" }).error,
    "The wear limit must be above a new part's wear.");
});


test("wearFromSaved: a saved wear-process model's block, linked by id", () => {
  const results = { wear_block: { kind: "wear", process: "gamma", alpha: 0.04, beta: 48, threshold: 6, unit: "Landings", level_unit: "mm" } };
  const m = wearFromSaved("abc", "Brake pads", results);
  assert.deepEqual(m, { kind: "wear", process: "gamma", alpha: 0.04, beta: 48, threshold: 6, unit: "Landings",
                        level_unit: "mm", source: "saved", modelId: "degradation:abc", name: "Brake pads" });
  assert.equal(linkedWearId(m), "abc");
  assert.equal(wearFromSaved("abc", "x", { life_model: {} }), null);
  assert.equal(linkedWearId({ kind: "wear", source: "params" }), null);
});
