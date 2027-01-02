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

test("a plain upload spots a warranty table and leaves life data alone (WQA-J03)", async () => {
  const { looksLikeWarrantyTable } = await import("./warrantyTable.js");
  const { parsePreview } = await import("./datasetGuess.js");
  const read = (text) => { const p = parsePreview(text, { rows: 1000 }); return looksLikeWarrantyTable(p.columns, p.preview); };
  // The service centre's staircase: ship month, shipped, then returns by calendar month.
  const staircase = "ship_month,shipped,returned_2026-01,returned_2026-02,returned_2026-03\n"
    + "2026-01,800,11,12,20\n2026-02,950,,15,11\n2026-03,900,,,16\n";
  assert.equal(read(staircase), true);
  assert.equal(read(WARRANTY_EXAMPLE.text), true);
  assert.equal(read(WARRANTY_EXAMPLE_AGE.text), true);
  // No staircase, but a "Shipped" column of whole units with counts after it.
  assert.equal(read("Batch,Units shipped,M1,M2\nA,100,3,4\nB,120,2,5\n"), true);
  // Life data and covariates are not: times with decimals, a status column, too few columns, counts above shipped.
  assert.equal(read("unit,hours,status\nA,120.5,0\nB,300,1\n"), false);
  assert.equal(read("unit,hours,load,temp\nA,120.5,3,40\nB,300,2,45\n"), false);
  assert.equal(read("unit,hours,load,temp\nA,120,3,40\nB,300,2,45\n"), false);
  assert.equal(read("Batch,Shipped,M1,M2\nA,5,3,4\nB,120,2,5\n"), false);
});
