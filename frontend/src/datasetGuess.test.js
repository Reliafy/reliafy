// Run with: node --test src/
import { test } from "node:test";
import assert from "node:assert/strict";
import {
  columnTypeLabel, looksLikeDate, censorInverted, guessSplit, guessCompareColumns, dtypeLabel, nameSaysDistribution, parsePreview, fileStem,
  guessLifeColumns, guessStatusMeaning, guessUnit, unitAfter, firstRowIsData, withGenericHeader, splitCells, sizeLines,
} from "./datasetGuess.js";

// #434: the upload that started it had no header, so "300" and "544966.3125"
// became the column names and the first row was lost.
test("a first row of only numbers is data, not column names", () => {
  assert.equal(firstRowIsData("300,544966.3125\n410,612000.5\n"), true);
  assert.equal(firstRowIsData("﻿1.5\t2e3\n3\t4"), true); // a byte-order mark, tabs
  assert.equal(firstRowIsData("\n  12 , -4 \n1,2"), true);
  assert.equal(firstRowIsData("hours,cost\n1,2"), false);
  assert.equal(firstRowIsData("300,cost\n1,2"), false); // one name makes it a header
  assert.equal(firstRowIsData("300,,5\n1,2,3"), false); // a blank isn't a number
  assert.equal(firstRowIsData('"1","2"\n3,4'), false); // quoted: left to the server
  assert.equal(firstRowIsData(""), false);
  // The fit wizard's files are comma-separated, whatever the sniff says.
  assert.equal(firstRowIsData("1;2\n3;4", ","), false);
});

test("a header-less file gains col 1, col 2, … and keeps every row", () => {
  assert.equal(withGenericHeader("300,544966.3125\n410,612000.5\n"), "col 1,col 2\n300,544966.3125\n410,612000.5\n");
  assert.equal(withGenericHeader("﻿7\n8\n"), "col 1\n7\n8\n");
  const p = parsePreview(withGenericHeader("300,544966.3125\n410,612000.5\n"));
  assert.deepEqual(p.columns, ["col 1", "col 2"]);
  assert.equal(p.nRows, 2);
});

test("a column of decimals isn't guessed as the count", () => {
  const cols = [
    { name: "hours", dtype: "int64" },
    { name: "n", dtype: "float64", whole: false },
  ];
  assert.equal(guessLifeColumns(cols).n, "");
  assert.equal(guessLifeColumns([cols[0], { ...cols[1], whole: true }]).n, "n");
});

const PUMP = [
  { name: "unit", dtype: "str" },
  { name: "hours", dtype: "int64" },
  { name: "failed", dtype: "int64" },
  { name: "site", dtype: "str" },
];
const PUMP_DISTINCT = { unit: 10, hours: 10, failed: 2, site: 2 };

test("a 'failed'-style censor column is 1 = failed, so it is inverted", () => {
  for (const n of ["failed", "Failed", "failure", "event", "is_failed", "fail_flag", "dead"]) {
    assert.equal(censorInverted(n), true, n);
  }
  // A bare "status" doesn't say which way round: read the app's way, 0 = failed.
  for (const n of ["censored", "c", "censor", "suspended", "running", "hours", "status", ""]) {
    assert.equal(censorInverted(n), false, n);
  }
});

test("compare picks the failed column and ticks invert", () => {
  const g = guessCompareColumns(PUMP, { distinct: PUMP_DISTINCT });
  assert.equal(g.time, "hours");
  assert.equal(g.censor, "failed");
  assert.equal(g.invert, true);
  assert.equal(g.unit, "hours");
});

test("compare reads the time from a time-named column, not the first number", () => {
  const seal = [
    { name: "seal", dtype: "str" }, { name: "site", dtype: "str" }, { name: "flush_plan", dtype: "str" },
    { name: "duty_pct", dtype: "int64" }, { name: "hours", dtype: "int64" }, { name: "status", dtype: "str" },
  ];
  assert.equal(guessCompareColumns(seal, { distinct: { site: 3, flush_plan: 2 } }).time, "hours");
  // The dataset's own reading wins over any guess.
  const odd = [{ name: "duty_pct", dtype: "int64" }, { name: "run", dtype: "int64" }];
  assert.equal(guessCompareColumns(odd, { x: "run" }).time, "run");
  // No time-like name: the first numeric column, as before.
  assert.equal(guessCompareColumns(odd).time, "duty_pct");
});

