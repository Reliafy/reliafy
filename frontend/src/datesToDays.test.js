import { test } from "node:test";
import assert from "node:assert/strict";
import { addDays, dateColumns, dayNumber, dayOrder, inBefore, repeatedItem } from "./datesToDays.js";

const LOG = "Item,Failure date,Work order\nK-101,2024-07-20,WO-2\nK-101,2024-02-26,WO-1\nK-101,2024-08-21,WO-3";
const rows = (out) => out.text.split("\n");

test("a cell of any date an upload takes, as a day", () => {
  const d = dayNumber("2024-02-26");
  for (const t of ["26/02/2024", "26-2-24", "26 Feb 2024", "February 26, 2024", "2024/2/26", "26.02.2024"]) assert.equal(dayNumber(t), d, t);
  assert.equal(dayNumber("02/26/2024", "mdy"), d);
  assert.equal(dayNumber("2024-02-26 18:00"), d + 0.75);
  assert.equal(dayNumber("2/26/2024 6:00 PM", "mdy"), d + 0.75);
  for (const t of ["", "n/a", "31/02/2024", "1200"]) assert.equal(dayNumber(t), null, t);
});

test("day or month first is read from the column, or asked", () => {
  assert.equal(dayOrder(["03/04/2024", "26/02/2024"]), "dmy");
  assert.equal(dayOrder(["03/04/2024", "02/26/2024"]), "mdy");
  assert.equal(dayOrder(["03/04/2024", "05/06/2024"]), null);
  assert.equal(dayOrder(["2024-02-26"]), "");
});

test("the columns of dates in a file, with their first and last day and blanks", () => {
  assert.deepEqual(dateColumns(LOG), [{ name: "Failure date", order: "", first: "2024-02-26", last: "2024-08-21", blanks: 0 }]);
  assert.deepEqual(dateColumns("Hours,Fitted\n120,2024-01-01\n340,"), [{ name: "Fitted", order: "", first: "2024-01-01", last: "2024-01-01", blanks: 1 }]);
  assert.deepEqual(dateColumns("Hours\n120\n340"), []);
  assert.deepEqual(repeatedItem(LOG, "Item"), { column: "Item", one: "K-101" });
  assert.deepEqual(repeatedItem("Pump,x\nA,1\nB,2\nA,3", "Pump"), { column: "Pump", one: null });
  assert.equal(repeatedItem("Pump,x\nA,1\nB,2", "Pump"), null);
});

test("days since one start date: one time line, in date order", () => {
  const out = addDays(LOG, { date: "Failure date", from: { kind: "start", day: "2024-01-01" } });
  assert.equal(out.column, "Days since 1 Jan 2024");
  assert.deepEqual(rows(out), ["Item,Failure date,Work order,Days since 1 Jan 2024",
    "K-101,2024-02-26,WO-1,56", "K-101,2024-07-20,WO-2,201", "K-101,2024-08-21,WO-3,233"]);
  assert.equal(out.n, 3);
  assert.equal(out.recordEnd, null);
  assert.equal(addDays(LOG, { date: "Failure date", from: { kind: "start", day: "2024-01-01" }, end: "2024-12-31" }).recordEnd, 365);
  assert.match(addDays(LOG, { date: "Failure date", from: { kind: "start", day: "2024-01-01" }, end: "2024-08-01" }).problem, /The last date, 21 Aug 2024, is after the end of the record/);
  assert.match(addDays(LOG, { date: "Failure date", from: { kind: "start", day: "2024-03-01" } }).problem, /The first date, 26 Feb 2024, is before the start date/);
  assert.match(addDays(LOG, { date: "Failure date", from: { kind: "start", day: "" } }).problem, /Give the start date/);
});

test("days since the one before, for each item: its first has nothing before it", () => {
  const two = "Pump,Failed\nA,2024-01-01\nB,2024-01-05\nA,2024-01-11\nB,2024-02-04\nA,2024-01-12";
  const out = addDays(two, { date: "Failed", from: { kind: "previous", item: "Pump" } });
  assert.deepEqual(rows(out).slice(1), ["A,2024-01-11,10", "A,2024-01-12,1", "B,2024-02-04,30"]);
  assert.equal(out.left, 2);
});

