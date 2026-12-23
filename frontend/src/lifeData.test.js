// Run with: node --test src/
import { test } from "node:test";
import assert from "node:assert/strict";
import {
  EMPTY_MAPPING, columnFacts, guessMapping, statusMeaning, setStatusMeaning, encodeStatus,
  statusSummary, summaryParts, dataStepProblems, isSimplePaste, dataSplit,
  countProblem, setMappingField, flagsLookSwapped, flagNameContradicts,
  onePeriodWords, rowsTotal, noTimeIssue, unitIssue, unitSettled, UNITLESS, UNIT_MISSING, codeReading, dataStepIssues, readCounts, parsePastedValues,
} from "./lifeData.js";

// A CMMS export: id, hours, a text status, a site.
const PUMPS = {
  columns: ["Pump ID", "Operating Hours", "Status", "Site"],
  preview: [["P-100", 4667, "Failed", "South"]],
  n_rows: 21,
  n_unique: [21, 21, 2, 2],
  dtypes: ["str", "int64", "str", "str"],
  blanks: [0, 0, 0, 0],
  values: [null, null, { Failed: 15, Running: 6 }, { North: 10, South: 11 }],
};
const facts = columnFacts(PUMPS);

test("an upload with a text status: hours as the time, Status mapped Failed / Running", () => {
  const { mapping, unit } = guessMapping(PUMPS.columns, facts);
  assert.equal(mapping.x, "Operating Hours");
  assert.equal(mapping.c, "Status");
  assert.deepEqual(mapping.c_map, { Failed: 0, Running: 1 });
  assert.equal(mapping.c_invert, false);
  assert.equal(unit, "Hours");
  assert.deepEqual(dataStepProblems(mapping, facts, 21), []);
  assert.deepEqual(summaryParts(statusSummary(mapping, facts, 21)), ["15 failures", "6 still running"]);
});

test("a user's change to one value's meaning is kept with the others", () => {
  const { mapping } = guessMapping(PUMPS.columns, facts);
  const swapped = setStatusMeaning(mapping, facts.Status.values, "Running", 0);
  assert.deepEqual(swapped.c_map, { Failed: 0, Running: 0 });
  assert.deepEqual(statusSummary(swapped, facts, 21), { failed: 21, running: 0, left: 0, interval: 0 });
});

test("an unknown word is asked about in plain words, and blocks the fit", () => {
  const f = columnFacts({ ...PUMPS, values: [null, null, { Failed: 15, Running: 5, Pending: 1 }, null] });
  const { mapping } = guessMapping(PUMPS.columns, f);
  assert.equal(statusMeaning("Pending", mapping), null);
  const problems = dataStepProblems(mapping, f, 21);
  assert.deepEqual(problems, ["Say whether “Pending” means failed or still running."]);
  assert.equal(statusSummary(mapping, f, 21), null);
});

test("a text time column is refused before the fit, not with 'cannot contain NaN'", () => {
  const m = { ...EMPTY_MAPPING, x: "Pump ID" };
  const [p] = dataStepProblems(m, facts, 21);
  assert.match(p, /“Pump ID” holds text \(e\.g\. “P-100”\), not numbers/);
  const blank = columnFacts({ ...PUMPS, blanks: [0, 2, 1, 0] });
  const { mapping } = guessMapping(PUMPS.columns, blank);
  assert.deepEqual(dataStepProblems(mapping, blank, 21), [
    "2 rows have no value in “Operating Hours”. Fill them in, give those rows a range (Last seen working (xl) and Found failed (xr)), or delete them.",
    "1 row has no value in “Status”. Say what a blank means (failed or still running) beside the column, or fill them in.",
  ]);
});

