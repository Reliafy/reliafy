import test from "node:test";
import assert from "node:assert/strict";
import { onFitting, requestFitting, takeFitting } from "./fittingRequest.js";

test("a fitting ask is held for its position, taken once, and heard by an open panel", () => {
  const heard = [];
  const off = onFitting((id) => heard.push(id));
  requestFitting("p1", "replace");
  assert.deepEqual(heard, ["p1"]);
  assert.equal(takeFitting("p2"), null);
  assert.equal(takeFitting("p1"), "replace");
  assert.equal(takeFitting("p1"), null);
  off();
  requestFitting("p3", "fit");
  assert.deepEqual(heard, ["p1"]);
});
