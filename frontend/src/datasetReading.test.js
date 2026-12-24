// Run with: node --test src/
// A dataset's modelling reading (datasetReading.js): the first guess (shared
// with the server: readingGuessCases.json), Z and its guard, x and c required,
// the split column, older datasets, and the same fit request as the Data step
// made for the same columns.
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { SHEETS } from "./dataStepSheets.js";
import { FAMILY_SHEETS } from "./dataStepFamilySheets.js";
import { columnFacts, dataStepIssues, mappingFields, startingMapping } from "./lifeData.js";
import {
  datasetReading, setOneStream, spareMode, withItem, emptyReading, fitFromReading, eventsReading, guessReading, lateEntryNote, itemRows, missingFor, notUsedReason, otherLives, readingIssues,
  oneUnitNote, readingNotes, readingParts, readingPayload, readingText, readingWaiting, setRole, toggleZ, withoutColumn, zLine,
  READINGS_MAIN, READINGS_MORE, failedValues, lifeMapping,
} from "./datasetReading.js";

const CASES = JSON.parse(readFileSync(new URL("./readingGuessCases.json", import.meta.url), "utf8"));
const guess = (sheet) => guessReading(sheet.columns, columnFacts(sheet), sheet.n_rows);

// A sheet shaped like a plant's life records (an id, a tag, a class, a status
// in words, an age with its unit in the header, a failure mode, remarks, a
// commissioning date, a site and a duty), as /api/columns describes it.
const PLANT = {
  columns: ["ID", "Equipment Tag", "Equipment Class / Family", "Life Record Status (Failed / Right-censored)",
    "Cumulative Operating Age at Failure or End (h)", "Failure Mode", "Remarks", "Commissioning date", "Site",
    "Duty", "Load (kN)", "Plant"],
  n_rows: 40,
  preview: [["R001", "U1-BFP-01", "Boiler feed pump", "Right-censored", 11440, null, "Ran clean all season", "2019-03-01",
    "North", "Base", 12.5, "Unit 1"]],
  dtypes: ["str", "str", "str", "str", "int64", "str", "str", "str", "str", "str", "float64", "str"],
  n_unique: [40, 40, 3, 2, 40, 4, 35, 9, 2, 2, 31, 1],
  blanks: [0, 0, 0, 0, 0, 26, 0, 0, 0, 0, 0, 0],
  values: [null, null, { "Boiler feed pump": 20, "Coal mill": 12, Transformer: 8 },
    { "Right-censored": 26, Failed: 14 }, null, { "Mechanical seal leak": 6, Bearing: 4, Winding: 2, Liner: 2 },
    null, { "2019-03-01": 10 }, { North: 22, South: 18 }, { Base: 30, Peak: 10 }, null, { "Unit 1": 40 }],
  whole: [null, null, null, null, true, null, null, null, null, null, false, null],
};

test("the first reading of every walkthrough sheet is the one the server guesses too", () => {
  for (const [name, sheet] of Object.entries({ ...SHEETS, ...FAMILY_SHEETS })) {
    assert.deepEqual(guess(sheet), CASES[name], name);
  }
});

test("Z is every column not used as something else, less ids, dates, free text and one-value columns", () => {
  const r = guess(PLANT);
  assert.equal(r.x, "Cumulative Operating Age at Failure or End (h)");
  assert.equal(r.unit, "Hours");
  assert.equal(r.c, "Life Record Status (Failed / Right-censored)");
  assert.deepEqual(r.c_map, { "Right-censored": 1, Failed: 0 });
  assert.equal(r.e, "Failure Mode");
  assert.equal(r.i, "Equipment Tag");
  assert.deepEqual(r.z, ["Equipment Class / Family", "Site", "Duty", "Load (kN)"]);
  assert.deepEqual(r.not_used, ["ID", "Remarks", "Commissioning date", "Plant"]);
  assert.equal(zLine(r), "Z: Equipment Class / Family, Site, Duty, Load (kN) (4 covariates) · not used: ID, Remarks, "
    + "Commissioning date, Plant");
  const f = columnFacts(PLANT);
  assert.equal(notUsedReason("Remarks", f.Remarks, 40), "free text");
  assert.equal(notUsedReason("Commissioning date", f["Commissioning date"], 40), "a date");
  assert.equal(notUsedReason("ID", f.ID, 40), "an id");
  assert.equal(notUsedReason("Plant", f.Plant, 40), "one value");
  assert.equal(notUsedReason("Site", f.Site, 40), null);
  // One tap includes a guarded column, and leaves a covariate out.
  const inc = toggleZ(r, "Remarks");
  assert.ok(inc.z.includes("Remarks") && !inc.not_used.includes("Remarks"));
  assert.ok(toggleZ(inc, "Remarks").not_used.includes("Remarks"));
});