test("a blank x is marked so the new-dataset dialog can offer to leave those rows out", () => {
  const blank = columnFacts({ ...PUMPS, blanks: [0, 2, 1, 0] });
  const { mapping } = guessMapping(PUMPS.columns, blank);
  const issue = dataStepIssues(mapping, blank, 21).find((i) => i.kind === "blank-x");
  assert.equal(issue.col, "Operating Hours");
  assert.equal(issue.n, 2);
  // A range (xl to xr) reads those rows: nothing to leave out.
  assert.equal(dataStepIssues({ ...mapping, xl: "Operating Hours", xr: "Pump ID" }, blank, 21).some((i) => i.kind === "blank-x"), false);
});

test("a status column with many values can't be a status", () => {
  const m = { ...EMPTY_MAPPING, x: "Operating Hours", c: "Pump ID" };
  assert.match(dataStepProblems(m, facts, 21)[0], /“Pump ID” has 21 different values/);
});

test("0/1 codes are sent as c_invert, as before; words as c_map", () => {
  assert.deepEqual(encodeStatus([["0", 0], ["1", 1]]), { c_invert: false, c_map: null });
  assert.deepEqual(encodeStatus([["0", 1], ["1", 0]]), { c_invert: true, c_map: null });
  assert.deepEqual(encodeStatus([["1", 0], ["0", 1], ["-1", -1]]), { c_invert: true, c_map: null });
  assert.deepEqual(encodeStatus([["F", 0], ["S", 1]]), { c_invert: false, c_map: { F: 0, S: 1 } });
  assert.deepEqual(encodeStatus([["0", 0], ["1", 0]]), { c_invert: false, c_map: { 0: 0, 1: 0 } });
});

test("a 'failed' 0/1 column is inverted, and the summary follows", () => {
  const cols = {
    columns: ["unit", "hours", "failed"], preview: [], n_rows: 10,
    dtypes: ["str", "int64", "int64"], blanks: [0, 0, 0], values: [null, null, { 1: 7, 0: 3 }],
  };
  const f = columnFacts(cols);
  const { mapping } = guessMapping(cols.columns, f);
  assert.equal(mapping.c, "failed");
  assert.equal(mapping.c_invert, true);
  assert.deepEqual(summaryParts(statusSummary(mapping, f, 10)), ["7 failures", "3 still running"]);
});

test("everything still running is caught before the fit", () => {
  const m = { ...EMPTY_MAPPING, x: "Operating Hours", c: "Status", c_map: { Failed: 1, Running: 1 } };
  assert.deepEqual(dataStepProblems(m, facts, 21), [
    "No row is marked failed, so there is nothing to fit. Check what each status means.",
  ]);
});

test("no status column: every row is a failure; a count column defers to the file", () => {
  const m = { ...EMPTY_MAPPING, x: "Operating Hours" };
  assert.deepEqual(statusSummary(m, facts, 21), { failed: 21, running: 0, left: 0, interval: 0 });
  assert.equal(statusSummary({ ...m, n: "Site" }, facts, 21), null);
  assert.equal(statusSummary({ ...EMPTY_MAPPING, xl: "a", xr: "b" }, facts, 21), null);
});

test("the range must come as a pair; x alone, the range alone or both are fine", () => {
  const m = { ...EMPTY_MAPPING, xl: "Operating Hours" };
  assert.equal(dataStepProblems(m, facts, 21)[0], "Pick both Last seen working (xl) and Found failed (xr) for the range, or neither.");
  assert.equal(dataStepProblems({ ...m, x: "Operating Hours" }, facts, 21)[0], "Pick both Last seen working (xl) and Found failed (xr) for the range, or neither.");
  assert.equal(dataStepProblems(EMPTY_MAPPING, facts, 21)[0],
    "Pick a column for Time to failure (x): the hours, cycles or km each unit had run when it failed, or has run so far. If you only know it was found failed at an inspection, give a range instead.");
  // Blanks in x are the rows read from the range: no problem when there is one.
  const blank = columnFacts({ ...PUMPS, blanks: [0, 2, 0, 0] });
  const both = { ...EMPTY_MAPPING, x: "Operating Hours", xl: "Operating Hours", xr: "Operating Hours" };
  assert.deepEqual(dataStepProblems(both, blank, 21), []);
});

