import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { deleteEntry } from "./confirm.js";
import { rbdDeleteConfirm, rbdItem } from "./rbdDelete.js";

test("FLT-J02: the RBD page's ⋯ menu has Delete…, confirmed in the app's own dialog", () => {
  const sample = / \(sample\)$/;
  assert.equal(deleteEntry(rbdItem({ id: "r1", name: "Truck — Roster week" }, sample)).label, "Delete…");
  assert.equal(deleteEntry(rbdItem({ id: "r1", name: "Shared", readOnly: true }, sample)).label, "Remove from my view");
  assert.deepEqual(rbdItem({ name: "Pump (sample)", readOnly: true }, sample), { name: "Pump", read_only: true, is_sample: true });
  const c = rbdDeleteConfirm({ id: "r1", name: "Truck — Roster week" });
  assert.equal(c.title, "Delete this diagram?");
  assert.match(c.body, /Truck — Roster week/);
  assert.equal(c.destructive, true);
  assert.match(rbdDeleteConfirm({ name: "Pump (sample)", readOnly: true }, / \(sample\)$/).title, /Remove this sample/);
  const src = readFileSync(new URL("./views/RbdBuilder.jsx", import.meta.url), "utf8");
  assert.match(src, /<DeleteMenuItem item=\{rbdItem\(meta, SAMPLE_SUFFIX\)\} onDelete=\{onDelete\}/);
  assert.match(src, /await confirm\(rbdDeleteConfirm\(meta, SAMPLE_SUFFIX, keptInIssues\("rbds", meta\.id\)\)\)/);
  assert.match(src, /await deleteRbd\(meta\.id\)/);
  assert.doesNotMatch(src, /window\.confirm/);
});
