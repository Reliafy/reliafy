import { test } from "node:test";
import assert from "node:assert/strict";
import { WARRANTY_EXAMPLE, WARRANTY_EXAMPLE_AGE, WARRANTY_LAYOUTS, warrantyKey, warrantyView } from "./warrantyTable.js";

test("the layouts are the two the server reads", () => {
  assert.deepEqual(WARRANTY_LAYOUTS.map((o) => o.value), ["warranty", "warranty_age"]);
});

test("each example's text is its table", () => {
  for (const ex of [WARRANTY_EXAMPLE, WARRANTY_EXAMPLE_AGE]) {
    const lines = ex.text.split("\n").map((l) => l.split(","));
    assert.deepEqual(lines[0], ex.columns);
    assert.deepEqual(lines.slice(1), ex.rows);
  }
});

test("a change to the text, layout or unit is a new key", () => {
  const k = warrantyKey("a,1,2", "warranty", "Months");
  assert.notEqual(k, warrantyKey("a,1,2", "warranty_age", "Months"));
  assert.notEqual(k, warrantyKey("a,1,2", "warranty", "Weeks"));
  assert.equal(k, warrantyKey("a,1,2", "warranty", " Months "));
});

test("the view: empty, reading, error and ok, only for the latest key", () => {
  const key = warrantyKey("t", "warranty", "Months");
  assert.equal(warrantyView("", null).state, "empty");
  assert.equal(warrantyView(key, null).state, "reading");
  assert.equal(warrantyView(key, { text: "old", result: {} }).state, "reading");
  assert.deepEqual(warrantyView(key, { text: key, error: "No shipments" }), { state: "error", error: "No shipments" });
  const ok = warrantyView(key, { text: key, result: { summary: "3 shipments", shipments: [{ label: "Jun" }],
                                                      columns: ["xl"], rows: [["0"]], n_rows: 6, counts: {} } });
  assert.equal(ok.state, "ok");
  assert.equal(ok.nRows, 6);
  assert.equal(ok.shipments[0].label, "Jun");
});
