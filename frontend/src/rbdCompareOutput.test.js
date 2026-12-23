import test from "node:test";
import assert from "node:assert/strict";
import { compareOutput } from "./rbdCompareOutput.js";

const side = (long_run, window, over = {}) => ({
  long_run, window, average_output: long_run * 100, window_output: window * 100, against: 100, of: "full_output", unit: "MW", ...over,
});
const base = () => ({
  output: {
    a: side(0.98303, 0.98316),
    b: side(0.99256, 0.99259),
    same_basis: true,
    difference: { long_run: 0.00953, window: 0.00943, average_output: 0.953, window_output: 0.943 },
    chance: {
      target: 97, period: 8760, target_from: "a", n_simulations: 10000, level: 0.9,
      a: { probability: 0.0821, upper: 0.0856 },
      b: { probability: 0.0197, upper: 0.0215 },
      difference: { estimate: -0.0624, lower: -0.0663, upper: -0.0585, confidence: 0.9 },
    },
  },
});
const opts = { hoursPerUnit: 1, windowText: "the first 1 year" };

test("each design's production availability, the output it comes to and the chance of falling short, with the differences", () => {
  const t = compareOutput(base(), opts);
  assert.deepEqual(t.columns.map((c) => c.label), [
    "Production availability", "Over the first 1 year", "Average output", "Chance a year falls below 97%, by output"]);
  assert.deepEqual(t.a, [{ value: "98.303%", note: "of 100 MW full output" }, { value: "98.316%" }, { value: "98.3 MW" },
    { value: "8.21%", note: "≤ 8.56%" }]);
  assert.deepEqual(t.b.map((c) => c.value), ["99.256%", "99.259%", "99.26 MW", "1.97%"]);
  assert.deepEqual(t.diff.map((c) => c.value), ["+0.953 points", "+0.943 points", "+0.953 MW", "−6.24 points"]);
  assert.equal(t.diff[3].note, "−6.63 to −5.85");
  assert.match(t.notes.join(" "), /counted on 10,000 simulated years of each design.*this diagram’s target; its difference has a 90% two-sided range\./);
});

test("no target: no chance column; different full outputs: only the output's difference", () => {
  const c = base();
  c.output.chance = null;
  c.output.same_basis = false;
  c.output.b.against = 125;
  c.output.difference = { long_run: null, window: null, average_output: 25.7, window_output: 25.6 };
  const t = compareOutput(c, opts);
  assert.equal(t.columns.length, 3);
  assert.deepEqual(t.diff.map((x) => x.value), ["—", "—", "+25.7 MW"]);
  assert.match(t.notes[0], /different amounts/);
});

test("one design with capacities, or neither", () => {
  const c = base();
  c.output.a = null;
  c.output.chance.a = null;
  delete c.output.chance.difference;
  c.output.difference = { long_run: null, window: null, average_output: null, window_output: null };
  const t = compareOutput(c, opts);
  assert.deepEqual(t.a.map((x) => x.value), ["—", "—", "—", "—"]);
  assert.match(t.notes[0], /Only design B has capacities/);
  assert.equal(compareOutput({ designs: {} }, opts), null);
  assert.equal(compareOutput(null), null);
});