test("a column given a role leaves Z, and comes back by the guard when it's freed", () => {
  const f = columnFacts(PLANT);
  const r = guess(PLANT);
  const s = setRole(r, "s", "Duty", f, 40);
  assert.equal(s.s, "Duty");
  assert.ok(!s.z.includes("Duty"));
  const back = setRole(s, "s", "", f, 40);
  assert.ok(back.z.includes("Duty"));
  // A column moved to another role leaves its first one.
  const moved = setRole(r, "n", "Load (kN)", f, 40);
  assert.equal(moved.n, "Load (kN)");
  const tagAsX = setRole(r, "tl", "Equipment Tag", f, 40);
  assert.equal(tagAsX.i, "");
  assert.equal(readingText({ ...s, z: ["Site"] }),
    "Time to failure (x) = Cumulative Operating Age at Failure or End (h) · Failed or still running (c) = Life Record Status (Failed / Right-censored) · "
    + "Item (i) = Equipment Tag · Failure mode = Failure Mode · State (s) = Duty · Covariates (Z): Site");
});

test("x and c are required, each said beside its selector", () => {
  const f = columnFacts(PLANT);
  const none = { ...emptyReading() };
  assert.deepEqual(readingIssues(none, f, 40).map((i) => i.row), ["x"]);
  // A failure-mode column with no status column says it itself (a blank mode is still running).
  const modesOnly = { ...guess(PLANT), c: "", c_map: null };
  assert.deepEqual(readingIssues(modesOnly, f, 40), []);
  assert.match(readingText(modesOnly), /Failed or still running \(c\) = none: a blank failure mode is still running/);
  const noC = { ...modesOnly, e: "" };
  const issues = readingIssues(noC, f, 40);
  assert.deepEqual(issues.map((i) => i.row), ["c"]);
  assert.match(issues[0].text, /every row failed/);
  // "Every row failed", said on purpose, is an answer; so is a range or a table of readings.
  assert.deepEqual(readingIssues({ ...noC, all_failed: true }, f, 40), []);
  const w19 = guess(FAMILY_SHEETS.w19);
  assert.equal(w19.m, "thickness_mm");
  assert.deepEqual(readingIssues(w19, columnFacts(FAMILY_SHEETS.w19), FAMILY_SHEETS.w19.n_rows)
    .filter((i) => i.row === "c"), []);
  assert.equal(readingIssues(guess(SHEETS.w13), columnFacts(SHEETS.w13), SHEETS.w13.n_rows).length, 0);
});

test("a split: the dataset column has no role in any part, and comes back unsplit", () => {
  const f = columnFacts(PLANT);
  const r = guess(PLANT);
  const split = withoutColumn(r, "Equipment Class / Family", f, 40);
  assert.ok(!split.z.includes("Equipment Class / Family"));
  const other = withoutColumn(split, "Site", f, 40, "Equipment Class / Family");
  assert.ok(other.z.includes("Equipment Class / Family") && !other.z.includes("Site"));
  // A role on the split column is cleared (x then has to be picked again).
  assert.equal(withoutColumn(r, r.x, f, 40).x, "");
});

test("a reading saved at upload sends the same fit request as the Data step for the same sheet", () => {
  for (const [name, sheet] of Object.entries(SHEETS)) {
    const facts = columnFacts(sheet);
    const before = startingMapping(null, sheet.columns, facts, sheet.n_rows);
    // Saved, then read back by a fit flow: through the payload the server keeps.
    const saved = readingPayload(guess(sheet));
    const now = fitFromReading(saved, facts, sheet.n_rows);
    const fields = mappingFields(now.mapping);
    if (name === "window") {
      // The first guess now reads the observation window's end (tr), which the
      // Data step left to be picked by hand: the request then matches the hand-made one.
      assert.deepEqual(fields, [...mappingFields(before.mapping).slice(0, 3), ["tr", "Observed until (h)"],
        ...mappingFields(before.mapping).slice(3)], name);
    } else {
      assert.deepEqual(fields, mappingFields(before.mapping), name);
    }
    assert.equal(now.unit, before.unit, `${name} unit`);
    assert.equal(now.itemTimeline, false, name);
  }
});