test("a 'censored' column is not inverted", () => {
  const cols = [{ name: "months", dtype: "int64" }, { name: "censored", dtype: "int64" }];
  const g = guessCompareColumns(cols, { distinct: { months: 20, censored: 2 } });
  assert.equal(g.censor, "censored");
  assert.equal(g.invert, false);
});

test("split by the text column with the fewest values, not one per unit", () => {
  assert.equal(guessCompareColumns(PUMP, { distinct: PUMP_DISTINCT }).group, "site");
  const cols = [...PUMP, { name: "supplier", dtype: "str" }];
  assert.equal(guessSplit(cols, { distinct: { ...PUMP_DISTINCT, supplier: 3 }, exclude: ["hours", "failed"] }), "site");
  // More than 8 values is no grouping; fall back to the first text column.
  assert.equal(guessSplit(PUMP, { distinct: { unit: 10, site: 12 }, exclude: ["hours", "failed"] }), "unit");
});

test("an explicit split wins", () => {
  assert.equal(guessCompareColumns(PUMP, { distinct: PUMP_DISTINCT, splitBy: "unit" }).group, "unit");
  // A column that isn't there is ignored.
  assert.equal(guessSplit(PUMP, { distinct: PUMP_DISTINCT, splitBy: "nope" }), "site");
});

test("with no text column, a numeric column with a few values", () => {
  const seal = [
    { name: "hours", dtype: "int64" },
    { name: "censored", dtype: "int64" },
    { name: "temp_C", dtype: "int64" },
    { name: "load", dtype: "float64" },
  ];
  const g = guessCompareColumns(seal, { distinct: { hours: 30, censored: 2, temp_C: 3, load: 2 } });
  assert.equal(g.group, "load");
});

test("dtypes in plain words", () => {
  assert.equal(dtypeLabel("int64"), "integer");
  assert.equal(dtypeLabel("float64"), "number");
  assert.equal(dtypeLabel("object"), "text");
  assert.equal(dtypeLabel("str"), "text");
  assert.equal(dtypeLabel("bool"), "yes/no");
  assert.equal(dtypeLabel("datetime64[ns]"), "date");
});

test("a distribution chip only when the name doesn't say it", () => {
  assert.equal(nameSaysDistribution("Bearing life — Weibull", "Weibull"), true);
  assert.equal(nameSaysDistribution("Bearing life — Lognormal", "Lognormal (μ, σ)"), true);
  assert.equal(nameSaysDistribution("Pump fit", "Weibull"), false);
  assert.equal(nameSaysDistribution("Seal PH", "Weibull PH"), false);
  assert.equal(nameSaysDistribution("x", ""), false);
});

test("an uploaded file's default name drops its extension", () => {
  assert.equal(fileStem("pump_test.csv"), "pump_test");
  assert.equal(fileStem("Fleet.XLSX"), "Fleet");
  assert.equal(fileStem("notes.v2"), "notes.v2");
  assert.equal(fileStem(""), "");
});

test("the preview reads a header, or names the columns when there is none", () => {
  const p = parsePreview("hours\tfailed\n1240\t1\n980\t0\n");
  assert.deepEqual(p.columns, ["hours", "failed"]);
  assert.equal(p.nRows, 2);
  const n = parsePreview("1240,1\n980,0", { noHeader: true });
  assert.deepEqual(n.columns, ["col 1", "col 2"]);
  assert.equal(n.nRows, 2);
  assert.deepEqual(n.preview[0], ["1240", "1"]);
  assert.equal(parsePreview("hours"), null);
});

// A cell in quotes keeps its commas: the preview must show "14,010" as one
// cell in the column it belongs to, as the server reads it.
test("the preview keeps a quoted cell with its comma in one cell", () => {
  const p = parsePreview('Pump tag,Run hrs,Status,Comment\nSP-101,"14,010",Running,\nSP-102,"8,240",failed,"seal, then bearing"\n');
  assert.deepEqual(p.columns, ["Pump tag", "Run hrs", "Status", "Comment"]);
  assert.equal(p.nCols, 4);
  assert.deepEqual(p.preview[0], ["SP-101", "14,010", "Running", ""]);
  assert.deepEqual(p.preview[1], ["SP-102", "8,240", "failed", "seal, then bearing"]);
});

