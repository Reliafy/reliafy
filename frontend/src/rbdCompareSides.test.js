import { test } from "node:test";
import assert from "node:assert/strict";
import { lessWords, thisLessOther } from "./rbdCompareSides.js";

test("the differences read as this diagram less the other: a gain is a plus, and its range turns with it", () => {
  const c = {
    designs: { a: { name: "This diagram" }, b: { name: "Pump station" } },
    differences: { availability: { method: "simulated", estimate: -0.374, exact: null, lower: -0.38, upper: -0.36, half_width: 0.01 },
      cost: { estimate: 1200, exact: 5, acquisition: 1000, lower: 1100, upper: 1300 } },
    output: { a: { long_run: 0.95 }, b: { long_run: 0.9 }, difference: { long_run: -0.05, window: null, average_output: 0 },
      chance: { target: 92, difference: { estimate: 0.4, lower: 0.3, upper: 0.5 } } },
  };
  const t = thisLessOther(c);
  assert.deepEqual(t.differences.availability, { method: "simulated", estimate: 0.374, exact: null, lower: 0.36, upper: 0.38, half_width: 0.01 });
  assert.deepEqual(t.differences.cost, { estimate: -1200, exact: -5, acquisition: -1000, lower: -1300, upper: -1100 });
  assert.deepEqual(t.output.difference, { long_run: 0.05, window: null, average_output: 0 });
  assert.deepEqual(t.output.chance.difference, { estimate: -0.4, lower: -0.5, upper: -0.3 });
  // The designs' own figures, and what was given, stay as they are.
  assert.deepEqual([t.output.a, t.designs, c.differences.availability.estimate], [c.output.a, c.designs, -0.374]);
  assert.equal(thisLessOther(null), null);
  assert.deepEqual(thisLessOther({ designs: {} }), { designs: {} });
  assert.equal(lessWords("This diagram", "Pump station"), "This diagram less Pump station");
});
