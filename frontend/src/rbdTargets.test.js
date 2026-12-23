import { test } from "node:test";
import assert from "node:assert/strict";
import { furthestFirst, toGain } from "./rbdTargets.js";

const b = (id, current, required) => ({ id, current, required });

test("the block furthest from what it needs comes first, one with no life yet last", () => {
  const rows = furthestFirst([b("motor", 0.98, 0.985), b("new part", null, 0.97), b("seal", 0.9231, 0.9629), b("pump", 0.97, 0.96)]);
  assert.deepEqual(rows.map((r) => r.id), ["seal", "motor", "pump", "new part"]);
  // Nothing to compare: as drawn.
  assert.deepEqual(furthestFirst([b("a", null, 0.9), b("c", null, 0.99)]).map((r) => r.id), ["a", "c"]);
});

test("what's to gain is in points, at the figures shown beside it", () => {
  assert.equal(toGain(b("seal", 0.9231, 0.9629)), "+4.0");
  assert.equal(toGain(b("pump", 0.97, 0.96)), "−1.0");
  assert.equal(toGain(b("sil", 0.9999, 0.99995)), "+0.0050");
  assert.equal(toGain(b("new part", null, 0.97)), "—");
});