test("from another date on the row: no failure date is still running, to the day given", () => {
  const units = "Tag,Fitted,Failed\nP1,2024-01-01,2024-03-01\nP2,2024-01-01,\nP3,,2024-05-01";
  const out = addDays(units, { date: "Failed", from: { kind: "column", column: "Fitted" }, until: "2024-04-10" });
  assert.deepEqual(rows(out), ["Tag,Fitted,Failed,Days from Fitted to Failed,Status from dates",
    "P1,2024-01-01,2024-03-01,60,failed", "P2,2024-01-01,,100,running"]);
  assert.deepEqual([out.n, out.running, out.left, out.status], [2, 1, 1, "Status from dates"]);
  // Every row failed: no status column is added.
  assert.equal(addDays(units, { date: "Failed", from: { kind: "column", column: "Fitted" } }).status, null);
  // The two the wrong way round, and a day before the start, are refused by name.
  assert.match(addDays(units, { date: "Fitted", from: { kind: "column", column: "Failed" } }).problem, /“2024-01-01” is before the date it's counted from \(“2024-03-01”\)/);
  assert.match(addDays(units, { date: "Failed", from: { kind: "column", column: "Fitted" }, until: "2023-12-01" }).problem, /is before the date it's counted to \(1 Dec 2023\)/);
});

test("cells keep their commas and quotes, and a name already taken gets a number", () => {
  const t = 'Note,Failed,Days since 1 Jan 2024\n"Seal, ""outer""",2024-01-03,x\nok,2024-01-05,y';
  const out = addDays(t, { date: "Failed", from: { kind: "start", day: "2024-01-01" } });
  assert.equal(out.column, "Days since 1 Jan 2024 (2)");
  assert.equal(rows(out)[1], '"Seal, ""outer""",2024-01-03,x,2');
});

// A register of pumps by the year each went in and came out, as a utility keeps one.
const REGISTER = "position,site,install_year,replaced_year\nPS-01,North,2003,2021\nPS-01,North,2021,\nPS-02,South,1998,1998\n";

test("columns of calendar years are dates too, by their names and their values", () => {
  assert.deepEqual(dateColumns(REGISTER), [
    { name: "install_year", years: true, order: "", first: "1998", atFirst: { n: 1, of: 3 }, last: "2021", blanks: 0 },
    { name: "replaced_year", years: true, order: "", first: "1998", atFirst: { n: 1, of: 2 }, last: "2021", blanks: 1 },
  ]);
  // Hours that happen to look like years, and an age in years, are lengths of time.
  assert.deepEqual(dateColumns("hours,age_years,year_no\n1998,12,1\n2004,15,2\n"), []);
});

test("ages from calendar years: blank is still running, and in and out in one year counts half", () => {
  const out = addDays(REGISTER, { date: "replaced_year", from: { kind: "column", column: "install_year" }, until: "2026", years: true });
  assert.deepEqual([out.column, out.status, out.n, out.running, out.half, out.problem],
    ["Years from install_year to replaced_year", "Status from years", 3, 1, 1, null]);
  assert.match(out.text, /PS-01,North,2003,2021,18,failed\nPS-01,North,2021,,5,running\nPS-02,South,1998,1998,0.5,failed/);
  const surveys = "spool,survey_year,thickness_mm\nSP-01,2016,11.86\nSP-01,2020,11.14\n";
  const read = addDays(surveys, { date: "survey_year", from: { kind: "start", day: "1998" }, years: true });
  assert.deepEqual([read.column, read.n], ["Years since 1998", 2]);
  assert.match(read.text, /SP-01,2016,11.86,18\n/);
  assert.equal(addDays(surveys, { date: "survey_year", from: { kind: "start", day: "2018" }, years: true }).problem,
    "The first year, 2016, is before the start year.");
  const back = addDays(REGISTER.replace("2003,2021", "2003,2001"), { date: "replaced_year", from: { kind: "column", column: "install_year" }, until: "2026", years: true });
  assert.match(back.problem, /“2001” is before the date it's counted from \(“2003”\)\. Check those years/);
});

test("units that went in before the record starts are watched from their age that day", () => {
  const units = "Unit,Installed,Removed\nA,2025-01-01,2026-01-11\nB,2025-12-22,2026-02-01\nC,2026-01-21,2026-03-02\nD,2026-01-11,";
  assert.deepEqual(inBefore(units, { date: "Removed", column: "Installed" }), { n: 2, of: 4, first: "2026-01-11" });
  const from = { kind: "column", column: "Installed" };
  const out = addDays(units, { date: "Removed", from, until: "2026-04-01", record: "2026-01-01" });
  assert.deepEqual(rows(out), ["Unit,Installed,Removed,Days from Installed to Removed,Status from dates,Observed from (days)",
    "A,2025-01-01,2026-01-11,375,failed,365", "B,2025-12-22,2026-02-01,41,failed,10",
    "C,2026-01-21,2026-03-02,40,failed,0", "D,2026-01-11,,80,running,0"]);
  assert.deepEqual([out.observed, out.late], ["Observed from (days)", 2]);
  // Without it the file is as it was, and a record can't start once a unit has come out.
  assert.deepEqual([addDays(units, { date: "Removed", from, until: "2026-04-01" }).observed, addDays(units, { date: "Removed", from }).late], [null, 0]);
  assert.match(addDays(units, { date: "Removed", from, record: "2026-01-11" }).problem, /^The record can't start on 11 Jan 2026: “Removed” has 11 Jan 2026\./);
});
