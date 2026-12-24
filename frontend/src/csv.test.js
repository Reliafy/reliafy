// Run with: node --test src/
import { test } from "node:test";
import assert from "node:assert/strict";
import { csvCell, sheetCell, sheetCsv, toCsv } from "./csv.js";

test("text that starts like a formula is kept as text", () => {
  assert.equal(csvCell("=SUM(A1:A2)"), "'=SUM(A1:A2)");
  assert.equal(csvCell("+1"), "'+1");
  assert.equal(csvCell("-2"), "'-2");
  assert.equal(csvCell("@cmd"), "'@cmd");
  assert.equal(csvCell("\t=1"), "'\t=1");
});

test("numbers and ordinary text are unchanged", () => {
  assert.equal(csvCell(-2.5), "-2.5");
  assert.equal(csvCell(0), "0");
  assert.equal(csvCell("Pump A"), "Pump A");
  assert.equal(csvCell(null), "");
  assert.equal(csvCell(undefined), "");
});

test("quoting still applies after the prefix", () => {
  assert.equal(csvCell('=HYPERLINK("x")'), `"'=HYPERLINK(""x"")"`);
  assert.equal(csvCell("a,b"), '"a,b"');
  assert.equal(csvCell("line\nbreak"), '"line\nbreak"');
});

test("rows join into CSV text", () => {
  assert.equal(toCsv([["item", "n"], ["=x", 3]]), "item,n\n'=x,3");
});

// The same lists as the server's test (backend/tests/test_download_cells.py): one rule on both sides.
test("a Maintenance export's cells are the server's: text that's only a number stays as it is", () => {
  for (const text of ["=SUM(A1:A2)", "+2+3", "-2+3", "@SUM(1+1)", "\t=1", "-", "+", "+24 V supply"]) assert.equal(sheetCell(text), `'${text}`);
  for (const text of ["Pump A", "", " =1", "a=b", "-2.5", "+1e3", "-.5", "7", "1.", "'A' pump", "'-5"]) assert.equal(sheetCell(text), text);
  assert.equal(sheetCell(-5), "-5");
  assert.equal(sheetCell(null), "");
  assert.equal(sheetCsv([["Tag", "n"], ["-5", -5], ["=1+1 pump, big", 0]]), "Tag,n\n-5,-5\n\"'=1+1 pump, big\",0");
});

test("export numbers are rounded to 4 significant figures, like the screen", async () => {
  const { csvNumber } = await import("./csv.js");
  assert.equal(csvNumber(0.9999999999999997), 1);
  assert.equal(csvNumber(3.8812345678), 3.881);
  assert.equal(csvNumber(0.000123456), 0.0001235);
  assert.equal(csvNumber(12345.678), 12350);
  assert.equal(csvNumber(""), "");
  assert.equal(csvNumber(null), null);
  assert.equal(csvNumber("Pump 1"), "Pump 1");
});