test("splitCells reads doubled quotes and leaves a delimiter in quotes alone", () => {
  assert.deepEqual(splitCells('a,"b ""c"", d",e'), ["a", 'b "c", d', "e"]);
  assert.deepEqual(splitCells("1\t2\t3", "\t"), ["1", "2", "3"]);
  assert.deepEqual(splitCells(",,,"), ["", "", "", ""]);
});

test("the delimiter is found outside quotes, so a quoted header can't fool it", () => {
  const p = parsePreview('"hours, run";status\n"1,240";failed\n');
  assert.deepEqual(p.columns, ["hours, run", "status"]);
  assert.deepEqual(p.preview[0], ["1,240", "failed"]);
});

test("a long size line keeps two facts first and the breakdown after", () => {
  assert.deepEqual(sizeLines("24 pumps · 13 failed"), { head: "24 pumps · 13 failed", rest: "" });
  assert.deepEqual(
    sizeLines("40 valves · 15 failed · 23 failed between inspections · 2 found failed at the first inspection"),
    { head: "40 valves · 15 failed", rest: "23 failed between inspections · 2 found failed at the first inspection" });
  assert.deepEqual(sizeLines(""), { head: "", rest: "" });
});

// ---- Life data (#291) ------------------------------------------------------

test("the time is the numeric column named like hours, never a text id", () => {
  const cols = [
    { name: "Pump ID", dtype: "str", values: null },
    { name: "Operating Hours", dtype: "int64", values: null },
    { name: "Status", dtype: "str", values: { Failed: 15, Running: 6 } },
  ];
  assert.deepEqual(guessLifeColumns(cols), { x: "Operating Hours", c: "Status", n: "", unit: "Hours" });
  // A numeric id is skipped; with no time-like name the first other number wins.
  const ids = [
    { name: "asset_no", dtype: "int64", values: null },
    { name: "reading", dtype: "float64", values: null },
  ];
  assert.equal(guessLifeColumns(ids).x, "reading");
  for (const name of ["age_days", "Cycles to failure", "km", "TTF", "OperatingHours", "time"]) {
    const g = guessLifeColumns([{ name: "x1", dtype: "float64", values: null }, { name, dtype: "int64", values: null }]);
    assert.equal(g.x, name, name);
  }
  // No numeric column: nothing guessed (the Data step asks).
  assert.equal(guessLifeColumns([{ name: "a", dtype: "str", values: null }]).x, "");
});

test("the status column is named like one and its values read as failed / running", () => {
  const base = [{ name: "hours", dtype: "int64", values: null }];
  const pick = (col) => guessLifeColumns([...base, col]).c;
  assert.equal(pick({ name: "suspended", dtype: "int64", values: { 0: 3, 1: 2 } }), "suspended");
  assert.equal(pick({ name: "Event", dtype: "int64", values: { 0: 3, 1: 2 } }), "Event");
  assert.equal(pick({ name: "Failed?", dtype: "str", values: { yes: 3, no: 2 } }), "Failed?");
  assert.equal(pick({ name: "c", dtype: "int64", values: { 0: 3, 1: 2 } }), "c");
  // A failure mode isn't a status, nor a status-named column of other numbers.
  assert.equal(pick({ name: "failure_mode", dtype: "str", values: { bearing: 3, seal: 2 } }), "");
  assert.equal(pick({ name: "status", dtype: "int64", values: { 3: 1, 7: 1 } }), "");
  assert.equal(pick({ name: "status", dtype: "str", values: null }), "");
  // A count column.
  assert.equal(guessLifeColumns([...base, { name: "Qty", dtype: "int64", values: null }]).n, "Qty");
});

test("status words: Failed / Running, F / S, yes / no by the column's name", () => {
  for (const v of ["Failed", "failure", "F", "broken", "U/S"]) assert.equal(guessStatusMeaning(v, "Status"), 0, v);
  for (const v of ["Running", "S", "suspended", "Censored", "in service", "OK"]) assert.equal(guessStatusMeaning(v, "Status"), 1, v);
  assert.equal(guessStatusMeaning("yes", "Failed"), 0);
  assert.equal(guessStatusMeaning("no", "Failed"), 1);
  assert.equal(guessStatusMeaning("Yes", "Still running"), 1);
  assert.equal(guessStatusMeaning("TRUE", "censored"), 1);
  assert.equal(guessStatusMeaning("Pending", "Status"), null);
  // 0/1 codes follow censorInverted; left / interval codes stay.
  assert.equal(guessStatusMeaning("1", "failed"), 0);
  assert.equal(guessStatusMeaning(1, "censored"), 1);
  assert.equal(guessStatusMeaning("-1", "censored"), -1);
});

