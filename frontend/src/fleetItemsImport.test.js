import { test } from "node:test";
import assert from "node:assert/strict";
import {
  MAX_ITEMS, capBlock, targets, unitTotal,
  calendarUnit, guessAgeUnit, guessMapping, hasHeader, mergeItems, patchSelected, readBlock, readDate, readItems,
  readNumber, removeSelected, sniffDelimiter, splitRows, summary, unitFactor,
  ADD_TO_NAME, LATER_NOTE, leftOutText, mapColumn, readYear, yearsNotAges,
} from "./fleetItemsImport.js";

const TODAY = Date.UTC(2026, 10, 12); // 12 Nov 2026

test("a block from Excel is tab separated; a CSV comma or semicolon", () => {
  assert.equal(sniffDelimiter("Pump\tAge\nP1\t100"), "\t");
  assert.equal(sniffDelimiter("Pump,Age\nP1,100"), ",");
  assert.equal(sniffDelimiter("Pump;Age;Load\nP1;100;3,5"), ";");
});

test("rows keep quoted separators and drop blank lines", () => {
  assert.deepEqual(splitRows("Name,Age\r\n\"Pump, east\",100\n\n\"Say \"\"hi\"\"\",5\n"),
    [["Name", "Age"], ["Pump, east", "100"], ["Say \"hi\"", "5"]]);
});

test("numbers with thousands, decimal commas and units", () => {
  assert.deepEqual(readNumber("1,200"), { value: 1200, unit: "" });
  assert.deepEqual(readNumber("3,5"), { value: 3.5, unit: "" });
  assert.deepEqual(readNumber("1200 h"), { value: 1200, unit: "Hours" });
  assert.deepEqual(readNumber("2.5 years"), { value: 2.5, unit: "Years" });
  assert.equal(readNumber("PU-01"), null);
  assert.equal(readNumber(""), null);
});

test("dates: ISO, day first, and month names", () => {
  assert.equal(readDate("2026-01-12"), Date.UTC(2026, 0, 12));
  assert.equal(readDate("12/01/2026"), Date.UTC(2026, 0, 12));
  assert.equal(readDate("12-Jan-2026"), Date.UTC(2026, 0, 12));
  assert.equal(readDate("Jan 12, 2026"), Date.UTC(2026, 0, 12));
  assert.equal(readDate("31/02/2026"), null);
  assert.equal(readDate("1200"), null);
});

test("a header row is told from data", () => {
  assert.equal(hasHeader([["Pump", "Hours"], ["P1", "100"]]), true);
  assert.equal(hasHeader([["P1", "100"], ["P2", "200"]]), false);
});

test("columns are guessed by header, covariates by their own name", () => {
  const fields = [{ name: "load", label: "Load", type: "number" }];
  const headers = ["Pump ID", "Load", "Run hours", "Hours per month"];
  const rows = [["PU-1", "3", "1200", "500"], ["PU-2", "4", "800", "450"]];
  assert.deepEqual(guessMapping(headers, rows, { fields }), ["name", "cov:load", "current_use", "rate"]);
  // A date column is the last replacement; with no header the first text column is the name.
  assert.deepEqual(guessMapping(["Seal", "Fitted"], [["S1", "2025-01-03"]]), ["name", "last_replaced"]);
  assert.deepEqual(guessMapping(["", ""], [["S1", "40"], ["S2", "50"]]), ["name", "current_use"]);
});

test("the age column's unit from its header or its cells", () => {
  assert.equal(guessAgeUnit("Age (days)"), "Days");
  assert.equal(guessAgeUnit("Age", ["1200 h"]), "Hours");
  assert.equal(guessAgeUnit("Age", ["1200"]), "");
  assert.equal(calendarUnit("hours"), "Hours");
  assert.equal(calendarUnit("Cycles"), "");
  assert.equal(unitFactor("Days", "Hours"), 24);
  assert.equal(unitFactor("Hours", "Cycles"), null);
});

test("20 pumps pasted from Excel: every row read, ages converted to the model's unit", () => {
  const lines = ["Pump\tAge (days)", ...Array.from({ length: 20 }, (_, k) => `PU-${k + 1}\t${10 * (k + 1)}`)];
  const block = readBlock(lines.join("\n"));
  assert.equal(block.header, true);
  assert.deepEqual(block.mapping, ["name", "current_use"]);
  const out = readItems(block.rows, block.mapping, { modelUnit: "Hours", ageUnit: "Days", firstRow: block.firstRow });
  assert.equal(out.items.length, 20);
  assert.deepEqual(out.items[0], { name: "PU-1", current_use: 240, rate: null });
  assert.deepEqual(out.notes, ["Ages in days converted to hours."]);
  assert.equal(summary(out), "20 items read");
});