test("simple pastes are recognised by their columns", () => {
  assert.equal(isSimplePaste(["time"]), true);
  assert.equal(isSimplePaste(["time", "censored"]), true);
  assert.equal(isSimplePaste(["hours", "censored"]), false);
});

test("columnFacts reads a dtype from the preview when the server sends none", () => {
  const f = columnFacts({ columns: ["a", "b"], preview: [[1, "x"], [2, "y"]] });
  assert.equal(f.a.dtype, "float64");
  assert.equal(f.b.dtype, "object");
  assert.equal(f.a.values, null);
});

test("the file split reads words through the map, weighted by a count", async () => {
  const file = { text: async () => "t,Status,n\n100,Failed,2\n200,running,3\n,Failed,9\n" };
  const m = { ...EMPTY_MAPPING, x: "t", c: "Status", n: "n", c_map: { Failed: 0, Running: 1 } };
  assert.deepEqual(await dataSplit(file, m), { failed: 2, running: 3, other: 0 });
  const codes = { text: async () => "t,c\n1,1\n2,0\n3,-1\n" };
  assert.deepEqual(await dataSplit(codes, { ...EMPTY_MAPPING, x: "t", c: "c", c_invert: true }), { failed: 1, running: 1, other: 1 });
  assert.equal(await dataSplit(file, { ...m, c_map: { Failed: 0 } }), null);
});

test("a failure-mode column without a status one: a blank mode is still running (#177)", () => {
  const f = columnFacts({ ...PUMPS, columns: [...PUMPS.columns, "Mode"], blanks: [0, 0, 0, 0, 6],
                          dtypes: [...PUMPS.dtypes, "str"], n_unique: [...PUMPS.n_unique, 3],
                          values: [...PUMPS.values, { seal: 9, bearing: 6 }] });
  const m = { ...EMPTY_MAPPING, x: "Operating Hours", e: "Mode" };
  assert.deepEqual(statusSummary(m, f, 21), { failed: 15, running: 6, left: 0, interval: 0 });
  assert.deepEqual(dataStepProblems(m, f, 21), []);
  assert.match(dataStepProblems({ ...m, tl: "Operating Hours" }, f, 21)[0], /one exact value per unit/);
});

// ---- #434: a home for every column, and no decimals as counts ------------------

// The first-run upload: a time, a usage figure with decimals, a cost, an id.
const RAW = {
  columns: ["col 1", "col 2", "cost", "serial"],
  preview: [[300, 544966.3125, 12.5, "A-1"], [410, 612000.5, 9, "A-2"]],
  n_rows: 4,
  n_unique: [4, 4, 4, 4],
  dtypes: ["int64", "float64", "float64", "str"],
  blanks: [0, 0, 0, 0],
  values: [null, null, null, null],
  whole: [true, false, false, null],
};
const rawFacts = columnFacts(RAW);