test("a unit from the time column's name", () => {
  assert.equal(guessUnit("Operating Hours"), "Hours");
  assert.equal(guessUnit("hrs"), "Hours");
  assert.equal(guessUnit("fleet_fh_at_removal"), "Hours"); // flight hours
  assert.equal(guessUnit("age_days"), "Days");
  assert.equal(guessUnit("Odometer km"), "Kilometres");
  assert.equal(guessUnit("cycles"), "Cycles");
  assert.equal(guessUnit("reading"), "");
});

test("guessLifeColumns: a state at detection on a failure log is never the status column", () => {
  // One row per failure; "Operating" is the equipment's state when the failure was found.
  const cols = [
    { name: "Equipment State at Detection", dtype: "object", values: { Operating: 4 } },
    { name: "Operating Age at Failure (h)", dtype: "int64", values: null },
    { name: "Failure Classification", dtype: "object", values: { "Critical failure": 4 } },
    { name: "Event Status", dtype: "object", values: { Closed: 4 } },
  ];
  assert.deepEqual(guessLifeColumns(cols), { x: "Operating Age at Failure (h)", c: "", n: "", unit: "Hours" });
  // A plain "state" column needs values that say both failed and still running…
  const state = (values) => guessLifeColumns([{ name: "Hours", dtype: "int64", values: null },
    { name: "Equipment state", dtype: "object", values }]).c;
  assert.equal(state({ Failed: 2, Running: 1 }), "Equipment state");
  assert.equal(state({ Operating: 3 }), "");
  // A proof test's result, by its words.
  assert.equal(guessLifeColumns([{ name: "days", dtype: "int64", values: null },
    { name: "result", dtype: "object", values: { passed: 116, "found failed": 4 } }]).c, "result");
  assert.equal(guessStatusMeaning("passed"), 1);
  // …a header that plainly says status doesn't.
  assert.equal(guessLifeColumns([{ name: "Hours", dtype: "int64", values: null },
    { name: "Status", dtype: "object", values: { Running: 3 } }]).c, "Status");
});

test("Compare never guesses the status or failure-mode column as the split", () => {
  const cols = [{ name: "Hours", dtype: "int64" }, { name: "Status", dtype: "object" }, { name: "Failure mode", dtype: "object" },
    { name: "Site", dtype: "object" }];
  const distinct = { Hours: 60, Status: 2, "Failure mode": 2, Site: 4 };
  assert.equal(guessCompareColumns(cols, { distinct }).group, "Status");
  assert.equal(guessCompareColumns(cols, { distinct, exclude: ["Status", "Failure mode"] }).group, "Site");
});

// "Last checked OK" is when it was last seen working: the start of an interval, never x beside a
// time; "How many" is the count, not a covariate.
test("inspection and count headers people write are read as what they are", async () => {
  const { guessIntervalPair } = await import("./datasetGuess.js");
  const num = (name) => ({ name, dtype: "int64", values: null, whole: true });
  assert.deepEqual(guessIntervalPair([num("Last checked OK (month)"), num("Found split (month)")]),
    { xl: "Last checked OK (month)", xr: "Found split (month)" });
  assert.equal(guessLifeColumns([num("Last inspected (h)"), num("Hours run")]).x, "Hours run");
  assert.equal(guessLifeColumns([num("Inspection date (days)"), num("Days in service")]).x, "Days in service");
  assert.equal(guessLifeColumns([num("Last inspected (h)")]).x, "Last inspected (h)"); // nothing else: still offered
  for (const name of ["How many", "How many units", "Qty", "count", "n", "Number of units", "No. of pumps"]) {
    const g = guessLifeColumns([num("Months in service"), num(name)]);
    assert.equal(g.n, name, name);
    assert.equal(g.x, "Months in service", name);
  }
});