test("rows that can't be read are skipped, each with its reason and spreadsheet row", () => {
  const block = readBlock("Pump,Hours\nP1,100\n,200\nP3,lots\nP4,-5\nP5,300");
  const out = readItems(block.rows, block.mapping, { firstRow: block.firstRow });
  assert.deepEqual(out.items.map((i) => i.name), ["P1", "P5"]);
  assert.deepEqual(out.skipped, [
    { row: 3, why: "no name" },
    { row: 4, why: "the current use “lots” isn't a number of at least 0" },
    { row: 5, why: "the current use “-5” isn't a number of at least 0" },
  ]);
  assert.equal(summary(out), "2 items read; 3 rows skipped");
});

test("a replacement date gives the age at the item's usage rate, and its time in service", () => {
  const rows = [["S1", "2026-05-12", ""], ["S2", "2026-05-12", "100"]];
  const out = readItems(rows, ["name", "last_replaced", "rate"],
                        { modelUnit: "Hours", defaultRate: 500, periodLabel: "months", today: TODAY });
  const months = 184 / 30.4375;
  assert.ok(Math.abs(out.items[0].current_use - 500 * months) < 1e-8);
  assert.ok(Math.abs(out.items[1].current_use - 100 * months) < 1e-8);
  assert.ok(Math.abs(out.items[0].service_periods - months) < 1e-9);
  // No usage rate: the calendar time since, in the model's unit.
  const days = readItems([["S1", "2026-11-02"]], ["name", "last_replaced"], { modelUnit: "Days", today: TODAY });
  assert.equal(days.items[0].current_use, 10);
  const none = readItems([["S1", "2026-11-02"]], ["name", "last_replaced"], { modelUnit: "Cycles", today: TODAY });
  assert.equal(none.skipped[0].why, "an age from a date needs the usage per period set first");
});

test("units that enter service later are left out, and why is said", () => {
  const block = readBlock("Batch\tUnits\tIn service from\nDelivery 1\t8\t2026-10-01\nDelivery 2\t8\t2027-01-01\nDelivery 3\t8\t1 Apr 2027");
  assert.deepEqual(block.mapping, ["name", "count", "last_replaced"]);
  assert.match(targets().find((t) => t.key === "last_replaced").label, /^In service since/);
  const out = readItems(block.rows, block.mapping, { modelUnit: "Hours", defaultRate: 125, periodLabel: "months", today: TODAY });
  assert.equal(out.items.length, 1);
  assert.deepEqual(out.skipped, [{ row: 3, why: "its date, 1 Jan 2027, is after today" }, { row: 4, why: "its date, 1 Apr 2027, is after today" }]);
  assert.ok(out.notes.includes(LATER_NOTE));
  assert.match(LATER_NOTE, /every item from its first day/);
});

test("a year on its own is when an item went in, not its age", () => {
  const rows = [["PS-01", "North", "2021"], ["PS-02", "South", "1998"], ["PS-03", "North", ""]];
  assert.deepEqual(guessMapping(["pump", "site", "install_year"], rows), ["name", "", "last_replaced"]);
  assert.deepEqual(guessMapping(["pump", "years in service"], [["PS-01", "2021"]]), ["name", "current_use"]);
  const out = readItems(rows, ["name", "", "last_replaced"], { modelUnit: "Years", periodLabel: "months", today: TODAY });
  // From 1 July 2021 to today: read with the same 365.25-day year as a date.
  assert.equal(out.items[0].current_use, readItems([["A", "2021-07-01"]], ["name", "last_replaced"], { modelUnit: "Years", today: TODAY }).items[0].current_use);
  assert.ok(out.items[1].current_use > 28 && out.items[1].current_use < 28.5);
  assert.ok(out.notes.includes("A year on its own is read as the middle of it, 1 July."));
  assert.equal(out.skipped[0].why, "no current use or date");
  // This year: midway from 1 January to today; a later one can't be.
  const now = new Date(TODAY).getUTCFullYear();
  const half = (TODAY - Date.UTC(now, 0, 1)) / 86400000 / 2;
  assert.ok(Math.abs((TODAY - readYear(String(now), TODAY)) / 86400000 - half) <= 1);
  assert.equal(readItems([["A", String(now + 1)]], ["name", "last_replaced"], { modelUnit: "Years", today: TODAY }).skipped[0].why,
    `its year, ${now + 1}, is after today`);
  assert.equal(readYear("1200"), null);
  // Set as ages by hand: every one a calendar year, in years or months.
  assert.equal(yearsNotAges(["2021", "1998", ""], "years"), true);
  assert.equal(yearsNotAges(["2021", "1998"], "Hours"), false);
  assert.equal(yearsNotAges(["2021", "12"], "years"), false);
});

test("covariate levels are matched to the model's, numbers read as numbers", () => {
  const fields = [{ name: "site", label: "Site", type: "category", options: ["North", "South"] },
                  { name: "load", type: "number" }];
  const out = readItems([["P1", "10", "north", "2.5"], ["P2", "10", "West", "1"]],
                        ["name", "current_use", "cov:site", "cov:load"], { fields });
  assert.deepEqual(out.items[0].covariates, { site: "North", load: 2.5 });
  assert.equal(out.skipped[0].why, "Site “West” isn't one of North, South");
});

