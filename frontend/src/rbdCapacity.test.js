import test from "node:test";
import assert from "node:assert/strict";
import {
  capacityFromRows, capacityRows, capacitySummary, hasCapacity, outputAnswer, pctNear1,
} from "./rbdCapacity.js";

test("rows round-trip a number and levels", () => {
  assert.deepEqual(capacityRows(250), [{ value: "250", share: "100" }]);
  assert.deepEqual(capacityRows(null), []);
  const levels = [{ value: 200, probability: 0.1 }, { value: 250, probability: 0.9 }];
  assert.deepEqual(capacityFromRows(capacityRows(levels)), { value: levels, valid: true });
  assert.deepEqual(capacityFromRows([{ value: "250", share: "100" }]), { value: 250, valid: true });
});

test("empty rows are no capacity; bad rows say why", () => {
  assert.deepEqual(capacityFromRows([{ value: "", share: "" }]), { value: null, valid: true });
  assert.deepEqual(capacityFromRows([{ value: "", share: "100" }]), { value: null, valid: true });
  assert.match(capacityFromRows([{ value: "-1", share: "100" }]).error, /positive/);
  assert.match(capacityFromRows([{ value: "5", share: "60" }, { value: "4", share: "30" }]).error, /add up to 100%/);
  assert.match(capacityFromRows([{ value: "5", share: "" }]).error, /share/);
});

test("summary and presence", () => {
  assert.equal(capacitySummary(null), "none");
  assert.equal(capacitySummary(250, "kW"), "250 kW");
  assert.equal(capacitySummary([{ value: 200, probability: 0.1 }, { value: 250, probability: 0.9 }]), "2 levels, up to 250");
  assert.equal(hasCapacity({ nodes: [{ data: {} }, { data: { capacity: 5 } }] }), true);
  assert.equal(hasCapacity({ nodes: [{ data: { capacity: [] } }] }), false);
  // A degrading block's stages carry the capacity.
  assert.equal(hasCapacity({ nodes: [{ data: { model: { kind: "degrading", stages: [] } } }] }), true);
});

test("percentages near 1 keep the figures that matter", () => {
  assert.equal(pctNear1(0.99598), "99.60%");
  assert.equal(pctNear1(0.9999), "99.990%");
  assert.equal(pctNear1(0.6458), "64.6%");
  assert.equal(pctNear1(1), "100.0%");
  assert.equal(pctNear1(null), "—");
});

test("the answer card's production rows: of the demand, or of the full output with none set", () => {
  const p = { kind: "repairable", demand: 100, capacity_unit: "MW", production_availability: 0.9830, full_output: 100, share_of_full: 0.9830,
    period: { length: 8760, production_availability: 0.9841 }, lost_by: [{ id: "a", label: "Inverters", gain: 0.015, share: 0.88 }] };
  assert.deepEqual(outputAnswer(p, { windowed: true, over: "over the first year" }),
    { value: "98.4%", of: "of the 100 MW demand delivered", over: "over the first year", worst: p.lost_by[0] });
  assert.equal(outputAnswer(p).over, "in the long run");
  assert.equal(outputAnswer(p).value, "98.3%");
  // Production counted over a period of its own isn't the card's stretch.
  assert.equal(outputAnswer({ ...p, period: { ...p.period, from_settings: true } }, { windowed: true, over: "over the first year" }).over, "in the long run");
  const { demand, production_availability, ...free } = p;
  assert.equal(outputAnswer(free).of, "of its 100 MW full output delivered");
  assert.equal(outputAnswer(null), null);
  assert.equal(outputAnswer({ ...p, kind: "reliability" }), null);
});
