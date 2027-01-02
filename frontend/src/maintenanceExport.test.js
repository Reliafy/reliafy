import assert from "node:assert/strict";
import test from "node:test";
import { EXPORT_FORMATS, madeText, makingText, pollDelay } from "./maintenanceExport.js";

test("how a file being made reads", () => {
  assert.equal(makingText(null), "Starting…");
  assert.equal(makingText({ table: "", done: 0, of: 0 }), "Starting…");
  assert.equal(makingText({ table: "Work orders", done: 8, of: 27 }), "Making it: work orders (9 of 27)");
});

test("how a file that's there reads", () => {
  const made_at = new Date(Date.now() - 5 * 60_000).toISOString();
  assert.equal(madeText({ made_at, rows: 12400, size: 3.4 * 1048576 }), "Made 5 min ago: 12,400 rows, 3.4 MB. Kept for a day.");
  assert.equal(madeText({ made_at, rows: 1, size: 100 }), "Made 5 min ago: 1 row, 1 KB. Kept for a day.");
  assert.equal(madeText(null), "");
});

test("the page asks often at first, then less", () => {
  assert.ok(pollDelay(0) < pollDelay(20));
  assert.deepEqual(EXPORT_FORMATS.map((f) => f.id), ["xlsx", "zip"]);
});
