import { test } from "node:test";
import assert from "node:assert/strict";
import { otherLives } from "./fleetModels.js";

test("a forecast changes only to another plain life in its unit", () => {
  const m = (id, over = {}) => ({ id, name: id, kind: "distribution", distribution: "Weibull", unit: "Hours", ...over });
  const all = [m("now"), m("refit"), m("typed", { unit: "hours" }), m("no unit", { unit: "" }), m("starts", { unit: "Cycles" }),
    m("regression", { kind: "regression" }), m("curve", { distribution: null })];
  assert.deepEqual(otherLives(all, { id: "now", unit: "Hours" }).map((x) => x.id), ["refit", "typed", "no unit"]);
  assert.deepEqual(otherLives(null, { id: "now", unit: "Hours" }), []);
});
