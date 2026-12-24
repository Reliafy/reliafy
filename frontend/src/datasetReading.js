// A dataset's modelling reading (#dataset-reading): which column is x, c, n,
// xl/xr, tl, tr, i, m, e (failure mode) and which are the covariates Z, kept
// with the dataset from upload so building a model never asks which column is
// which. The server keeps and checks it (backend/services/dataset_reading.py,
// the same format and the same first guess: readingGuessCases.json is checked
// by both test suites). Pure, so `node --test src/` covers it.
//
//   reading = {
//     x, xl, xr, c, n, tl, tr, i, m, e, s, u, x2, // column names, "" for none (x2: a second clock beside x)
//                                           // (s: the state during the row, multi-state; kept, not yet fitted)
//     c_invert, c_map,                      // what the status values mean
//     all_failed,                           // no status column, on purpose: every row failed
//     one_stream,                           // no item column, on purpose: every row is an event of one
//                                           // stream (one fleet, one system); without it each row is a unit
//     unit, m_unit, x2_unit,                // x's unit (any unit), m's, the second clock's ("cycles")
//     z: [col], z_units: { col: unit },     // the covariates, with optional units
//     not_used: [col],                      // columns read as nothing
//   }
import {
  EMPTY_MAPPING, dataStepIssues, guessMapping, guessStatus, issueRow, pickRange, pickValue, savedMapping, startingMapping,
} from "./lifeData.js";
import { unitsNamed } from "./components/unitText.js";
import { countsFailures, guessLateEntry, guessUnit, isDateColumn, isNumeric, namedTime, saysOutcome } from "./datasetGuess.js";
import { guessTvc, tvcUnit } from "./tvcData.js";
import { cleanUnit, defaultSecondUnit } from "./twoClocks.js";
import { roleLetter, roleName, rolePlainName } from "./roleNames.js";
import { formatCount, formatPlain } from "./format.js";

export const ROLES = ["x", "xl", "xr", "c", "n", "tl", "tr", "i", "m", "e", "s", "u", "x2"];
// The selectors the upload shows, in order (x carries its range xl to xr, folded until it's
// needed): x and c first, then the less common roles folded under "More columns" (READING_MORE).
// n comes out of the fold when the file has a count, or a column that may be one (likelyCounts).
export const READING_MAIN = ["x", "c"];
export const READING_MORE = ["n", "tl", "tr", "i", "m", "e", "s", "x2"];
export const READING_ROWS = [...READING_MAIN, ...READING_MORE];
// Readings (Measurements: degradation paths, condition readings): which item, when, and the
// value first; a failure status is optional, so it waits under "More columns" with the rest.
export const READINGS_MAIN = ["i", "x", "m"];
export const READINGS_MORE = ["c", "n", "tl", "tr", "e", "s", "x2"];
// x2: a second clock beside x (a second measure of use: starts, cycles, landings), for a
// life worn by both; x2_unit its unit.

export const emptyReading = () => ({
  ...Object.fromEntries(ROLES.map((r) => [r, ""])),
  c_invert: false, c_map: null, all_failed: false, one_stream: false, record_end: null, unit: "", m_unit: "", x2_unit: "", z: [], z_units: {}, not_used: [],
});

// The second clock's unit: as typed ("cycles"), else from its column's name; blank without one.
export const secondClockUnit = (r) => (r?.x2 ? cleanUnit(r.x2_unit) || defaultSecondUnit(r.x2) : "");

