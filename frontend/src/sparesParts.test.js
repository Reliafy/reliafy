import { test } from "node:test";
import assert from "node:assert/strict";
import { MOST_PARTS, byRisk, keepPart, partRow, partsCsv, shortCount } from "./sparesParts.js";

const out = (spares, units = 6) => ({ units, part: { spares: { status: "ok", expected_demand: 0.29, hold: 1, ...spares } } });
const typed = (partName, spares = { lead_time: "26" }) => ({ form: { partName, spares }, model: { source: "params" } });

test("a part's row holds its answer and what was typed for it", () => {
  const row = partRow(out({ stock: 0, to_order: 1, risk_at_stock: 0.25 }), typed(" Motor "));
  assert.deepEqual({ ...row, typed: null }, { name: "Motor", units: 6, repairable: false, wait: "26 weeks", expected: 0.29, hold: 1, stock: 0, short: 1, risk: 0.25, typed: null });
  assert.equal(row.typed.form.spares.lead_time, "26");
  // No stock typed: nothing to be short of. A pool waits for its repair.
  const pool = partRow(out({ repairable: true }), typed("Pump", { turnaround: "1", turnaround_unit: "months" }));
  assert.deepEqual([pool.stock, pool.short, pool.risk, pool.wait], [null, null, null, "1 month"]);
  assert.equal(partRow({ part: { spares: { status: "too_long" } } }, typed("x")), null);
  assert.equal(partRow({ part: null }, typed("x")), null);
});

test("a part worked out again keeps one row, whatever its case; the riskiest reads first", () => {
  const row = (name, risk, hold = 1) => ({ name, risk, hold });
  let list = keepPart([], row("Motor", 0.25));
  list = keepPart(list, row("Bearing", 0.095));
  list = keepPart(list, row("motor", 0.04, 2));
  list = keepPart(list, row("Coupling", null));
  assert.deepEqual(list.map((r) => r.name), ["motor", "Bearing", "Coupling"]);
  assert.deepEqual(byRisk(list).map((r) => r.name), ["Bearing", "motor", "Coupling"]);
  assert.equal(keepPart(list, null), list);
  let many = [];
  for (let i = 0; i < MOST_PARTS + 3; i += 1) many = keepPart(many, row(`p${i}`, 0.1));
  assert.equal(many.length, MOST_PARTS);
  assert.equal(many[0].name, "p3");
});

test("the CSV has a row a part, in the table's order", () => {
  const rows = partsCsv([partRow(out({ stock: 1, to_order: 0, risk_at_stock: 0.045 }), typed("Gearbox")),
    partRow(out({ stock: 0, to_order: 1, risk_at_stock: 0.25 }), typed(""))]);
  assert.equal(rows[0].length, 8);
  assert.deepEqual(rows[1], ["Not named", 6, "26 weeks", 0.29, 1, 0, 1, 0.25]);
  assert.equal(rows[2][0], "Gearbox");
});

test("how many are short, of the parts with a stock given", () => {
  const row = (short) => ({ name: "x", short });
  assert.deepEqual(shortCount([row(1), row(0), row(3), row(null)]), { short: 2, of: 3, unknown: 1 });
  assert.equal(shortCount([row(null)]), null);
  assert.equal(shortCount([]), null);
});
