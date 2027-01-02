// Run with: node --test src/
// The Data section's upload: "Group by" a column, one sheet
// saved as several datasets. Rows counted per dataset, blank values left out,
// and names that don't clash with saved datasets. No column reading happens
// here (that's at fit time), so there are no per-dataset x/c checks.
import { test } from "node:test";
import assert from "node:assert/strict";
import {
  blankWarning, emptyRows, parseCsv, readSheet, splitNames, splitPlan, splitRoom, splitSheet, sourceStem, withoutBlankRows, withoutRowsBelowZero,
  withoutValueRows,
} from "./datasetSplit.js";

// A sheet shaped like a joint industry template: one row per unit, the
// equipment class in its own column.
const SHEET = [
  "Tag,Equipment class,Hours,Status,Qty",
  "T-1,Transformer,1200,Failed,1",
  "M-1,Coal mill,300,Failed,2",
  "T-2,Transformer,4000,Running,1",
  "P-1,Boiler feed pump,,Failed,1",
  "M-2,Coal mill,450,Running,1",
  "X-1,,900,Failed,1",
  '"M-3, spare","Coal mill",610,Failed,1',
  ",,,,",
  "X-2,  ,100,Running,1",
  "P-2,Boiler feed pump,abc,Running,1",
].join("\r\n");

test("CSV is read cell for cell, quotes and CRLF included; blank rows skipped", () => {
  const s = parseCsv(SHEET);
  assert.deepEqual(s.header, ["Tag", "Equipment class", "Hours", "Status", "Qty"]);
  assert.equal(s.rows.length, 9); // the row of commas alone is no row
  assert.deepEqual(s.rows[6], ["M-3, spare", "Coal mill", "610", "Failed", "1"]);
  assert.deepEqual(parseCsv('a,b\n"x ""y""",2').rows, [['x "y"', "2"]]);
});

test("each value its own dataset, in first-seen order; blank values left out and counted", () => {
  const { groups, blank } = splitSheet(parseCsv(SHEET), "Equipment class");
  assert.deepEqual(groups.map((g) => [g.value, g.rows.length]),
    [["Transformer", 2], ["Coal mill", 3], ["Boiler feed pump", 2]]);
  assert.equal(blank, 2); // X-1 and the whitespace-only X-2
  assert.equal(blankWarning(blank, "Equipment class"), "Rows with no Equipment class are left out: 2");
  assert.equal(blankWarning(0, "Equipment class"), null);
  assert.deepEqual(splitSheet(parseCsv(SHEET), "Nope"), { groups: [], blank: 0 });
});

test("the plan: each dataset's name and row count, before anything is saved", () => {
  const plan = splitPlan(parseCsv(SHEET), "Equipment class", ["plant – transformer"], "plant");
  assert.deepEqual(plan, { blank: 2, parts: [
    { value: "Transformer", name: "plant – Transformer (2)", rows: 2 },
    { value: "Coal mill", name: "plant – Coal mill", rows: 3 },
    { value: "Boiler feed pump", name: "plant – Boiler feed pump", rows: 2 },
  ] });
});

test("a file with no header row: columns named col 1, col 2, … as the server names them", () => {
  const s = readSheet("A,1,0\nB,2,1\nA,3,0\n", true);
  assert.deepEqual(s.header, ["col 1", "col 2", "col 3"]);
  assert.equal(s.rows.length, 3);
  assert.deepEqual(splitPlan(s, "col 1", [], "f").parts.map((p) => [p.name, p.rows]), [["f – A", 2], ["f – B", 1]]);
  assert.deepEqual(readSheet("a,b\n1,2\n").header, ["a", "b"]);
});

test("names: the typed dataset name, then the value (never the value alone)", () => {
  assert.deepEqual(splitNames(["A", "B"], [], "Controller warranty records"),
    ["Controller warranty records – A", "Controller warranty records – B"]);
  assert.deepEqual(splitNames(["Transformer", "Coal mill"], ["plant – transformer"], "plant"),
    ["plant – Transformer (2)", "plant – Coal mill"]);
  assert.deepEqual(splitNames(["Pump"], [], ""), ["Pump"]);
  assert.equal(sourceStem("JIP data.xlsx"), "JIP data");
  assert.equal(sourceStem("plant.csv"), "plant");
});

test("the free plan's cap: says how many fit before saving", () => {
  const billing = { billing_enabled: true, plan_caps: { datasets: 3 }, usage: { datasets: 1 } };
  assert.equal(splitRoom(billing, 2), null);
  const over = splitRoom(billing, 3);
  assert.equal(over.room, 2);
  assert.match(over.text, /makes 3 datasets, but your free plan allows 3 saved datasets: you can save 2 more/);
  assert.match(splitRoom({ ...billing, usage: { datasets: 3 } }, 2).text, /none of these 2 fit/);
  assert.equal(splitRoom({ ...billing, plan_caps: { datasets: null } }, 9), null); // Pro
  assert.equal(splitRoom({ billing_enabled: false }, 9), null); // self-hosted
});

test("leaving out the rows with no value: only those go, every other cell as written", () => {
  const text = 'unit,hours,status,note\nA,100,F,"a, b"\nB,,S,\nC,-5,F,x\nD,  ,F,"say ""hi"""\n';
  const out = withoutBlankRows(text, "hours");
  assert.equal(out.left, 2);
  assert.equal(out.text, 'unit,hours,status,note\nA,100,F,"a, b"\nC,-5,F,x');
  assert.deepEqual(parseCsv(out.text).rows.map((r) => r[0]), ["A", "C"]);
  // No header row: the columns are written as the server names them, so the reading still matches.
  const bare = withoutBlankRows("1,F\n,S\n3,F", "col 1", true);
  assert.equal(bare.left, 1);
  assert.equal(bare.text, "col 1,col 2\n1,F\n3,F");
  // A column it can't find: nothing changes.
  assert.deepEqual(withoutBlankRows(text, "age"), { text, left: 0 });
});

test("the rows whose number cell isn't a number are left out by their values, the rest as they were", () => {
  const text = 'tag,hrs,status\nSP-101,"14,010",Running\nSP-103,"l0,740",Failed\nSP-104,"11,190",Failed';
  const out = withoutValueRows(text, "hrs", ["l0,740"]);
  assert.equal(out.left, 1);
  assert.equal(out.text, 'tag,hrs,status\nSP-101,"14,010",Running\nSP-104,"11,190",Failed');
  assert.deepEqual(withoutValueRows(text, "nope", ["l0,740"]), { text, left: 0 });
});

test("rows below 0 and rows with no time at all are found and left out, the rest as written", () => {
  const text = "id,age,ok,bad\na,-3,,\nb,,,\nc,14,,\nd,,2,5\ne,0,,\nf,-0.5,,";
  const out = withoutRowsBelowZero(text, "age");
  assert.equal(out.left, 2);
  assert.equal(out.text, "id,age,ok,bad\nb,,,\nc,14,,\nd,,2,5\ne,0,,");
  assert.deepEqual(emptyRows(text, ["age", "ok", "bad"]), [2]);
  assert.deepEqual(emptyRows(text, ["age", "nope"]), []);
});
