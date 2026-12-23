import { test } from "node:test";
import assert from "node:assert/strict";
import { printHead, printLabel, printMeta, printTable } from "./fmeaPrint.js";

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
const names = (t) => t.rows.filter((r) => r.cells).map((r) => r.cells[t.columns.indexOf("Failure mode")]);

test("the printed worksheet has the end effect, after the local and next higher ones", () => {
  const made = printTable({ ...sheet, positions: [{ ...sheet.positions[0], functions: [{ id: "f", text: "Move water", failures: [], modes: [
    mode("a", "Seal leaks", 4, 4, 3, "L", { effects: "Tanker waits", effect_local: "Fuel weeps", effect_next: "Pump stopped" })] }] }] });
  const heads = made.columns.map(printLabel);
  assert.deepEqual(heads.slice(heads.indexOf("Local effect")).slice(0, 3), ["Local effect", "Next higher effect", "End effect"]);
  assert.ok(made.rows.find((r) => r.cells).cells.includes("Tanker waits"));
});

test("the printed worksheet keeps the columns somebody filled in, and says which it left out", () => {
  const t = printTable(sheet);
  assert.ok(t.columns.includes("Recommended action") && t.columns.includes("Severity"));
  for (const h of ["Local effect", "Owner", "Mode criticality"]) assert.ok(!t.columns.includes(h) && t.left.includes(h), h);
  // One row a failure mode, however many tasks it has; the function with none shows as a gap.
  assert.deepEqual(names(t), ["Seal leaks", "Valve stays open", "Bearing seizes", ""]);
  assert.deepEqual(t.rows.filter((r) => r.cells).map((r) => r.mode), [true, true, true, false]);
  // The three scores stay, empty or not: a gap in them is there to be seen.
  const bare = printTable({ ...sheet, positions: [{ ...sheet.positions[0], functions: [sheet.positions[0].functions[1]] }] });
  assert.ok(bare.columns.includes("Severity") && bare.columns.includes("RPN"));
});

test("highest first: by action priority, then RPN, failure modes only", () => {
  assert.deepEqual(names(printTable(sheet, "first")), ["Valve stays open", "Bearing seizes", "Seal leaks"]);
});

// A skid with two pump sets, each its own rows.
const skid = (more = {}) => ({ position: { id: "s", name: "Fuel skid" }, positions: [
  { id: "s", name: "Fuel skid", depth: 0, functions: [], unassigned: [] },
  ...["Pump set 1", "Pump set 2"].map((name, i) => ({ id: name, name, depth: 1, unassigned: [], functions: [{ id: `f${i}`, text: "Move fuel", failures: [],
    modes: [mode(`a${i}`, "Seal leaks", 8, 6, 4, "H", more), mode(`b${i}`, "Casing cracks", 6, 2, 8, "L")] }] }))] });

test("in the tree's order each function heads its failure modes, with its position's place inside the one printed", () => {
  const t = printTable(skid());
  assert.deepEqual(t.rows.map((r) => r.place ?? "row"), ["Pump set 1", "row", "row", "Pump set 2", "row", "row"]);
  assert.equal(t.rows[0].fn, "Move fuel");
  assert.ok(!t.columns.includes("Position") && !t.columns.includes("Function"));
  // The highest first mixes them, so each row says its own.
  const first = printTable(skid(), "first");
  assert.equal(first.columns[0], "Position");
  assert.deepEqual(first.rows.map((r) => r.cells[0]), ["Pump set 1", "Pump set 2", "Pump set 1", "Pump set 2"]);
  assert.equal(first.columns[1], "Function");
  // One position alone isn't named again: the sheet's title is it.
  assert.deepEqual(printTable(sheet).rows.filter((r) => r.fn).map((r) => [r.place, r.fn]), [["", "Move water"], ["", "Hold pressure"]]);
});

test("an action with no status reads Open, as the tab counts it; one with a status keeps it", () => {
  const status = (t) => t.rows.filter((r) => r.cells).map((r) => r.cells[t.columns.indexOf("Action status")]);
  assert.deepEqual(status(printTable(skid({ action: "Check it weekly" }))), ["Open", "", "Open", ""]);
  assert.ok(status(printTable(skid({ action: "Check it weekly", action_status: "done" }))).includes("Done"));
  assert.ok(printTable(skid()).left.includes("Action status")); // no action, no status to give
});

test("a figure behind the criticality that's the same on every row is said once", () => {
  const rated = (t) => ({ ...mode("a", "Seal leaks", 8, 6, 4, "H"), failure_rate: 1.5e-4, time_unit: "hours", operating_time: t });
  const of = (a, b) => printTable({ ...sheet, positions: [{ ...sheet.positions[0], functions: [{ id: "f", text: "Move water", failures: [],
    modes: [rated(a), { ...rated(b), id: "b", text: "Bearing seizes" }] }] }] });
  const t = of(4000, 4000);
  assert.deepEqual(t.same, [{ label: "Failure rate", value: 1.5e-4 }, { label: "Time unit", value: "hours" }, { label: "Operating time", value: 4000 }]);
  assert.ok(!t.columns.includes("Operating time") && !t.left.includes("Operating time"));
  assert.ok(of(4000, 100).columns.includes("Operating time")); // they differ: a column again
});

test("the three scores are headed by their letters", () => {
  assert.deepEqual(["Severity", "Occurrence", "Detection", "RPN", "Effects"].map(printHead), ["S", "O", "D", "RPN", "End effect"]);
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