test("an older dataset: its newest model's reading, else the guess, marked guessed", () => {
  const sheet = SHEETS.seals;
  const cols = { ...sheet, facts: columnFacts(sheet) };
  const fresh = datasetReading({ reading: null, reading_source: "guessed", last_mapping: null }, cols);
  assert.equal(fresh.source, "guessed");
  // A sample is ours: nobody using it is asked to check how it's read.
  assert.equal(datasetReading({ reading: null, reading_source: "guessed", last_mapping: null, is_sample: true }, cols).source, "saved");
  assert.equal(fresh.reading.c, "Status");
  const last = {
    mapping: { x: "Hours", c: "Failure mode" }, options: { c_map: { Wear: 0, Installation: 1, "": 1 } },
    unit: "Hours", model_name: "Wear only",
  };
  const kept = datasetReading({ reading: { x: "ignored" }, reading_source: "last_model", last_mapping: last }, cols);
  assert.equal(kept.source, "guessed");
  assert.equal(kept.from, "Wear only");
  assert.equal(kept.reading.c, "Failure mode");
  assert.deepEqual(kept.reading.c_map, { Wear: 0, Installation: 1, "": 1 });
  // Kept with the dataset: used as it is.
  const saved = datasetReading({ reading: { ...emptyReading(), x: "Hours", all_failed: true }, reading_source: "saved" },
    cols);
  assert.equal(saved.source, "saved");
  assert.equal(saved.reading.x, "Hours");
  // No status column, as fits read it before readings: every row failed.
  const bare = { columns: ["Hours"], n_rows: 3, dtypes: ["int64"], n_unique: [3], blanks: [0], values: [null] };
  const b = datasetReading({ reading_source: "guessed" }, { ...bare, facts: columnFacts(bare) });
  assert.equal(b.reading.all_failed, true);
  assert.deepEqual(readingIssues(b.reading, columnFacts(bare), 3), []);
});

test("start and stop rows: one life per item for a plain life model, the item kept for covariates over time", () => {
  const sheet = {
    columns: ["pump", "start_h", "stop_h", "failed", "load"], n_rows: 9,
    dtypes: ["str", "int64", "int64", "int64", "float64"], n_unique: [3, 7, 9, 2, 6], blanks: [0, 0, 0, 0, 0],
    values: [{ P1: 3, P2: 3, P3: 3 }, null, null, { 0: 6, 1: 3 }, null],
  };
  const facts = columnFacts(sheet);
  const r = guess(sheet);
  assert.equal(r.i, "pump");
  assert.equal(r.xl, "start_h");
  assert.equal(r.xr, "stop_h");
  assert.ok(itemRows(r, facts, 9));
  const f = fitFromReading(r, facts, 9);
  assert.equal(f.itemTimeline, true);
  assert.equal(f.mapping.i, "pump");
  assert.deepEqual(f.z, ["load"]);
  // An item column on a table of one row per unit is left out of a life fit.
  const plant = fitFromReading(guess(PLANT), columnFacts(PLANT), 40);
  assert.equal(plant.itemTimeline, false);
  assert.equal(plant.mapping.i, undefined);
});

test("a model kind that needs a role the reading lacks says so", () => {
  const r = guess(PLANT);
  assert.equal(missingFor("life", r), null);
  assert.match(missingFor("repairable", { ...r, i: "" }), /needs Item \(i\)/);
  assert.match(missingFor("degradation", { ...r, m: "" }), /Reading \(m\), the measured value/);
  assert.deepEqual(readingParts({ ...emptyReading(), x: "Age", unit: "Hours", c: "Status", z: ["Load"] })
    .map((p) => p.key), ["x", "c", "z"]);
});

test("the x line doesn't repeat a unit the column name already carries", () => {
  const x = (r) => readingParts({ ...emptyReading(), ...r }).find((p) => p.key === "x").value;
  assert.equal(x({ x: "Age", unit: "Hours" }), "Age (hours)");
  assert.equal(x({ x: "Age (h)", unit: "Hours" }), "Age (h)");
});

test("pasted values carry their own reading: no columns to ask about", async () => {
  const { pastedReading } = await import("./datasetReading.js");
  const { parsePastedValues } = await import("./lifeData.js");
  const two = pastedReading(parsePastedValues("1200 0\n1850 0\n2000 1\n"));
  assert.equal(two.x, "time");
  assert.equal(two.c, "censored");
  assert.equal(two.c_invert, false);
  assert.equal(two.all_failed, false);
  assert.equal(two.unit, "");
  const one = pastedReading(parsePastedValues("1200\n1850\n2000\n"));
  assert.equal(one.x, "time");
  assert.equal(one.c, "");
  assert.equal(one.all_failed, true);
});

// A status column of words, one of them not yet given a meaning.
const LIVES = {
  columns: ["Controller", "Hours", "Status"],
  preview: [["Site 01-1", 10152, "Running"], ["Site 02-1", 10152, "Running"]],
  n_rows: 63, dtypes: ["object", "int64", "object"], blanks: [0, 0, 0],
  values: [null, null, { Running: 60, Failed: 2, "Removed - wiring fault": 1 }],
  n_unique: [63, 20, 3], whole: [null, true, null],
};

