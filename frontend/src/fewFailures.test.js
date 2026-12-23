import test from "node:test";
import assert from "node:assert/strict";
import { fewFailures } from "./fewFailures.js";

test("one failure or none: said with the counts, whatever way the failure was entered", () => {
  const one = fewFailures({ failed: 1, running: 45, left: 0, interval: 0 });
  assert.deepEqual([one.failures, one.total], [1, 46]);
  assert.match(one.words, /^One failure in 46 rows: most distributions need two\./);
  // Found failed at its first inspection: a failure all the same.
  assert.deepEqual(fewFailures({ failed: 0, running: 45, left: 1, interval: 0 }).failures, 1);
  assert.match(fewFailures({ failed: 0, running: 12 }).words, /^No failure in 12 rows/);
  assert.match(one.words, /chance per check/);
});

test("two failures, a single row or no counts: nothing is said", () => {
  assert.equal(fewFailures({ failed: 2, running: 45 }), null);
  assert.equal(fewFailures({ failed: 1, running: 0 }), null);
  assert.equal(fewFailures({ failed: 1, running: 20, interval: 3 }), null);
  assert.equal(fewFailures(null), null);
});
