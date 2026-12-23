import { test } from "node:test";
import assert from "node:assert/strict";
import { printLabel, printMeta, printTable } from "./fmeaPrint.js";

const mode = (id, text, s, o, d, ap, more = {}) => ({ id, text, severity: s, occurrence: o, detection: d, ap, rpn: s * o * d, ...more });
const sheet = {
  position: { id: "p", name: "Pump set 1", tag: "PS-1", inside: ["Karri Flat pumping station"] },
  positions: [{ id: "p", name: "Pump set 1", depth: 0, unassigned: [], functions: [
    { id: "f1", text: "Move water", failures: [], modes: [
      mode("a", "Seal leaks", 4, 4, 3, "L"),
      mode("b", "Valve stays open", 9, 4, 9, "H", { action: "Test it yearly",
        decision: { outcome: "failure_finding", tasks: [{ id: "t1", text: "Test" }, { id: "t2", text: "Look" }] } }),
      mode("c", "Bearing seizes", 9, 4, 2, "H"),
    ] },
    { id: "f2", text: "Hold pressure", failures: [], modes: [] },
  ] }],
};
const names = (t) => t.rows.map((r) => r.cells[t.columns.indexOf("Failure mode")]);

test("the printed worksheet has the end effect, after the local and next higher ones", () => {
  const made = printTable({ ...sheet, positions: [{ ...sheet.positions[0], functions: [{ id: "f", text: "Move water", failures: [], modes: [
    mode("a", "Seal leaks", 4, 4, 3, "L", { effects: "Tanker waits", effect_local: "Fuel weeps", effect_next: "Pump stopped" })] }] }] });
  const heads = made.columns.map(printLabel);
  assert.deepEqual(heads.slice(heads.indexOf("Local effect")).slice(0, 3), ["Local effect", "Next higher effect", "End effect"]);
  assert.ok(made.rows[0].cells.includes("Tanker waits"));
});

test("the printed worksheet keeps the columns somebody filled in, and says which it left out", () => {
  const t = printTable(sheet);
  assert.ok(t.columns.includes("Recommended action") && t.columns.includes("Severity"));
  for (const h of ["Local effect", "Owner", "Mode criticality"]) assert.ok(!t.columns.includes(h) && t.left.includes(h), h);
  // One row a failure mode, however many tasks it has; the function with none shows as a gap.
  assert.deepEqual(names(t), ["Seal leaks", "Valve stays open", "Bearing seizes", ""]);
  assert.deepEqual(t.rows.map((r) => r.mode), [true, true, true, false]);
  // The three scores stay, empty or not: a gap in them is there to be seen.
  const bare = printTable({ ...sheet, positions: [{ ...sheet.positions[0], functions: [sheet.positions[0].functions[1]] }] });
  assert.ok(bare.columns.includes("Severity") && bare.columns.includes("RPN"));
});

test("highest first: by action priority, then RPN, failure modes only", () => {
  assert.deepEqual(names(printTable(sheet, "first")), ["Valve stays open", "Bearing seizes", "Seal leaks"]);
});

test("an account with the FME(C)A alone has no functional failure column to be told about", () => {
  const t = printTable({ ...sheet, fmea_only: true });
  assert.ok(!t.columns.includes("Functional failure") && !t.left.includes("Functional failure"));
});

test("the line under the heading: where it is, its tag and the day, with nothing left dangling", () => {
  assert.equal(printMeta(sheet, "22 Dec 2026"), "In Karri Flat pumping station · Tag PS-1 · 22 Dec 2026");
  assert.equal(printMeta({ position: { name: "Pump" } }, null), "");
  assert.equal(printMeta({ position: { name: "FT-90", rev: "B" } }, "22 Dec 2026"), "Revision B · 22 Dec 2026");
});