test("Save waits with the note itself, beside the selector it sits by", () => {
  const f = columnFacts(LIVES);
  const r = guessReading(LIVES.columns, f, LIVES.n_rows);
  const issues = readingIssues(r, f, LIVES.n_rows);
  assert.deepEqual(issues.map((i) => i.row), ["c"]);
  // Not "the note beside x": the status column's own note, named in full.
  assert.equal(readingWaiting(r, f, LIVES.n_rows),
    "Failed or still running (c): say whether “Removed - wiring fault” means failed or still running.");
  const settled = { ...r, c_map: { ...r.c_map, "Removed - wiring fault": 1 } };
  assert.equal(readingWaiting(settled, f, LIVES.n_rows), null);
  // A problem with a column already picked comes before asking for the next one: the
  // date picked as x is what the user is looking at, not c.
  const dates = columnFacts({ columns: ["item", "failure_date"], n_rows: 7, dtypes: ["str", "str"], blanks: [0, 0],
    preview: [["P-101", "2024-03-14"]], values: [null, null], n_unique: [7, 7], whole: [null, null] });
  const picked = { ...emptyReading(), x: "failure_date", unit: "Hours" };
  assert.deepEqual(readingIssues(picked, dates, 7).map((i) => i.row), ["c", "x"]);
  assert.equal(readingWaiting(picked, dates, 7), "Time to failure (x): “failure_date” holds dates, not numbers. 1 more note above.");
  // A table of readings says it of each reading, not of a failure.
  assert.match(readingIssues({ ...picked, i: "item", m: "wear" }, dates, 7, { readings: true })[0].text, /from fitting to each reading/);
  // Two notes: the first, and how many more.
  assert.match(readingWaiting({ ...r, x: "", all_failed: false }, f, LIVES.n_rows), /^Pick a column for Time to failure \(x\): .*or has run so far\.$/);
});

// Inspection data (a range on some rows) with a failure-mode column.
const RETURNS = {
  columns: ["serial", "age_months", "last_ok_months", "found_failed_months", "status", "mode"],
  preview: [["PC2-10001", 28, null, null, "Running", null], ["PC2-10002", null, 6, 12, "Failed", "solder"]],
  n_rows: 600, dtypes: ["object", "float64", "float64", "float64", "object", "object"], blanks: [0, 20, 580, 580, 0, 501],
  values: [null, null, null, null, { Running: 501, Failed: 99 }, { solder: 60, capacitor: 39 }],
  n_unique: [600, 50, 10, 10, 2, 2], whole: [null, true, true, true, null, null],
};

test("a dataset keeps failure modes beside ranges: a note, not a block", () => {
  const f = columnFacts(RETURNS);
  const r = { ...emptyReading(), x: "age_months", xl: "last_ok_months", xr: "found_failed_months", c: "status",
    c_map: { Running: 1, Failed: 0 }, e: "mode", unit: "Months" };
  assert.deepEqual(readingIssues(r, f, RETURNS.n_rows), []);
  assert.equal(readingWaiting(r, f, RETURNS.n_rows), null);
  assert.equal(readingNotes(r).length, 1);
  assert.equal(readingNotes(r)[0].row, "e");
  assert.deepEqual(readingNotes({ ...r, xl: "", xr: "" }), []);
});

