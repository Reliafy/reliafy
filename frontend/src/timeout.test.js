// Run with: node --test src/
import { test } from "node:test";
import assert from "node:assert/strict";
import { TimedOut, withTimeout } from "./timeout.js";

test("a request that answers in time gives its answer", async () => {
  assert.equal(await withTimeout(async () => 42, 1000), 42);
  await assert.rejects(withTimeout(async () => { throw new Error("no"); }, 1000), /no/);
});

test("a request that never answers is aborted and says so", async () => {
  let aborted = false;
  const stuck = (signal) => new Promise(() => { signal.addEventListener("abort", () => { aborted = true; }); });
  await assert.rejects(withTimeout(stuck, 20, "Making the RBD took too long."), (e) => {
    assert.ok(e instanceof TimedOut);
    assert.equal(e.message, "Making the RBD took too long.");
    return true;
  });
  assert.equal(aborted, true);
});