test("a column of decimals can't be a count, and the reason shows before the fit", () => {
  assert.equal(countProblem(rawFacts["col 1"]), null);
  assert.equal(countProblem(rawFacts["col 2"]), "decimals");
  assert.equal(countProblem(rawFacts.serial), "text");
  assert.equal(rawFacts["col 2"].decimal, 544966.3125);
  const problems = dataStepProblems({ ...EMPTY_MAPPING, x: "col 1", n: "col 2" }, rawFacts, 4);
  assert.equal(problems.length, 1);
  assert.match(problems[0], /“col 2” holds decimals \(e\.g\. “544966\.3125”\), so it can't be a count/);
  // A whole-number count is fine; without the server's word, a decimal in the preview tells.
  assert.deepEqual(dataStepProblems({ ...EMPTY_MAPPING, x: "col 2", n: "col 1" }, rawFacts, 4), []);
  const older = columnFacts({ ...RAW, whole: undefined });
  assert.equal(countProblem(older["col 2"]), "decimals");
  assert.equal(countProblem(older["col 1"]), null);
});

test("the guess never maps a decimal column as the count", () => {
  const f = columnFacts({ ...RAW, columns: ["hours", "count"], preview: [[1, 1.5]], dtypes: ["int64", "float64"],
                          whole: [true, false], blanks: [0, 0], values: [null, null], n_unique: [4, 4] });
  assert.equal(guessMapping(["hours", "count"], f).mapping.n, "");
});

test("x and a range go together: picking one never clears the other", () => {
  let m = setMappingField({ ...EMPTY_MAPPING, x: "col 1" }, "xl", "col 2", rawFacts);
  assert.equal(m.x, "col 1");
  assert.equal(m.xl, "col 2");
  m = setMappingField(m, "x", "cost", rawFacts);
  assert.equal(m.xl, "col 2");
});

test("a status column picked gets its guessed meanings", () => {
  const next = setMappingField({ ...EMPTY_MAPPING, x: "Operating Hours" }, "c", "Status", facts);
  assert.deepEqual(next.c_map, { Failed: 0, Running: 1 });
  const cleared = setMappingField(next, "c", "", facts);
  assert.equal(cleared.c, "");
  assert.equal(cleared.c_map, null);
});

test("flagsLookSwapped: most units still running from a 0/1 column says which code to question", () => {
  const m = { ...EMPTY_MAPPING, x: "time", c: "censored" };
  assert.deepEqual(flagsLookSwapped(m, { failed: 6, running: 14, left: 0, interval: 0 }), { code: "1" });
  assert.deepEqual(flagsLookSwapped({ ...m, c_invert: true }, { failed: 6, running: 14, left: 0, interval: 0 }), { code: "0" });
  // Half or fewer running, no status column, a word map or other codes: nothing to say.
  assert.equal(flagsLookSwapped(m, { failed: 10, running: 10, left: 0, interval: 0 }), null);
  assert.equal(flagsLookSwapped(m, { failed: 14, running: 6, left: 0, interval: 0 }), null);
  assert.equal(flagsLookSwapped({ ...m, c: "" }, { failed: 6, running: 14, left: 0, interval: 0 }), null);
  assert.equal(flagsLookSwapped({ ...m, c_map: { Running: 1 } }, { failed: 6, running: 14, left: 0, interval: 0 }), null);
  assert.equal(flagsLookSwapped(m, { failed: 6, running: 14, left: 2, interval: 0 }), null);
  assert.equal(flagsLookSwapped(m, null), null);
});

test("a mapping reads back in words: time with its unit, each flag's meaning", async () => {
  const { mappingWords } = await import("./lifeData.js");
  const facts = { censored: { values: { 0: 18, 1: 7 } } };
  assert.deepEqual(mappingWords({ ...EMPTY_MAPPING, x: "months", c: "censored" }, facts, "month"), [
    { label: "Time", value: "“months” (month)" },
    { label: "Status", value: "“censored”: 0 = failed, 1 = still running" },
  ]);
  // A flipped column (1 = failed in the sheet) says so.
  const flipped = mappingWords({ ...EMPTY_MAPPING, x: "t", c: "censored", c_invert: true }, facts, "");
  assert.equal(flipped[0].value, "“t” (no unit yet)");
  assert.equal(flipped[1].value, "“censored”: 0 = still running, 1 = failed");
  // No status column, interval times, a count and truncation.
  assert.deepEqual(mappingWords({ ...EMPTY_MAPPING, xl: "lo", xr: "hi", n: "n", tl: "from" }, {}, "hour"), [
    { label: "Time", value: "between “lo” and “hi” (hour)" },
    { label: "Status", value: "none: every row is a failure" },
    { label: "Count", value: "“n”" },
    { label: "Observed from", value: "“from”" },
  ]);
});

test("a life chart's axis says Time only for a time unit", async () => {
  const { valueAxisTitle } = await import("./lifeData.js");
  assert.equal(valueAxisTitle("Hours"), "Time (Hours)");
  assert.equal(valueAxisTitle("Operating hours"), "Time (Operating hours)");
  assert.equal(valueAxisTitle("hrs"), "Time (hrs)");
  assert.equal(valueAxisTitle("kV"), "kV");
  assert.equal(valueAxisTitle("Cycles"), "Cycles");
  assert.equal(valueAxisTitle(""), "Time");
  assert.equal(valueAxisTitle("units"), "Time");
});

test("flagNameContradicts: a column named failed, all 0, read as 0 = failed is said, with the flip", () => {
  const facts = { hours: { values: null, blanks: 0 }, failed: { values: { 0: 900 }, blanks: 0 } };
  const m = { ...EMPTY_MAPPING, x: "hours", c: "failed" };
  const w = flagNameContradicts(m, facts, 900);
  assert.equal(w.invert, true);
  assert.deepEqual(w.now, { failed: 900, running: 0, left: 0, interval: 0 });
  assert.deepEqual(w.flipped, { failed: 0, running: 900, left: 0, interval: 0 });
  assert.match(w.text, /“failed” sounds like 1 means failed/);
  assert.match(w.text, /900 failures/);
  assert.equal(w.action, "Read it as 1 = failed");
  // Once flipped, the name and the reading agree: nothing to say.
  assert.equal(flagNameContradicts({ ...m, c_invert: true }, facts, 900), null);
  // A name that says 1 = still running, read as 1 = failed.
  const cens = { ...m, c: "censored", c_invert: true };
  assert.equal(flagNameContradicts(cens, { ...facts, censored: { values: { 0: 3, 1: 5 } } }, 8).invert, false);
  // A bare "status" doesn't say which way round (flagQuestion asks), nor do words.
  assert.equal(flagNameContradicts({ ...m, c: "status" }, { ...facts, status: { values: { 0: 3, 1: 5 } } }, 8), null);
  assert.equal(flagNameContradicts(m, { ...facts, failed: { values: { Yes: 3, No: 5 } } }, 8), null);
  assert.equal(flagNameContradicts({ ...m, c: "" }, facts, 900), null);
});

test("a fit's unit is one required choice: a unit, or no unit ticked; blank is neither", () => {
  for (const u of ["", "  ", null, undefined]) {
    assert.equal(unitSettled(u), false);
    assert.deepEqual(unitIssue(u), { col: null, row: "x", text: UNIT_MISSING });
  }
  for (const u of ["Hours", "days", UNITLESS, "no unit"]) {
    assert.equal(unitSettled(u), true);
    assert.equal(unitIssue(u), null);
  }
  assert.equal(UNIT_MISSING, "Say the unit of the times, or tick no unit.");
});

test("a unit guessed from the column's name settles the unit, so nothing more is asked", () => {
  const { unit } = guessMapping(PUMPS.columns, facts);
  assert.equal(unit, "Hours");
  assert.equal(unitIssue(unit), null);
  const inService = { ...PUMPS, columns: ["Pump ID", "Hours in service", "Status", "Site"] };
  const g = guessMapping(inService.columns, columnFacts(inService));
  assert.equal(g.mapping.x, "Hours in service");
  assert.equal(unitIssue(g.unit), null);
});

test("a 0/1 status column says how it is read, with each code's rows", () => {
  const values = { 0: 28, 1: 12 };
  assert.equal(codeReading(values, false), "0 = failed (28 rows) · 1 = still running (12 rows)");
  // Flipped ("my column uses 1 = failed"): the counts move with it.
  assert.equal(codeReading(values, true), "1 = failed (12 rows) · 0 = still running (28 rows)");
  assert.equal(codeReading({ 0: 1 }, false), "0 = failed (1 row) · 1 = still running (0 rows)");
  assert.equal(codeReading(null, false), null);
});

test("a fit by failure mode with a range says what to do, for this fit", () => {
  const facts = { t: { dtype: "float64" }, lo: { dtype: "float64" }, hi: { dtype: "float64" }, m: { dtype: "object" } };
  const issues = dataStepIssues({ ...EMPTY_MAPPING, x: "t", xl: "lo", xr: "hi", e: "m" }, facts, 10);
  const mode = issues.find((i) => i.kind === "mode-exact");
  assert.equal(mode.col, "m");
  assert.match(mode.text, /also has Last seen working \(xl\) and Found failed \(xr\)\./);
  assert.match(mode.text, /set the failure mode to none for this fit/);
});

test("readCounts: a word-coded status column counted as it is read", () => {
  const rows = [{ label: "F", rows: 30 }, { label: "S", rows: 12 }, { label: "R", rows: 6 }, { label: "X", rows: 2 }];
  const mapping = { c_map: { F: 0, S: 1, R: 1 } };
  assert.equal(readCounts(rows, mapping), "Read as 30 failed · 18 still running · 2 not yet read");
  assert.equal(readCounts([], mapping), null);
});

test("a number column held back by one bad cell names that cell, not a good one", () => {
  // "l0,740" (a letter l) in Run hrs: the message quotes it with its row, never "e.g. “14,010”".
  const f = columnFacts({
    columns: ["Pump tag", "Run hrs", "Status"],
    preview: [["SP-101", "14,010", "Running"]],
    n_rows: 3,
    dtypes: ["str", "str", "str"],
    blanks: [0, 0, 0],
    values: [null, null, { Failed: 2, Running: 1 }],
    bad_numbers: { "Run hrs": { n: 1, cells: [{ row: 3, value: "l0,740" }], values: ["l0,740"] } },
  });
  const issues = dataStepIssues({ ...EMPTY_MAPPING, x: "Run hrs", c: "Status", c_map: { Failed: 0, Running: 1 } }, f, 3);
  assert.equal(issues.length, 1);
  assert.equal(issues[0].kind, "bad-number");
  assert.deepEqual(issues[0].values, ["l0,740"]);
  assert.equal(issues[0].text, "One cell in “Run hrs” isn't a number: row 3 “l0,740”. Correct it in the file, or leave that row out.");
  assert.doesNotMatch(issues[0].text, /14,010|holds text/);
  // Several: each named, up to the server's list, then how many more.
  const many = columnFacts({
    columns: ["Hours"], preview: [[1]], n_rows: 40, dtypes: ["str"], blanks: [0], values: [null],
    bad_numbers: { Hours: { n: 4, cells: [{ row: 2, value: "n/a" }, { row: 9, value: "?" }], values: ["n/a", "?"] } },
  });
  const [m] = dataStepIssues({ ...EMPTY_MAPPING, x: "Hours" }, many, 40);
  assert.equal(m.text, "4 cells in “Hours” aren't numbers: row 2 “n/a”, row 9 “?” and 2 more. Correct them in the file, or leave those rows out.");
});

test("With a count column and ranges, the status is counted in units and a bare \"status\" isn't flipped", async () => {
  const { guessStatus, codeReading, flagQuestion } = await import("./lifeData.js");
  // The returns file: 21 rows of returns (status 0, 329 units) and 6 rows still running (status 1, 5,621 units).
  const csv = {
    columns: ["age_from", "age_to", "status", "count"], n_rows: 27,
    dtypes: ["int64", "int64", "int64", "int64"], blanks: [0, 0, 0, 0],
    values: [null, null, { 0: 21, 1: 6 }, null], whole: [true, true, true, true],
    value_totals: [null, null, { count: { 0: 329, 1: 5621 } }, null],
  };
  const facts = columnFacts(csv);
  // Read the app's way: 0 = failed, not pre-ticked as 1 = failed.
  assert.deepEqual(guessStatus("status", facts), { c_invert: false, c_map: null });
  const m = { ...EMPTY_MAPPING, xl: "age_from", xr: "age_to", c: "status", n: "count" };
  assert.deepEqual(statusSummary(m, facts, 27), { failed: 329, running: 5621, left: 0, interval: 0 });
  assert.deepEqual(statusSummary({ ...m, c_invert: true }, facts, 27), { failed: 5621, running: 329, left: 0, interval: 0 });
  assert.equal(codeReading(facts.status.values, false, facts.status.totals.count),
    "0 = failed (329 units in 21 rows) · 1 = still running (5,621 units in 6 rows)");
  // The which-way-round question now has both readings, in units.
  const q = flagQuestion(m, facts, 27);
  assert.match(q.no, /0 = failed: 329 failures, 5,621 still running/);
  assert.match(q.yes, /1 = failed: 5,621 failures, 329 still running/);
  // The swapped-flags check works on units too.
  assert.deepEqual(flagsLookSwapped(m, statusSummary(m, facts, 27)), { code: "1" });
  // A count column with no totals (an older preview) still says nothing rather than counting rows.
  assert.equal(statusSummary(m, columnFacts({ ...csv, value_totals: undefined }), 27), null);
});

test("a column of dates says what to work out, not only that it isn't numbers", () => {
  const f = columnFacts({ columns: ["fitted", "Hours"], preview: [["14/03/2024", 120]], dtypes: ["str", "int64"], n_rows: 9 });
  const say = (m) => dataStepIssues({ ...EMPTY_MAPPING, ...m }, f, 9).map((i) => i.text);
  assert.deepEqual(say({ x: "fitted" }), ["“fitted” holds dates (e.g. “14/03/2024”), not numbers. Reliafy needs the time from fitting to failure "
    + "(or to today, if it's still running) as a number of hours or days: work it out in the spreadsheet, then pick that column."]);
  // The same wherever a time goes: a range, late entry.
  assert.match(say({ x: "Hours", tl: "fitted" })[0], /holds dates/);
  // Pasted dates say it too, with the item's tag beside them or not.
  assert.throws(() => parsePastedValues("2024-01-05\n2024-02-01"), /This paste holds dates \(e\.g\. “2024-01-05”\).*the hours or days from one date to another/);
  assert.throws(() => parsePastedValues("2024-01-05\n2024-02-01"), (e) => e.fix === "dates"); // the upload form works them out
  assert.throws(() => parsePastedValues("item\tfailed on\nP-102\t2024-01-05"), /holds dates/);
  assert.throws(() => parsePastedValues("14 Mar 2024\n2 Apr 2024"), /holds dates/);
  // A table with other columns points at the upload.
  assert.throws(() => parsePastedValues("P-102 seal 120\nP-103 seal 300"), /"P-102" isn't a number\..*choose Upload a file/);
});

test("a paste copied from a spreadsheet: thousands commas, status words, the header's unit", () => {
  const sheet = "Hours\tStatus\n370\tfailed\n3,845\tfailed\n\n1,250\trunning\n3,100.5\tStill running";
  assert.deepEqual(parsePastedValues(sheet),
    { csv: "time,censored\n370,0\n3845,0\n1250,1\n3100.5,1\n", rows: 4, cols: 2, unit: "Hours" });
  // The same typed with spaces, or commas between the two.
  assert.equal(parsePastedValues("3,845 failed\n370, failed\n1250 still running").csv, "time,censored\n3845,0\n370,0\n1250,1\n");
  // The times column alone.
  assert.deepEqual(parsePastedValues("Operating days\n12\n30"), { csv: "time\n12\n30\n", rows: 2, cols: 1, unit: "Days" });
  // Codes are read by the column's name, as an upload reads them; without one, 0 = failed.
  assert.equal(parsePastedValues("Hours\tFailed (1 = yes)\n370\t1\n400\t0").csv, "time,censored\n370,0\n400,1\n");
  assert.equal(parsePastedValues("Hours\tCensored\n370\t1\n400\t0").csv, "time,censored\n370,1\n400,0\n");
  assert.equal(parsePastedValues("370 1\n400 0").csv, "time,censored\n370,1\n400,0\n");
  // A word that says neither is named, with what to write.
  assert.throws(() => parsePastedValues("370 failed\n400 swapped"), /^Error: Line 2: “swapped” should say whether it failed: use failed or running/);
  // Commas between values still separate them.
  assert.equal(parsePastedValues("312,420,506").rows, 3);
  assert.equal(parsePastedValues("312,420,506\n100,200,300").rows, 6);
});

test("a comma that could be thousands or a separator is asked about, with the fix offered", async () => {
  const { dropThousands } = await import("./lifeData.js");
  for (const text of ["370\n3,845\n1,480", "3,845\n1,480\n2,700"]) {
    let err;
    try { parsePastedValues(text); } catch (e) { err = e; }
    assert.equal(err?.fix, "thousands", text);
    assert.match(err.message, /holds “3,845”\. A comma separates values here, so it reads as 2 of them\./);
    assert.equal(parsePastedValues(dropThousands(text)).rows, 3);
  }
  assert.equal(dropThousands("370\n3,845\n1,234,567.5 x"), "370\n3845\n1234567.5 x");
});

test("rows below 0, and rows with no time at all, are named and can be left out in one click", () => {
  const facts = columnFacts({ columns: ["age", "ok", "bad", "status"], dtypes: ["float64", "float64", "float64", "object"], n_rows: 6,
    blanks: [1, 5, 5, 0], values: [null, null, null, [["Running", 5], ["Failed", 1]]],
    low_rows: [{ negative: 2, negative_rows: [1, 2], negative_values: [-3, -11], zero: 0, zero_rows: [] }, null, null, null] });
  const issue = dataStepIssues({ ...EMPTY_MAPPING, x: "age", c: "status", c_map: { failed: 0, running: 1 } }, facts, 6).find((i) => i.kind === "below-zero");
  assert.equal(issue.n, 2);
  assert.match(issue.text, /^Rows 1 and 2 \(-3 and -11\) have values below 0 in “age”/);
  const none = noTimeIssue(["age", "ok", "bad"], [3]);
  assert.deepEqual([none.kind, none.n, none.rows, none.col], ["no-time", 1, [3], "age"]);
  assert.match(none.text, /^Row 3 has no time: “age”, “ok” and “bad” are all blank\./);
});

test("a comparison takes a status word's meaning from the dataset's own reading", async () => {
  const { statusFromReading } = await import("./lifeData.js");
  const facts = { ended: { dtype: "object", values: { failed: 16, "still running": 4, "changed at shutdown": 1 } } };
  const said = { failed: 0, "still running": 1, "changed at shutdown": 1 };
  const got = statusFromReading("ended", { c: "ended", c_map: said }, facts);
  assert.deepEqual(got, { c_invert: false, c_map: said });
  assert.equal(statusMeaning("changed at shutdown", got), 1);
  // Another column, or a dataset that never said: guessed from the values, as before.
  assert.equal(statusMeaning("changed at shutdown", statusFromReading("ended", { c: "other", c_map: said }, facts)), null);
  assert.deepEqual(statusFromReading("failed", {}, { failed: {} }, true), { c_invert: true, c_map: null });
  assert.deepEqual(statusFromReading("", { c: "" }, facts), { c_invert: false, c_map: null });
});

test("what the rows add up to, against what was run in the one period they cover", () => {
  const facts = columnFacts({ columns: ["hours", "status"], dtypes: ["float64", "object"], totals: [258000, null] });
  assert.equal(rowsTotal({ x: "hours", c: "status" }, facts), 258000);
  // A count of units, a range, or an age each was first watched at: the column's total isn't the time watched.
  for (const more of [{ n: "units" }, { xl: "lo", xr: "hi" }, { tl: "from" }, { x: "status" }]) {
    assert.equal(rowsTotal({ x: "hours", c: "status", ...more }, facts), null);
  }
  const past = onePeriodWords(258000, "61299.9", "flight hours");
  assert.equal(past.over, true);
  assert.equal(past.title, "The rows add up to 258,000 flight hours; 61,299.9 flight hours were run in the period.");
  assert.match(past.text, /^The other 196,700 flight hours were run before it/);
  assert.equal(onePeriodWords(60000, "61299.9").over, false);
  for (const none of ["", "0", "abc"]) assert.equal(onePeriodWords(258000, none), null);
});