const words = (name) => String(name || "").replace(/([a-z])([A-Z])/g, "$1 $2").replace(/[_\-./()[\]#:]+/g, " ").trim();
export const ITEM_NAMES = /\b(tag|serial|sn|asset|equipment|unit|item|pump|motor|machine|vehicle|truck|engine|compressor|component|system|subject|specimen|sample|pad|position)\b/i;
const BARE_ID = /\b(id|ids|no|number)\b/i;
// A class, site or make is a covariate, never the item, however it repeats.
const CATEGORY = /\b(class|classes|family|families|type|types|category|group|site|location|area|make|model|supplier|vendor|manufacturer|kind|service|duty)\b/i;
const VALUE_NAMES = /\b(value|reading|readings|measure|measured|measurement|marker|vib|vibration|wear|thickness|depth|crack|debris|level|degradation|y)\b/i;
const FREE_TEXT_NAMES = /\b(notes?|remarks?|comments?|description|desc|details?|narrative|text)\b/i;
// The end of each row's observation: tr ("Observed until", "Records end", "Trial end").
const END_NAMES = /^(tr|t end)$|\b(observed to|observed until|observation end|end of (record|records|observation|test|trial|history|data)|records? end|record end|records? to|trial end|test end|window end|last seen|censor(ed)? (time|at)|cutoff|cut off|horizon)\b/i;
const MODE_NAMES = /\b(mode|modes|cause|causes)\b/i;
// What an inspection found, in words ("cracked", "no crack at last inspection"): the outcome, never what drove it.
const FINDINGS = /\b(finding|findings|as found|found condition|condition found)\b/i;
const STATUS_NAMES = /\b(status|state|fail|failed|failure|failures|censor|censored|censoring|cens|event|events|suspend|suspended|suspension|running|survived|alive|dead)\b/i;
const CODES = new Set(["0", "1", "-1", "2"]);
const TIME_UNIT_VALUES = /^(min|mins|minutes?|h|hr|hrs|hours?|d|days?|wk|wks|w|weeks?|mo|mth|mths|months?|y|yr|yrs|years?)\.?$/i;

// The columns a reading gives a role (never also covariates).
export const usedColumns = (r) => new Set(ROLES.map((k) => r?.[k]).filter((v) => typeof v === "string" && v));

// A column of 0/1 codes only (a flag), by its few values.
function isCodeColumn(fact = {}) {
  const vals = fact?.values ? Object.keys(fact.values).filter((v) => String(v).trim() !== "") : [];
  return vals.length > 0 && vals.every((v) => v === "0" || v === "1");
}

// A column that only counts the rows (1, 2, 3…: a defect number, a line number): whole numbers from 0 or 1, a
// different one on every row.
const isRowNumber = (fact, nRows) => isNumeric(String(fact?.dtype || "")) && fact.whole === true && nRows >= 5
  && fact.nUnique != null && fact.nUnique >= nRows && (fact.sample === 0 || fact.sample === 1);

// Why a column left over isn't a covariate by default, or null: it is one.
// "one value", "a date", "an id" or "free text": one tap includes it anyway.
export function notUsedReason(name, fact = {}, nRows = 0) {
  const w = words(name);
  const nu = fact.nUnique ?? null;
  if (nu !== null && nu <= 1) return "one value";
  const dtype = String(fact.dtype || "");
  const text = !isNumeric(dtype);
  if (fact.years) return "a calendar year";
  if (isDateColumn(name, fact)) return "a date";
  if (((ITEM_NAMES.test(w) || BARE_ID.test(w)) && !CATEGORY.test(w)) || (text && nu !== null && nRows > 1 && nu >= nRows)) {
    return "an id";
  }
  if (isRowNumber(fact, nRows)) return "a row number";
  if (text && (FREE_TEXT_NAMES.test(w) || (nu !== null && nRows >= 6 && nu * 2 > nRows))) return "free text";
  const vals = fact.values ? Object.keys(fact.values).filter((v) => String(v).trim() !== "") : [];
  if (STATUS_NAMES.test(w) && !MODE_NAMES.test(w) && vals.length && vals.every((v) => CODES.has(String(v)))) return "a status";
  if (text && saysOutcome(name, vals)) return "a status";
  if (MODE_NAMES.test(w) && text) return "a failure mode";
  if (FINDINGS.test(w) && text) return "what was found";
  if (text && vals.length && vals.every((v) => TIME_UNIT_VALUES.test(String(v).trim()))) return "units";
  return null;
}

// Z (every column not used as something else) and not used (the guarded ones).
export function defaultZ(columns, facts, used, nRows) {
  const z = [], off = [];
  for (const c of columns || []) {
    if (used.has(c)) continue;
    (notUsedReason(c, facts[c], nRows) ? off : z).push(c);
  }
  return { z, not_used: off };
}

// A column named like a life of its own ("nde_hours" beside "de_hours", "life 2", "time"): two lives
// on one unit, for Correlated lives, not a covariate (MNE-COP-01). The backend's guess says the same
// (dataset_reading.second_lives).
const LIFE_NAMES = /\b(hours?|hrs?|hr|time|times|life|lives|lifetime|ttf|cycles?|km|kms|miles?|days?)\b/i;

// The numeric columns left over that look like another life of the unit whose first life is ``x``
// (named like one, and x is too): kept out of Z, as not used.
export function secondLives(columns, facts, x, used) {
  if (!x || !LIFE_NAMES.test(words(x))) return [];
  return (columns || []).filter((c) => !used.has(c) && c !== x && isNumeric(facts[c]?.dtype)
    && LIFE_NAMES.test(words(c)));
}

// A reading's other lives (columns set aside by secondLives), for the fit's suggestion of Correlated
// lives in place of Regression on Z.
export function otherLives(reading) {
  const r = reading || {};
  if (!r.x || !LIFE_NAMES.test(words(r.x))) return [];
  return (r.not_used || []).filter((c) => c !== r.x && LIFE_NAMES.test(words(c)));
}

// The item each row belongs to: a column named like one (a tag, serial,
// asset; a bare "ID" last), preferring one whose values repeat.
function itemColumn(columns, facts, nRows, used) {
  // A date is when something happened, never which item it happened to.
  const pool = columns.filter((c) => !used.has(c) && !CATEGORY.test(words(c))
    && (!isNumeric(facts[c]?.dtype) || facts[c]?.whole !== false) && !isDateColumn(c, facts[c]));
  const named = pool.filter((c) => ITEM_NAMES.test(words(c)));
  const bare = pool.filter((c) => BARE_ID.test(words(c)) && !named.includes(c));
  const repeats = (c) => facts[c]?.nUnique != null && nRows && facts[c].nUnique > 1 && facts[c].nUnique < nRows;
  for (const group of [named, bare]) {
    const hit = group.find(repeats);
    if (hit) return hit;
  }
  // Text that repeats with many values (a unit id per row of readings).
  const many = pool.find((c) => !isNumeric(facts[c]?.dtype) && repeats(c) && facts[c]?.values == null);
  return named[0] || bare[0] || many || "";
}

// The roles past the life ones (an item, a readings column) and Z, around a
// life mapping the Data step would start from.
function complete(mapping, unit, columns, facts, nRows, timeVarying = false) {
  const r = { ...emptyReading() };
  for (const k of ROLES) if (typeof mapping[k] === "string") r[k] = mapping[k];
  r.c_invert = !!mapping.c_invert;
  r.c_map = mapping.c_map || null;
  r.unit = unit || "";
  const used = usedColumns(r);
  if (!r.i) r.i = itemColumn(columns, facts, nRows, used);
  if (r.i) used.add(r.i);
  const reps = facts[r.i]?.nUnique;
  const repeated = r.i && reps != null && reps < nRows;
  if (!r.tr && !timeVarying) {
    // A 0/1 column is never a time: one named like an end of record
    // ("end_of_record": 1 on each system's last row) is the status (SWR-J05).
    const ends = columns.filter((c) => !used.has(c) && !facts[c]?.years && isNumeric(facts[c]?.dtype) && END_NAMES.test(words(c)));
    const flag = ends.find((c) => isCodeColumn(facts[c]));
    if (flag && !r.c) {
      r.c = flag;
      Object.assign(r, guessStatus(flag, facts));
      used.add(flag);
    }
    r.tr = ends.find((c) => !isCodeColumn(facts[c]) && c !== flag) || "";
    if (r.tr) used.add(r.tr);
  }
  if (!r.e && repeated) {
    // Failures by mode on items followed over time (a repairable record).
    r.e = columns.find((c) => !used.has(c) && !isNumeric(facts[c]?.dtype) && MODE_NAMES.test(words(c))) || "";
    if (r.e) used.add(r.e);
  }
  if (r.i && !r.c && !r.m && reps != null && reps < nRows) {
    // A table of readings (an item measured again and again, no status): the measured value.
    r.m = columns.find((c) => !used.has(c) && isNumeric(facts[c]?.dtype) && VALUE_NAMES.test(words(c))) || "";
    if (r.m) used.add(r.m);
  }
  // Success or failure trials: each row counts its failures, so no status is needed, and with no item
  // column it's one design's test, one stream.
  if (r.unit === "Trials" && countsFailures(r.n) && !r.c && !r.e) {
    r.all_failed = true;
    r.one_stream = !r.i;
  }
  const lives = timeVarying ? [] : secondLives(columns, facts, r.x, used);
  const split = defaultZ(columns, facts, new Set([...used, ...lives]), nRows);
  return { ...r, z: split.z, not_used: [...split.not_used, ...lives] };
}

// The app's first reading of a sheet: lifeData's guessMapping for the life
// roles, then the item, readings and Z. ``facts``: lifeData.columnFacts.
export function guessReading(columns, facts, nRows) {
  // Calendar years say when, not how long: no role takes them, and the dialog works the ages out (DatesToDays).
  const timed = columns.filter((c) => !facts[c]?.years);
  const g = guessMapping(timed, facts, nRows);
  // Start and stop rows of items (covariates over time, #60), as the Data step reads them.
  const tvc = guessTvc(timed, facts, nRows);
  if (tvc) {
    const m = { ...g.mapping, i: tvc.i, x: "", xl: tvc.xl, xr: tvc.xr, n: "", tl: "", tr: "", e: "", u: "" };
    return complete(m, tvcUnit(tvc) || g.unit, columns, facts, nRows, true);
  }
  // Years, and no column named like a time: the first number left is a measurement, not an age.
  if (timed.length < columns.length && g.mapping.x && !namedTime(g.mapping.x)) {
    return complete({ ...g.mapping, x: "" }, "", columns, facts, nRows);
  }
  return complete(g.mapping, g.unit, columns, facts, nRows);
}

// The first reading of a file opened from a repairable fit: rows of failures. With nothing in it that could name
// a system or a status (a defect log: a number and the time each was found), every row is one stream and every
// row failed; both show as ticks to take off. Any other column left over is asked about, as before.
export function eventsReading(r, facts, nRows) {
  if (!r?.x || r.i || r.c || r.xl || r.xr || r.m || r.e || r.z?.length) return r;
  const plain = (c) => ["one value", "a date", "a calendar year", "a row number", "free text"].includes(notUsedReason(c, facts[c], nRows));
  if (!(r.not_used || []).every(plain)) return r;
  return { ...r, one_stream: true, all_failed: true };
}

// A reading as a fit flow's life mapping (lifeData's EMPTY_MAPPING shape):
// the life roles, the status meanings and the per-row unit column.
export function lifeMapping(r) {
  if (!r) return { ...EMPTY_MAPPING };
  const m = { ...EMPTY_MAPPING };
  for (const k of ["x", "c", "n", "xl", "xr", "tl", "tr", "e", "u", "x2"]) m[k] = r[k] || "";
  m.c_invert = !!r.c_invert && !!r.c;
  m.c_map = r.c ? r.c_map || null : null;
  m.x2_unit = secondClockUnit(r);
  return m;
}

// The reading for a saved dataset (its detail), and where it came from:
// "saved" (kept with the dataset, or confirmed), or for a dataset saved
// before readings (or one the API guessed) the reading today's Data step
// starts from (its newest model's mapping, else the guess), marked "guessed"
// so the summary says "guessed — check it". { reading, source, from }.
export function datasetReading(detail, cols) {
  if (!detail) return null;
  if (detail.reading && detail.reading_source === "saved") {
    return { reading: { ...emptyReading(), ...detail.reading }, source: "saved", from: null };
  }
  const columns = cols.columns || [];
  const facts = cols.facts;
  if (detail.reading && detail.reading_kept) {
    // Guessed over the API and kept: shown as kept, still "guessed — check it".
    return { reading: { ...emptyReading(), ...detail.reading }, source: "guessed", from: null };
  }
  const start = startingMapping(detail.last_mapping, columns, facts, cols.n_rows);
  // Kept from its newest model, else the first guess (start and stop rows included).
  const reading = start.from ? complete(start.mapping, start.unit, columns, facts, cols.n_rows)
    : guessReading(columns, facts, cols.n_rows);
  // As fits read it before readings: no status column is every row failed.
  if (!reading.c && !reading.xl && !reading.m) reading.all_failed = true;
  // The measurements part's own reading (the server's, kept or guessed) rides along.
  if (detail.reading?.measurements) reading.measurements = detail.reading.measurements;
  // A sample is ours, and nobody using it can confirm how it's read: nothing to check.
  return { reading, source: detail.is_sample ? "saved" : "guessed", from: start.from };
}

// Whether a reading's rows follow items over time: an item column whose values
// repeat (several rows per item). A plain life model then reads one life per
// item (its last time and final status: the ``item_lives`` fit option).
export function itemRows(r, facts, nRows) {
  if (!r?.i) return false;
  const nu = facts?.[r.i]?.nUnique;
  return nu != null && nRows > 0 && nu < nRows;
}

// What a reading's rows hold (roleNames.js), so its time column is called what it is: a reading's
// time, a failure of a system that keeps failing, one of an item's several rows, a strength or a load, or else a time to failure.
// ``events``: the fit in hand is a repairable one, whatever the item column says.
const VALUE_WORDS = /\b(strength|stress|load|force|pressure|torque|voltage|breakdown)\b/i;
const VALUE_UNITS = /^(g|m|k)?(pa|n|v)$|^(psi|ksi|bar|lbf|kgf|n·?m|j|volts?|kilovolts?|newtons?)$/i;
export function valueKind(r, facts, nRows, { readings = false, events = false } = {}) {
  if (readings || r?.m) return "readings";
  if (events || r?.one_stream) return "events";
  if (itemRows(r, facts, nRows)) return "items";
  const unit = String(r?.unit || "").trim();
  if (r?.x && (unit ? VALUE_UNITS.test(unit) : VALUE_WORDS.test(words(r.x)))) return "value";
  return "life";
}

// The covariates that may really be a count: whole numbers, all 1 or more, with a name that says
// neither what was measured nor which group a row is in. Left in Z, each row would count as one
// unit, so the form says so and offers to use the column as the count. A hint only: the reading
// is never changed by it. The names a count is recognised by are datasetGuess's COUNT_NAMES.
const MEASURE_NAMES = new RegExp("\\b(temp|temperature|volts?|voltage|amps?|current|loads?|stress|force|pressure|torque|speed|rpm|rates?|"
  + "ratio|weight|mass|size|length|width|thickness|diameter|height|depth|gap|power|rating|humidity|flow|level|frequency|viscosity|"
  + "hardness|age|years?|months?|weeks?|days?|dates?|hours?|hrs?|minutes?|time|cycles?|starts?|km|kms|miles?|score|cost|price|percent|pct|"
  // An order or a code: which one, never how many.
  + "set|trial|run|test|period|step|order|seq|sequence|index|rank|codes?|version|series|floor|row|col|severity|occurrence|detection|rpn)\\b", "i");
// A name that ends in a unit: "oven_C", "Load (kN)", "kV".
const UNIT_ENDING = /(^|[\s_(\[\-/])(°?[CFK]|[kmM]?V|m?A|[kM]?W|[kMG]?Hz|[kMG]?Pa|bar|psi|k?N|N·?m|mm|cm|m|µm|um|k?g|t|L|dB|ppm|%)[)\]]?$/;
export function likelyCounts(r, facts = {}, nRows = 0) {
  if (!r || r.n || r.m) return [];
  return (r.z || []).filter((c) => {
    const f = facts[c];
    const w = words(c);
    // A different number on every row of a longer file is a row number, not a count.
    const everyRow = f?.nUnique != null && nRows > 5 && f.nUnique >= nRows;
    return f && isNumeric(f.dtype) && f.whole === true && !f.blanks && !f.nonpositive && !everyRow
      && !guessUnit(c) && !UNIT_ENDING.test(c) && !MEASURE_NAMES.test(w) && !CATEGORY.test(w);
  });
}

const DAYS_ABOVE = "Add the days with “Get the days from the dates” above, or pick a column of hours, cycles or km.";
const YEARS_ABOVE = "Add the ages with “Get the ages from the years” above, or pick a column of hours, cycles, km or ages.";

// What stops a reading being saved, each beside the selector it concerns:
// [{ col, row, text }]. x and c are required (c: a status column, or "every
// row failed" ticked; a range or a readings table needs none); the rest are
// the Data step's own checks (lifeData.dataStepIssues).
// ``readings``: a table of readings (Measurements), where a failure status is optional and the
// reading's value (m) is what's needed.
// ``need``: roles the fit in hand needs that a dataset can do without (a condition-and-life fit
// needs i, the item each row is): each missing one is a note beside its selector.
// ``dates``: the file has dates the days can be worked out from, in the box above (New dataset).
export function readingIssues(r, facts, nRows, { readings = false, need = [], events = false, dates = false } = {}) {
  const out = [];
  const kind = valueKind(r, facts, nRows, { readings, events });
  const name = (role) => roleName(role, kind);
  if (need.includes("i") && !r.i && !r.one_stream) {
    out.push({ col: null, row: "i", text: kind === "events"
      ? `Pick a column for ${name("i")}: which system each row belongs to. With one system, or no such column, tick “No item column”.`
      : `Pick a column for ${name("i")}: which item each row is.` });
  }
  const range = !!(r.xl || r.xr);
  if (!r.x && !range) {
    const text = dates === "years" ? YEARS_ABOVE : dates ? DAYS_ABOVE : pickValue(kind);
    out.push(readings ? { col: null, row: "x", text } : { col: null, row: "x", short: text,
      text: dates ? text : `${text}${pickRange(kind)} Every model is built on it, so the dataset can't be saved without it.` });
  }
  if (readings && !r.m) {
    out.push({ col: null, row: "m", text: `Pick a column for ${name("m")}: each reading's value (wear, vibration, crack length…). Readings need no failure status.` });
  }
  if (!readings && !r.c && !r.all_failed && !range && !r.m && !r.e && (r.x || range)) {
    out.push({ col: null, row: "c", text: `Pick a column for ${name("c")}, or tick “No status column: every row failed”. Without it a model can't tell failures from units still running.` });
  }
  const used = {};
  for (const k of ROLES) {
    const col = r[k];
    if (!col) continue;
    if (used[col]) out.push({ col, row: k === "u" ? "x" : k === "xl" || k === "xr" ? "x" : k, text: `“${col}” is already ${name(used[col])}: a column can have one role.` });
    else used[col] = k;
  }
  if (r.x || range) {
    const mapping = lifeMapping(r);
    for (const i of dataStepIssues(mapping, facts, nRows, r.unit, { kind })) {
      if (i.kind === "no-x") continue;
      // A dataset keeps its failure modes beside ranges and an end of record:
      // only a fit by failure mode needs exact values, and its own step says so.
      if (i.kind === "mode-exact") continue;
      if (i.kind === "dates" && dates === "years") { out.push({ ...i, row: "x", text: `“${i.col}” holds calendar years, not how long each one ran. ${YEARS_ABOVE}` }); continue; }
      if (i.kind === "dates" && dates) { out.push({ ...i, row: "x", short: `“${i.col}” holds dates: add the days from them above`, text: `“${i.col}” holds dates, not numbers. ${DAYS_ABOVE}` }); continue; }
      out.push({ ...i, row: i.row || issueRow(i, mapping) });
    }
  }
  return out;
}

// Why Save waits, in one line, or null when the reading is complete: the first note itself (so
// nobody hunts for it), led by the name of its row, and how many more there are. A problem with a
// column already picked comes before asking for the next one: someone who has just picked a date as
// the time is told about that date, not about the status.
// "Failed or still running (c): say whether “Removed” means failed or still running. 1 more note above."
export function readingWaiting(reading, facts, nRows, opts = {}) {
  const issues = readingIssues(reading, facts, nRows, opts);
  if (!issues.length) return null;
  const first = issues.find((i) => i.col) || issues[0];
  const name = roleName(first.row || "x", valueKind(reading, facts, nRows, opts));
  const text = String(first.short || first.text).replace(/\.\s*$/, "");
  // A row folded under More columns is said to be there, so nobody looks for it among the first rows
  // (n may be among them: ReadingEditor shows it there when the file has a count).
  const folded = READING_MORE.includes(first.row) && first.row !== "n" && !(opts.need || []).includes(first.row);
  const more = issues.length - 1;
  return (text.includes(name) ? `${text}${folded ? ", under More columns" : ""}`
    : `${name}${folded ? ", under More columns" : ""}: ${text.replace(/^[A-Z](?=[a-z])/, (c) => c.toLowerCase())}`)
    + `.${more ? ` ${more} more note${more === 1 ? "" : "s"} above.` : ""}`;
}

// What the reading notes without stopping the save: [{ col, row, text }].
// A failure mode beside inspection ranges or late entry: kept with the
// dataset, but a fit by failure mode needs one exact value per unit.
// A column named like the age each unit was first watched at, left unused: said beside "Observed from", with
// a way to use it. { col, row, text } or null. Units that entered late counted from new halve a fleet's rate.
export function lateEntryNote(r, columns, facts) {
  if (!r?.x || r.tl || r.xl || r.m) return null;
  const used = ROLES.map((k) => r[k]).filter(Boolean);
  const col = guessLateEntry((columns || []).map((name) => ({ name, dtype: facts[name]?.dtype })), used);
  return col ? { col, row: "tl",
    text: `“${col}” reads as the age each unit was first watched at. Left out, units that entered late count as watched from new, `
      + "and failure rates come out lower than they were." } : null;
}

// Repeated readings with no column for the unit each is from: every row would be read as one unit's, so said beside
// the item selector (it can be right: one unit watched). ``col``: the column that reads as the item, if one does.
export function oneUnitNote(r, facts = {}, nRows = 0) {
  if (!r?.m || r.i) return null;
  // An id that repeats: one that never does is a row's own number, not a unit read again and again.
  const col = (r.not_used || []).find((c) => facts[c]?.nUnique < nRows && notUsedReason(c, facts[c], nRows) === "an id") || "";
  return { col, row: "i",
    text: `With no ${roleName("i")} column, all ${nRows ? `${formatCount(nRows)} ` : ""}readings are read as one unit's. `
      + (col ? `“${col}” reads as the unit each one is from.` : "If they come from more than one unit, pick the column that says which.") };
}

export function readingNotes(r) {
  // Said beside i, so the fold holding it stays open while it's ticked.
  const stream = r?.one_stream && !r.i ? [{
    col: "", row: "i",
    text: "Every row is read as an event of one stream: a repairable model fits it as one system. Life models read each row as its own unit.",
  }] : [];
  if (!r?.e || !(r.xl || r.xr || r.tl)) return stream;
  return [...stream, {
    col: r.e, row: "e",
    text: r.xl || r.xr
      ? "Kept with the dataset as it is. Failure modes can't be fitted with inspection ranges yet: a fit reads every failure as one, "
        + "or by mode once each unit has one time in the file."
      : "Kept with the dataset as it is. A fit by failure mode needs one exact value per unit, so to fit by mode, "
        + "or to fit every failure as one, its fit asks which to leave out (for that fit only).",
  }];
}

// Which values of the status column count as failed, where the reading says: "seal leak = failed"
// (more than three: "5 values = failed"), "1 = failed" for a flag the other way round. "" for plain
// 0/1 codes and for a word that says it itself ("Failed"). ``c_map``: {value: 0 failed | 1 still running |
// -1 found failed (at a check, some time before)}.
export function failedValues({ c_map: map, c_invert: invert } = {}) {
  const read = (as) => Object.entries(map || {}).filter(([, code]) => Number(code) === as).map(([v]) => v);
  const said = (values, word) => (values.length ? `${values.length > 3 ? `${values.length} values` : values.join(", ")} = ${word}` : "");
  const failed = read(0);
  const plain = failed.every((v) => /^\s*fail/i.test(v));
  const words = [plain ? "" : said(failed, "failed"), said(read(-1), "found failed")].filter(Boolean).join(", ");
  return words || (invert ? "1 = failed" : "");
}

// A column of failure modes no role has taken, or "": beside times with no item and no status, the rows may be one
// system's failures, so the dialog keeps the item (and its one-stream tick) in the open.
export function spareMode(r, facts = {}) {
  return [...(r?.not_used || []), ...(r?.z || [])].find((c) => facts[c] && !isNumeric(facts[c].dtype) && MODE_NAMES.test(words(c))) || "";
}

// "No item column: every row is one stream" ticked or not. One machine's (or one design's) failures by
// mode are read as an item's would be: a failure-mode column set aside takes its place.
export function setOneStream(r, on, facts = {}) {
  const next = { ...r, one_stream: on };
  if (!on || r.e || r.i) return next;
  const mode = spareMode(r, facts);
  if (!mode) return next;
  return { ...next, e: mode, not_used: (r.not_used || []).filter((c) => c !== mode), z: (r.z || []).filter((c) => c !== mode) };
}

// The one-line summary: [{ key, label, letter, value }], each role by its name with its letter after it:
// "Time to failure (x) = Age (hours) · Failed or still running (c) = Status · Item (i) = Tag ·
// Failure mode = Mode · Covariates (Z): Load, Site". ``kind``: valueKind's answer.
export function readingParts(r, kind = valueKind(r, {}, 0)) {
  if (!r) return [];
  const out = [];
  const add = (key, value, extra = {}) => out.push({ key, label: rolePlainName(key, kind), letter: roleLetter(key), value, ...extra });
  if (r.x) add("x", r.x + (r.unit && r.unit !== "units" && !/\([^()]*\)\s*$/.test(r.x) ? ` (${r.unit.toLowerCase()})` : ""));
  if (r.xl) add("xl", r.xl);
  if (r.xr) add("xr", r.xr);
  if (r.c) add("c", r.c + (failedValues(r) ? ` (${failedValues(r)})` : ""));
  else if (r.e && !r.xl && !r.m) add("c", "none: a blank failure mode is still running");
  else if (r.all_failed) add("c", countsFailures(r.n) ? "each row counts its failures" : "every row failed");
  if (r.one_stream && !r.i) add("i", "none: every row is one stream");
  for (const k of ["n", "tl", "tr", "i", "m", "e", "s"]) {
    if (k === "i" && r.record_end > 0 && !r.tr) {
      out.push({ key: "record_end", label: "Record ends at", letter: "", value: `${formatPlain(r.record_end, { sig: 10 })}${r.unit && r.unit !== "units" ? ` ${r.unit.toLowerCase()}` : ""}` });
    }
    if (r[k]) add(k, r[k] + (k === "m" && r.m_unit ? ` (${r.m_unit})` : ""));
  }
  if (r.x2) {
    // Its unit when the column's name doesn't already say it ("lnd (landings)", not "landings (landings)").
    const u = secondClockUnit(r);
    add("x2", r.x2 + (u.toLowerCase() === r.x2.toLowerCase() ? "" : ` (${u})`));
  }
  if (r.z?.length) add("z", r.z.join(", "), { list: true });
  return out;
}

export function readingText(r, kind) {
  return readingParts(r, kind).map((p) => `${p.label}${p.letter ? ` (${p.letter})` : ""}${p.list ? ": " : " = "}${p.value}`).join(" · ");
}

// "Z: Load, Site, Duty (3 covariates) · not used: Remarks, Commissioning date".
export function zLine(r) {
  const z = r?.z || [];
  const off = r?.not_used || [];
  const parts = [];
  parts.push(z.length ? `Z: ${z.join(", ")} (${z.length} covariate${z.length === 1 ? "" : "s"})` : "Z: none");
  if (off.length) parts.push(`not used: ${off.join(", ")}`);
  return parts.join(" · ");
}

// The reading after a column is given a role: it leaves Z and not used, and
// any other role it had; a column freed from a role goes back to Z or not
// used by the guard.
export function setRole(r, role, col, facts, nRows) {
  const next = { ...r, [role]: col };
  if (col) for (const k of ROLES) if (k !== role && next[k] === col) next[k] = "";
  if (role === "c") next.all_failed = next.all_failed && !col;
  if (role === "i") next.one_stream = !!next.one_stream && !col;
  // The second clock's unit follows its column, unless the user typed their own.
  if (role === "x2" && (!col || !r.x2_unit || r.x2_unit === defaultSecondUnit(r.x2))) {
    next.x2_unit = col ? defaultSecondUnit(col) : "";
  }
  return withZ(next, r, facts, nRows);
}

// Life data that comes with readings of its units needs to say which unit each row is, or the readings match
// nothing: the column left out as an id takes the item's place. Unchanged where there is one already, or none.
export function withItem(r, facts, nRows) {
  if (!r || r.i || r.one_stream) return r;
  const id = (r.not_used || []).find((c) => notUsedReason(c, facts[c], nRows) === "an id");
  return id ? setRole(r, "i", id, facts, nRows) : r;
}

// Z and not used kept in step with the roles: columns given a role leave them;
// columns no longer given one come back by the guard.
export function withZ(next, prev, facts, nRows) {
  const used = usedColumns(next);
  const was = usedColumns(prev || {});
  const z = (next.z || []).filter((c) => !used.has(c));
  const off = (next.not_used || []).filter((c) => !used.has(c));
  for (const c of was) {
    if (used.has(c) || z.includes(c) || off.includes(c)) continue;
    (notUsedReason(c, facts?.[c], nRows) ? off : z).push(c);
  }
  const units = Object.fromEntries(Object.entries(next.z_units || {}).filter(([c]) => z.includes(c)));
  return { ...next, z, not_used: off, z_units: units };
}

// Include a not-used column as a covariate, or leave one out.
export function toggleZ(r, col) {
  if ((r.z || []).includes(col)) {
    return { ...r, z: r.z.filter((c) => c !== col), not_used: [...(r.not_used || []), col] };
  }
  return { ...r, z: [...(r.z || []), col], not_used: (r.not_used || []).filter((c) => c !== col) };
}

// The reading as the server keeps it (no empty extras).
export function readingPayload(r) {
  const out = emptyReading();
  for (const k of Object.keys(out)) if (r?.[k] !== undefined) out[k] = r[k];
  // The measurements part's own reading ({ i, x, m, unit, m_unit }), when it has one.
  if (r?.measurements) {
    const { i = "", x = "", m = "", unit = "", m_unit = "" } = r.measurements;
    out.measurements = { i, x, m, unit, m_unit };
  }
  return out;
}

// What a model kind needs that the reading doesn't give, in words, or null.
// ``kind``: "life", "repairable", "alt", "degradation", "joint".
export function missingFor(kind, r) {
  if (!r) return null;
  const x = r.x || r.xl;
  if (kind === "repairable" && !r.i && !r.one_stream) {
    return `A repairable model follows each system's failures, so it needs ${roleName("i")}: the column that says which system each row belongs to. `
      + "Pick it with Change, or, with no such column, tick “No item column: every row is one stream of events” there.";
  }
  if (kind === "degradation" && !x) {
    return `A degradation model follows each item's readings over time, so it needs ${roleName("x", "readings")}: the age or time of each reading. This dataset's reading has none.`;
  }
  if (kind === "degradation" && (!r.i || !r.m)) {
    const need = [...(r.i ? [] : [`${roleName("i")}, which item each row belongs to`]), ...(r.m ? [] : [`${roleName("m")}, the measured value`])];
    return `A degradation model follows each item's readings, so it needs ${need.join(", and ")}. This dataset's reading has ${need.length > 1 ? "neither" : "none"}.`;
  }
  if (!x) return `This dataset's reading has no ${roleName("x", kind === "repairable" ? "events" : "life")}: ${kind === "repairable" ? "the use at each failure" : "how long each unit ran before it failed, or has run so far"}.`;
  return null;
}

// A saved reading still names the dataset's columns (else it's read afresh).
export function readingFits(r, columns) {
  const have = new Set(columns || []);
  return [...usedColumns(r)].every((c) => have.has(c));
}

export { savedMapping };

// A saved dataset's detail in the shape /api/columns gives (the fit flows'
// Data step reads it so), with its column facts.
export function detailColumns(full) {
  return {
    columns: full.preview_columns || [],
    preview: full.preview || [],
    // Wholly blank rows are skipped by every fit, so they aren't counted.
    n_rows: full.n_rows - (full.blank_rows || 0),
    blank_rows: full.blank_rows || 0,
    n_unique: full.n_unique,
    dtypes: full.dtypes,
    blanks: full.blanks,
    values: full.values,
    whole: full.whole,
    nonpositive: full.nonpositive,
    low_rows: full.low_rows,
    totals: full.totals,
  };
}

// The reading without ``column`` (a split's dataset column, left out of every
// part): its role cleared, out of Z and not used; ``back``, a column the
// split gave back, returns to Z or not used by the guard.
export function withoutColumn(r, column, facts = {}, nRows = 0, back = "") {
  if (!r) return r;
  const out = { ...r };
  for (const k of ROLES) if (out[k] === column) out[k] = "";
  out.z = (out.z || []).filter((c) => c !== column);
  out.not_used = (out.not_used || []).filter((c) => c !== column);
  out.z_units = Object.fromEntries(Object.entries(out.z_units || {}).filter(([c]) => c !== column));
  if (back && back !== column && !usedColumns(out).has(back) && !out.z.includes(back) && !out.not_used.includes(back)) {
    (notUsedReason(back, facts[back], nRows) ? out.not_used : out.z).push(back);
  }
  return out;
}

// The unit a dataset's page shows when its reading has none: the one its newest fit was given, or
// its column names say ("hour"). The fit starts with it, still there to change, and not asked again.
export const knownUnit = (detail) => unitsNamed(detail?.time_unit);

// What a life fit takes from a dataset's reading (datasetReading.js):
// { mapping, unit, itemTimeline, z }. ``mapping``: the life roles in the Data
// step's shape (the same fit request as the Data step made for the same
// columns). Start and stop rows that follow items over time (an item column
// whose values repeat, each row a stretch xl to xr) keep the item and their
// times: a regression fits the covariates over time; a plain life model reads
// one life per item (item_lives: its last time, its status then). An item
// column on any other table is left out of a life fit, as before.
export function fitFromReading(reading, facts, nRows) {
  const mapping = lifeMapping(reading);
  const itemTimeline = itemRows(reading, facts, nRows) && !!(reading.xl && reading.xr) && !reading.x && !reading.e;
  if (itemTimeline) {
    mapping.i = reading.i;
    mapping.n = "";
    mapping.tl = "";
    mapping.tr = "";
  }
  return { mapping, unit: reading.unit || "", itemTimeline, z: reading.z || [] };
}

// The reading of pasted values (lifeData's parsePastedValues): known from the
// paste itself, so the fit flow saves it without asking. One column is times
// to failure, every one a failure; two are a time and its flag (0 = failed,
// 1 = still running). The unit is the header's ("Hours"), or blank: the Model step asks for it.
export function pastedReading(parsed) {
  const r = { ...emptyReading(), x: "time", unit: parsed?.unit || "" };
  if (parsed?.cols === 2) r.c = "censored";
  else r.all_failed = true;
  return readingPayload(r);
}