test("many items at once: add, replace, set for the selected, remove", () => {
  const items = [{ name: "a", current_use: 1 }, { name: "b", current_use: 2 }, { name: "c", current_use: 3 }];
  assert.equal(mergeItems(items, [{ name: "d" }]).length, 4);
  assert.deepEqual(mergeItems(items, [{ name: "d" }], true), [{ name: "d" }]);
  assert.equal(mergeItems([], Array.from({ length: 600 }, () => ({}))).length, 500);
  assert.match(summary({ items: Array.from({ length: 30 }, () => ({})) }, 490), /only the first 10 fit/);
  const sel = new Set([0, 2]);
  assert.deepEqual(patchSelected(items, sel, { current_use: 9 }).map((i) => i.current_use), [9, 2, 9]);
  assert.deepEqual(removeSelected(items, sel).map((i) => i.name), ["b"]);
});

test("converted ages carry no floating-point noise", () => {
  const out = readItems([["P", "2.24"]], ["name", "current_use"], { modelUnit: "Months", ageUnit: "Years" });
  assert.equal(out.items[0].current_use, 26.88);
});

// A warranty table's rows each stand for many units still in the field: the
// preview counts every unit, not just the rows.
test("items with a count: the summary counts their units", () => {
  const items = [{ name: "Shipped Jan", current_use: 6, count: 450 }, { name: "Shipped Jun", current_use: 1, count: 2422 }];
  assert.equal(unitTotal(items), 2872);
  assert.equal(summary({ items }), "2 items read (2,872 units)");
  assert.equal(summary({ items: [{ name: "A", current_use: 1 }] }), "1 item read");
});

test("a Units column makes each row a batch of identical units", () => {
  const block = readBlock("Batch\tAge\tUnits\nJan\t12\t830\nFeb\t11\t1\nMar\t10\t760");
  assert.deepEqual(block.mapping, ["name", "current_use", "count"]);
  const { items, skipped } = readItems(block.rows, block.mapping, { modelUnit: "months" });
  assert.equal(skipped.length, 0);
  assert.deepEqual(items.map((it) => it.count), [830, undefined, 760]);
  assert.equal(unitTotal(items), 1591);
  assert.match(summary({ items, skipped }), /3 items read \(1,591 units\)/);
  // A count that isn't a whole number of at least 1 is skipped with the reason.
  const bad = readItems([["Apr", "9", "2.5"], ["May", "8", "0"]], ["name", "current_use", "count"], { modelUnit: "months" });
  assert.equal(bad.items.length, 0);
  assert.match(bad.skipped[0].why, /whole number of at least 1/);
  assert.ok(targets().some((t) => t.key === "count"));
});

test("a paste longer than the forecast holds is cut before it is read", () => {
  const lines = ["Name\tAge", ...Array.from({ length: 8000 }, (_, k) => `D-${k}\t${k % 24}`)];
  const t0 = Date.now();
  const capped = capBlock(lines.join("\n"));
  assert.ok(Date.now() - t0 < 500);
  assert.equal(capped.cut, true);
  assert.equal(capped.rows, 8001);
  const block = readBlock(capped.text);
  assert.equal(block.rows.length, MAX_ITEMS);
  // Within the limit (header plus 500 rows): untouched.
  const fits = capBlock(lines.slice(0, 501).join("\n"));
  assert.equal(fits.cut, false);
  assert.equal(readBlock(fits.text).rows.length, 500);
});

test("a site column is said to be left out, and can go on the name", () => {
  const block = readBlock("Pump,Site,Zone,Age\nPS-09,South,A,42\nPS-28,,B,41");
  const options = targets();
  assert.deepEqual(block.mapping, ["name", "", "", "current_use"]);
  assert.equal(leftOutText(block.headers, block.mapping, options),
    "Not kept: Site, Zone. Choose Add to the name to see it on each item and in the CSV.");
  const one = mapColumn(block.mapping, 1, ADD_TO_NAME, options);
  const both = mapColumn(one, 2, ADD_TO_NAME, options);
  assert.deepEqual(both, ["name", ADD_TO_NAME, ADD_TO_NAME, "current_use"]);
  assert.equal(leftOutText(block.headers, both, options), null);
  // A column with no site on a row adds nothing to its name.
  assert.deepEqual(readItems(block.rows, both, {}).items.map((it) => it.name), ["PS-09 · South · A", "PS-28 · B"]);
  // Every other target is still one column's: the age moved to Zone leaves Age.
  assert.deepEqual(mapColumn(one, 2, "current_use", options), ["name", ADD_TO_NAME, "current_use", ""]);
});

test("a repairable item's name is kept as it is: it can be one of the model's systems", () => {
  const options = targets({ repairable: true });
  assert.ok(!options.some((t) => t.key === ADD_TO_NAME));
  assert.equal(leftOutText(["Pump", "Site"], ["name", ""], options), "Not kept: Site.");
});