test("repeated readings with no item: said to be read as one unit's, with the column that looks like it", () => {
  const cols = { columns: ["gearbox_id", "hours", "wear_mm"], preview: [["G-1", 100, 0.2]], n_rows: 24, dtypes: ["object", "int64", "float64"],
    blanks: [0, 0, 0], values: [null, null, null], n_unique: [6, 4, 24], whole: [null, true, false] };
  const f = columnFacts(cols);
  const r = { ...emptyReading(), x: "hours", m: "wear_mm", unit: "Hours", not_used: ["gearbox_id"] };
  const note = oneUnitNote(r, f, 24);
  assert.equal(note.row, "i");
  assert.equal(note.col, "gearbox_id");
  assert.match(note.text, /^With no Item \(i\) column, all 24 readings are read as one unit's\./);
  // It doesn't stop the save: one unit watched is a dataset too.
  assert.deepEqual(readingIssues(r, f, 24), []);
  // A number that never repeats is the row's own, not a unit's.
  assert.equal(oneUnitNote(r, { ...f, gearbox_id: { ...f.gearbox_id, nUnique: 24 } }, 24).col, "");
  assert.equal(oneUnitNote({ ...r, i: "gearbox_id" }, f, 24), null);
  assert.equal(oneUnitNote({ ...r, m: "" }, f, 24), null);
});

// A replacement log of one fleet: a date, the fleet's hours, the set it was
// on (a few values), the part and the reason. The date is never the item.
const FLEET_LOG = {
  columns: ["replacement", "date", "fleet_hours", "genset", "part", "reason"],
  n_rows: 48,
  preview: [[1, "2023-12-01", 191, "GS-09", "FLP-20 fuel lift pump", "failed in service"]],
  dtypes: ["int64", "str", "int64", "str", "str", "str"],
  n_unique: [48, 47, 48, 12, 1, 1],
  blanks: [0, 0, 0, 0, 0, 0],
  values: [null, null, null, { "GS-01": 4, "GS-02": 4, "GS-09": 5 }, { "FLP-20 fuel lift pump": 48 },
    { "failed in service": 48 }],
  whole: [true, null, true, null, null, null],
};

test("a date column is never guessed as the item", () => {
  const r = guess(FLEET_LOG);
  assert.equal(r.x, "fleet_hours");
  assert.equal(r.i, "");
  assert.ok(r.not_used.includes("date"));
});

test("every row as one stream: said on purpose, cleared by picking an item", () => {
  const facts = columnFacts(FLEET_LOG);
  const r = { ...guess(FLEET_LOG), one_stream: true };
  assert.equal(missingFor("repairable", r), null);
  assert.match(missingFor("repairable", { ...r, one_stream: false }), /one stream/);
  assert.deepEqual(readingParts(r).find((p) => p.key === "i"), { key: "i", label: "Item", letter: "i", value: "none: every row is one stream" });
  assert.equal(setRole(r, "i", "genset", facts, FLEET_LOG.n_rows).one_stream, false);
  assert.equal(readingPayload(r).one_stream, true);
});

test("the end of record is kept on the reading and shown on its summary", () => {
  assert.equal(emptyReading().record_end, null);
  const r = { ...emptyReading(), x: "fleet_hours", all_failed: true, one_stream: true, unit: "Hours", record_end: 216000 };
  const part = readingParts(r).find((p) => p.key === "record_end");
  assert.equal(part.label, "Record ends at");
  assert.match(part.value, /216,000 hours/);
  assert.ok(readingText(r).includes("Record ends at = 216,000 hours"));
  // A column of ends (tr) says it instead; with none, nothing is shown.
  assert.equal(readingParts({ ...r, tr: "ends" }).some((p) => p.key === "record_end"), false);
  assert.equal(readingParts({ ...r, record_end: null }).some((p) => p.key === "record_end"), false);
});

test("readings (Measurements): no failure status needed, the value is", () => {
  const facts = { unit: { numeric: false }, hours: { numeric: true }, wear: { numeric: true } };
  const base = { ...emptyReading(), i: "unit", x: "hours" };
  // As a life table, a missing status stops the save until m is picked; as readings, m is what's asked for.
  assert.equal(readingIssues(base, facts, 20).some((i) => i.row === "c"), true);
  const asReadings = readingIssues(base, facts, 20, { readings: true });
  assert.equal(asReadings.some((i) => i.row === "c"), false);
  assert.equal(asReadings[0].row, "m");
  assert.match(asReadings[0].text, /Readings need no failure status/);
  const done = readingIssues({ ...base, m: "wear" }, facts, 20, { readings: true });
  assert.equal(done.some((i) => i.row === "c" || i.row === "m"), false);
  assert.deepEqual(READINGS_MAIN, ["i", "x", "m"]);
  assert.equal(READINGS_MORE.includes("c"), true);
});

test("a fit that needs i says so beside i, and a folded row's note says where it is", async () => {
  const { readingIssues: issuesOf, readingWaiting: waitingOf } = await import("./datasetReading.js");
  const r = { ...emptyReading(), x: "age", c: "status" };
  const facts = { age: { dtype: "float64" }, status: { dtype: "int64", values: [{ label: "0", rows: 2 }, { label: "1", rows: 2 }] },
    gearbox: { dtype: "object", sample: "G01", n_unique: 2 } };
  assert.equal(issuesOf(r, facts, 4).some((i) => i.row === "i"), false);
  const need = issuesOf(r, facts, 4, { need: ["i"] });
  assert.equal(need[0].row, "i");
  assert.match(waitingOf(r, facts, 4, { need: ["i"] }), /^Pick a column for Item \(i\): which item each row is\.$/);
  // Folded under More columns: said to be there.
  assert.match(waitingOf({ ...r, tr: "gearbox" }, facts, 4), /^Observed up to \(tr\), under More columns: .*give it Item \(i\) instead\.$/);
});

// SWR-J05: "end_of_record" (a 0/1 flag) was guessed as tr, a time, and c was left empty.
test("a 0/1 column named like an end of record is the status, never a time", () => {
  const sheet = {
    columns: ["meter", "hours", "end_of_record"], n_rows: 214, dtypes: ["object", "float64", "int64"],
    n_unique: [30, 214, 2], values: [null, null, { 0: 184, 1: 30 }], whole: [null, false, true],
    preview: [["M-01", 58.1, 0], ["M-01", 148.8, 0], ["M-01", 2143, 1]],
  };
  const r = guessReading(sheet.columns, columnFacts(sheet), sheet.n_rows);
  assert.equal(r.c, "end_of_record");
  assert.equal(r.tr, "");
  assert.equal(r.c_invert, false);
  assert.equal(r.i, "meter");
  assert.equal(r.x, "hours");
  // a numeric end of record (hours) is still tr
  const hours = { ...sheet, columns: ["meter", "hours", "end_of_record"], n_unique: [30, 214, 30], values: [null, null, null], whole: [null, false, false] };
  assert.equal(guessReading(hours.columns, columnFacts(hours), hours.n_rows).tr, "end_of_record");
});

test("a second life column is not a covariate; the fit suggests Correlated lives (MNE-COP-01)", () => {
  const cols = ["motor", "de_hours", "nde_hours", "load"];
  const facts = {
    motor: { dtype: "object", nUnique: 120 },
    de_hours: { dtype: "float64", nUnique: 120 },
    nde_hours: { dtype: "float64", nUnique: 119 },
    load: { dtype: "float64", nUnique: 12 },
  };
  const r = guessReading(cols, facts, 120);
  assert.equal(r.x, "de_hours");
  assert.deepEqual(r.z, ["load"]);
  assert.ok(r.not_used.includes("nde_hours"));
  assert.deepEqual(otherLives(r), ["nde_hours"]);
  // A covariate not named like a life stays in Z.
  assert.deepEqual(otherLives({ x: "de_hours", not_used: ["Commissioning date"] }), []);
});

test("the form asks for the time and how it ended first; the count waits under More columns", async () => {
  const { READING_MAIN, READING_MORE } = await import("./datasetReading.js");
  assert.deepEqual(READING_MAIN, ["x", "c"]);
  assert.equal(READING_MORE[0], "n");
});

test("a covariate that may be a count is offered as one, and the reading itself doesn't change", async () => {
  const { likelyCounts } = await import("./datasetReading.js");
  const sheet = (name, over = {}) => ({
    columns: ["hours", "status", name], dtypes: ["float64", "str", "int64"], n_rows: 8, n_unique: [8, 2, 4], whole: [true, null, true],
    nonpositive: [0, null, 0], blanks: [0, 0, 0], values: [null, { Failed: 5, Running: 3 }, null], preview: [[120, "Failed", 3]], ...over,
  });
  const hint = (name, over) => {
    const csv = sheet(name, over), f = columnFacts(csv);
    const r = guessReading(csv.columns, f, csv.n_rows);
    assert.deepEqual([r.n, r.z.includes(name) || r.not_used.includes(name)], ["", true], name);
    return likelyCounts(r, f, csv.n_rows);
  };
  for (const name of ["parts", "Fleet returned", "demands"]) assert.deepEqual(hint(name), [name]);
  // What was measured, a unit, a group or an order: never offered.
  for (const name of ["Load", "oven_C", "kV", "Speed (rpm)", "Site", "Batch type", "Set", "Severity"]) assert.deepEqual(hint(name), [], name);
  // Not a count of units: decimals, a 0 or a negative, a blank, a different number on every row.
  assert.deepEqual(hint("parts", { whole: [true, null, false] }), []);
  assert.deepEqual(hint("parts", { nonpositive: [0, null, 1] }), []);
  assert.deepEqual(hint("parts", { blanks: [0, 0, 1] }), []);
  assert.deepEqual(hint("parts", { n_unique: [8, 2, 8] }), []);
  // A file with its count already picked, or a table of readings, has nothing to ask.
  const csv = sheet("parts"), f = columnFacts(csv), r = guessReading(csv.columns, f, 8);
  assert.deepEqual(likelyCounts({ ...r, n: "qty" }, f, 8), []);
  assert.deepEqual(likelyCounts({ ...r, m: "wear" }, f, 8), []);
});

test("the status says which of its values counted as failed", () => {
  const read = (r) => readingText({ ...emptyReading(), x: "hours", c: "failure_mode", ...r });
  assert.match(read({ c_map: { "seal leak": 0, "bearing wear": 1 } }), /\(c\) = failure_mode \(seal leak = failed\)/);
  assert.match(read({ c_invert: true }), /failure_mode \(1 = failed\)/);
  assert.match(read({}), /\(c\) = failure_mode$/);
  assert.equal(failedValues({ c_map: { a: 0, b: 0, c: 0, d: 0, e: 1 } }), "4 values = failed");
  assert.equal(failedValues({ c_map: { a: 1 } }), "");
  assert.equal(failedValues({ c_map: { clear: 1, crack: -1 } }), "crack = found failed");
  assert.equal(failedValues({ c_map: { a: 0, b: -1 } }), "a = failed, b = found failed");
  assert.equal(failedValues({ c_map: { Failed: 0, b: -1 } }), "b = found failed");
  assert.equal(failedValues({ c_map: { Failed: 0, Running: 1 } }), "");
  assert.equal(failedValues(undefined), "");
});

// 586 of 606 rows had an age and no inspection window; the window was read as every row's time.
test("a time column beside a mostly blank inspection range is the time, and the range fills its gaps", () => {
  const facts = {
    serial: { dtype: "str", blanks: 0, nUnique: 600, values: null },
    age_months: { dtype: "float64", blanks: 20, nUnique: 40, values: null },
    last_ok_months: { dtype: "float64", blanks: 586, nUnique: 9, values: null },
    found_failed_months: { dtype: "float64", blanks: 580, nUnique: 11, values: null },
    status: { dtype: "str", blanks: 0, nUnique: 2, values: { Running: 501, Failed: 99 } },
  };
  const r = guessReading(Object.keys(facts), facts, 600);
  assert.deepEqual([r.x, r.xl, r.xr, r.c], ["age_months", "last_ok_months", "found_failed_months", "status"]);
  assert.deepEqual(r.z, []);
  // With no other time to read them from, the rows with neither end are said, and stop the save.
  const issues = dataStepIssues(lifeMapping({ ...r, x: "" }), facts, 600, "Months").map((i) => i.text);
  assert.ok(issues.some((t) => /^At least 566 rows have neither “last_ok_months” nor “found_failed_months”/.test(t)), issues.join("\n"));
  assert.ok(!dataStepIssues(lifeMapping(r), facts, 600, "Months").some((i) => /neither/.test(i.text)));
});

test("a fit starts with the unit the dataset's page shows, when its reading has none", async () => {
  const { knownUnit } = await import("./datasetReading.js");
  assert.equal(knownUnit({ time_unit: "hour" }), "hours");
  assert.equal(knownUnit({ time_unit: "kilometer" }), "kilometres"); // the spelling the fitted models use
  assert.equal(knownUnit({ time_unit: null }), "");
  assert.equal(knownUnit(null), "");
});

test("a repairable upload asks which system each row belongs to, or for the tick that there's one", () => {
  const facts = { hours: { dtype: "float64" }, mode: { dtype: "object" } };
  const r = { x: "hours", all_failed: true, unit: "Hours", z: [] };
  const wait = (extra) => readingWaiting({ ...r, ...extra }, facts, 5, { need: ["i"], events: true });
  assert.match(wait({}), /which system each row belongs to.*No item column/);
  assert.equal(wait({ one_stream: true }), null);
  assert.equal(wait({ i: "mode" }), null);
  assert.equal(readingWaiting(r, facts, 5), null); // any other upload doesn't need one
});

test("an outcome in words beside an inspection range isn't a covariate", () => {
  const fact = (values) => ({ dtype: "str", nUnique: Object.keys(values).length, values });
  assert.equal(notUsedReason("result", fact({ failed: 36, "not failed at end of test": 4 }), 40), "a status");
  assert.equal(notUsedReason("Outcome", fact({ "Found failed": 9, "Still OK": 11 }), 20), "a status");
  assert.equal(notUsedReason("state", fact({ Running: 9, Idle: 11 }), 20), null); // a condition, not an outcome
  assert.equal(notUsedReason("state", fact({ Operating: 9, Active: 11 }), 20), null); // nothing says failed
  assert.equal(notUsedReason("Test result code", fact({ failed: 9, passed: 11 }), 20), null); // named a code: left to say
});

test("trials and their failures need no status and no item column", () => {
  const facts = { trials: { dtype: "int64", nUnique: 5, whole: true }, failures: { dtype: "int64", nUnique: 4, whole: true },
    item: { dtype: "str", nUnique: 1, values: { igniter: 5 } } };
  const r = guessReading(["trials", "failures"], facts, 5);
  assert.deepEqual([r.x, r.n, r.all_failed, r.one_stream], ["trials", "failures", true, true]);
  assert.equal(readingParts(r).find((p) => p.key === "c").value, "each row counts its failures");
  const named = guessReading(["item", "trials", "failures"], facts, 5);
  assert.deepEqual([named.i, named.all_failed, named.one_stream], ["item", true, false]);
});

test("one stream's failure modes are read as an item's would be", () => {
  const facts = { test_hours: { dtype: "float64", nUnique: 6 }, failure_mode: { dtype: "str", nUnique: 4, values: { A: 1, B: 1, C: 3, D: 1 } } };
  const r = guessReading(["test_hours", "failure_mode"], facts, 6);
  assert.deepEqual([r.e, r.not_used], ["", ["failure_mode"]]);
  assert.equal(spareMode(r, facts), "failure_mode"); // so the item, with the tick under it, is in the open
  const one = setOneStream(r, true, facts);
  assert.equal(spareMode(one, facts), "");
  assert.deepEqual([one.one_stream, one.e, one.not_used], [true, "failure_mode", []]);
  // Taken off again, the column stays where it is on show: nothing is undone behind the reader's back.
  assert.equal(setOneStream(one, false, facts).e, "failure_mode");
});

// Rows as /api/datasets/preview gives them: 85 defects numbered 1 to 85, each at its test hours.
const DEFECTS = { columns: ["defect", "test_hours_when_found"], dtypes: ["int64", "float64"], blanks: [0, 0], values: [null, null],
  n_unique: [85, 77], whole: [true, true], preview: [[1, 1], [2, 5], [3, 5]] };

test("a row number isn't a covariate, and a plain defect log is ready for a repairable fit", () => {
  const f = columnFacts(DEFECTS);
  assert.equal(notUsedReason("defect", f.defect, 85), "a row number");
  assert.equal(notUsedReason("defect", { ...f.defect, sample: 40 }, 85), null); // whole numbers that don't count the rows
  assert.equal(notUsedReason("defect", { ...f.defect, nUnique: 12 }, 85), null);
  const r = guessReading(DEFECTS.columns, f, 85);
  assert.equal(r.x, "test_hours_when_found");
  assert.deepEqual([r.z, r.not_used, r.one_stream, r.all_failed], [[], ["defect"], false, false]); // life data is still asked
  const e = eventsReading(r, f, 85);
  assert.deepEqual([e.one_stream, e.all_failed], [true, true]);
  // A column that may name the system or the status is still asked about.
  const sheet = { ...DEFECTS, columns: ["severity", "test_hours_when_found"], n_unique: [4, 77], values: [{ 1: 20, 2: 30, 3: 20, 4: 15 }, null] };
  const g = columnFacts(sheet);
  assert.equal(eventsReading(guessReading(sheet.columns, g, 85), g, 85).one_stream, false);
});

test("an entry age left out is pointed out, with the reading that uses it silent", () => {
  const sheet = { columns: ["entry_age_days", "exit_age_days", "failed"], dtypes: ["float64", "float64", "int64"], blanks: [0, 0, 0],
    values: [null, null, { 0: 80, 1: 20 }], n_unique: [90, 95, 2], whole: [false, false, true], preview: [[10, 400, 1]] };
  const f = columnFacts(sheet);
  const r = guessReading(sheet.columns, f, 100);
  assert.equal(r.tl, "entry_age_days");
  assert.equal(lateEntryNote(r, sheet.columns, f), null);
  const off = setRole(r, "tl", "", f, 100);
  assert.deepEqual([lateEntryNote(off, sheet.columns, f).col, lateEntryNote(off, sheet.columns, f).row], ["entry_age_days", "tl"]);
  assert.equal(lateEntryNote(off, ["exit_age_days", "failed"], f), null);
});

test("a calendar year is when, not how long: no role takes it, and the note says where the ages come from", () => {
  const sheet = { columns: ["position", "site", "install_year", "replaced_year"], n_rows: 30, n_unique: [20, 2, 14, 9],
    preview: [["PS-01", "North", 2003, 2021]], dtypes: ["str", "str", "int64", "float64"], blanks: [0, 0, 0, 12],
    values: [null, { North: 16, South: 14 }, null, null], whole: [null, null, true, true], years: [false, false, true, true] };
  const facts = columnFacts(sheet);
  const r = guess(sheet);
  assert.deepEqual([r.x, r.i, r.z, r.not_used], ["", "position", ["site"], ["install_year", "replaced_year"]]);
  assert.match(readingIssues(r, facts, 30, { dates: "years" })[0].text, /^Add the ages with “Get the ages from the years” above/);
  const picked = readingIssues({ ...r, x: "install_year", all_failed: true }, facts, 30, { dates: "years" });
  assert.match(picked[0].text, /^“install_year” holds calendar years, not how long each one ran\. Add the ages/);
  assert.match(readingIssues({ ...r, x: "install_year", all_failed: true }, facts, 30)[0].text, /it works the ages out from the years\. If they are ages, rename the column\.$/);
});

test("life data that comes with readings of its units reads its id as the item, so the two match", () => {
  const sheet = { columns: ["gearbox", "hours", "status"], n_rows: 60, n_unique: [60, 40, 2], preview: [["GB-01", 9000, "failed"]],
    dtypes: ["str", "int64", "str"], blanks: [0, 0, 0], values: [null, null, { failed: 44, running: 16 }], whole: [null, true, null] };
  const facts = columnFacts(sheet);
  const r = guess(sheet);
  assert.deepEqual([r.i, r.not_used], ["", ["gearbox"]]);
  const read = withItem(r, facts, 60);
  assert.deepEqual([read.i, read.not_used], ["gearbox", []]);
  assert.equal(withItem(read, facts, 60), read);
  assert.equal(withItem({ ...r, one_stream: true }, facts, 60).i, "");
});