test("A trial-number column isn't guessed as x; the measure is", async () => {
  const { guessLifeColumns } = await import("./datasetGuess.js");
  const cols = [
    { name: "trial", dtype: "int64", values: null, whole: true },
    { name: "height_cm", dtype: "float64", values: null, whole: true },
    { name: "latch_released", dtype: "int64", values: { 0: 16, 1: 14 }, whole: true },
  ];
  assert.equal(guessLifeColumns(cols).x, "height_cm");
  assert.equal(guessLifeColumns([{ name: "Run no", dtype: "int64", values: null }, { name: "load_kN", dtype: "float64", values: null }]).x, "load_kN");
  // Only a counter is: a column named like a time still wins first.
  assert.equal(guessLifeColumns([{ name: "trial", dtype: "int64", values: null }, { name: "hours", dtype: "float64", values: null }]).x, "hours");
});

test("dates read as text are called dates", () => {
  for (const d of ["2024-03-14", "2024-03-14 08:00", "2024/03/14", "14/03/2024", "14/03/2024 08:00", "14.3.24", "14 Mar 2024", "14-Mar-24", "March 14, 2024"]) {
    assert.equal(looksLikeDate(d), true, d);
  }
  for (const t of ["P-102", "1200", "1,200.5", "12-34", "may fail 2024", "", null]) assert.equal(looksLikeDate(t), false, String(t));
  assert.equal(columnTypeLabel({ dtype: "str", sample: "2024-03-14" }), "date");
  assert.equal(columnTypeLabel({ dtype: "str", sample: "P-102" }), "text");
  assert.equal(columnTypeLabel({ dtype: "int64", sample: 20240314 }), "integer");
});

test("still in service, in use and returned are flags; months in service is a time", () => {
  const cols = [
    { name: "months_in_service", dtype: "float64", values: null },
    { name: "still_in_service", dtype: "int64", values: { 0: 101, 1: 699 } },
  ];
  assert.deepEqual(guessLifeColumns(cols), { x: "months_in_service", c: "still_in_service", n: "", unit: "Months" });
  assert.equal(censorInverted("still_in_service"), false);
  assert.equal(censorInverted("returned"), true);
  assert.equal(guessLifeColumns([cols[0], { name: "Returned", dtype: "int64", values: { 0: 699, 1: 101 } }]).c, "Returned");
  // Two whole values of a time aren't a flag.
  assert.equal(guessLifeColumns([{ name: "years_in_service", dtype: "int64", values: { 1: 5, 2: 9 } }]).c, "");
  assert.equal(guessLifeColumns([{ name: "In service (years)", dtype: "int64", values: { 1: 5, 2: 9 } }]).c, "");
  const g = guessCompareColumns(cols, { distinct: { months_in_service: 590, still_in_service: 2 } });
  assert.equal(g.censor, "still_in_service");
  assert.equal(g.invert, false);
});

test("success or failure trials: the trials are the clock and the failures of each block the count", () => {
  const int = (name) => ({ name, dtype: "int64", values: null, whole: true });
  assert.deepEqual(guessLifeColumns([{ name: "design", dtype: "str", values: null }, int("trials"), int("failures")]),
    { x: "trials", c: "", n: "failures", unit: "Trials" });
  assert.deepEqual(guessLifeColumns([int("failures"), int("cumulative_firings"), int("misfires")]).x, "cumulative_firings");
  // A failure count is never the time while there's another number; with hours it stays a covariate to check.
  assert.deepEqual(guessLifeColumns([int("failures"), { name: "level", dtype: "float64" }]), { x: "level", c: "", n: "", unit: "" });
  assert.deepEqual(guessLifeColumns([int("failures"), int("hours")]), { x: "hours", c: "", n: "", unit: "Hours" });
  assert.equal(guessLifeColumns([int("failures")]).x, "failures"); // the only number there is
});

test("the unit follows the time column's name, and stays where the new name says none", () => {
  assert.equal(unitAfter("Hours", "tsn_hours", "cycles_at_failure"), "Cycles");
  assert.equal(unitAfter("Hours", "tsn_hours", "at_removal"), "Hours"); // emptied before: rates read per "time unit"
  assert.equal(unitAfter("", "", "run_days"), "Days");
  assert.equal(unitAfter("", "", "at_removal"), "");
  assert.equal(unitAfter("Flight hours", "tsn_hours", "days_run"), "Flight hours"); // typed: kept
});
