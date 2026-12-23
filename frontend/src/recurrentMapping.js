// First guesses for a repairable model's columns: the system (i), each
// failure's time (x), each system's end of record (tr) and the failure mode.
// Pure, so `node --test src/` covers it.
//   - a time (x or tr) is only ever a numeric column: a text column such as
//     a site is never guessed as one;
//   - the end of record is a numeric column named like "observed to",
//     "records end", "end of record", "trial end", "tr": guessed rather than
//     offered as a covariate, since leaving it out changes the fit;
//   - the time is a numeric column named like hours, time, age, failure, and
//     not like an end; else the first numeric column that isn't the end.

import { guessUnit } from "./datasetGuess.js";
import { ROLES, missingFor, withZ } from "./datasetReading.js";
import { codedStatus, unitColumnProblem } from "./readingCodes.js";
import { roundSig } from "./format.js";
import { pickValue } from "./lifeData.js";
import { roleName, roleNames } from "./roleNames.js";

const words = (name) => String(name ?? "").replace(/([a-z])([A-Z])/g, "$1 $2").replace(/[_\-.()/#:]+/g, " ")
  .replace(/\s+/g, " ").trim().toLowerCase();

const END_WORDS = /^(tr|t end|t_end)$|\b(observed to|observed until|observed|observation end|end of (record|records|observation|test|trial|history|data)|records? end|record end|records? to|end|ends|ended|until|trial end|test end|window end|last seen|censor(ed)? (time|at)|cutoff|cut off|horizon|stop|stopped)\b/;
const TIME_WORDS = /\b(time|times|hours?|hrs?|age|failure|failures|event|events|km|kms|miles?|cycles?|days?|operating|run|runtime|starts?|landings?)\b/;
const ID_WORDS = /^(i|id)$|\b(id|system|systems|unit|units|asset|machine|equipment|item|serial|sn|tag|truck|vehicle|pump|compressor|engine|component|fleet no|number|name)\b/;
const MODE_RE = /^(failure[ _-]?)?mode$|^cause$|^failure[ _-]?cause$/i;

// Is a column numeric? Its dtype when known ("int64", "float64"), else its
// preview values: numbers (or blanks) only.
export function numericColumns(columns, { dtypes = null, preview = [] } = {}) {
  return (columns || []).map((c, k) => {
    if (dtypes && dtypes[k]) return /int|float/.test(String(dtypes[k]));
    const vals = (preview || []).map((row) => (Array.isArray(row) ? row[k] : row?.[c]))
      .filter((v) => v !== null && v !== undefined && String(v).trim() !== "");
    return vals.length > 0 && vals.every((v) => typeof v === "number" || Number.isFinite(Number(v)));
  });
}

export function guessRecurrentMapping(columns, { dtypes = null, preview = [] } = {}) {
  const cols = columns || [];
  const numeric = numericColumns(cols, { dtypes, preview });
  const isNum = (c) => numeric[cols.indexOf(c)];
  const num = cols.filter(isNum);
  const text = cols.filter((c) => !isNum(c));
  const mode = cols.find((c) => MODE_RE.test(String(c).trim())) || "";
  const i = text.find((c) => ID_WORDS.test(words(c)) && c !== mode)
    || cols.find((c) => ID_WORDS.test(words(c)) && c !== mode)
    || text.find((c) => c !== mode) || cols[0] || "";
  const tr = num.find((c) => c !== i && END_WORDS.test(words(c))) || "";
  const free = num.filter((c) => c !== i && c !== tr);
  const x = free.find((c) => TIME_WORDS.test(words(c))) || free[0] || "";
  return { i, x, c: "", n: "", tl: "", tr, mode };
}

// The warning the Data step shows while no end of record is mapped.
export const NO_RECORD_END = "No end of record is given, so each system's record will be taken to end at its "
  + "last failure, which makes failures look closer together at the end than they were if it ran on. Enter when "
  + "the record ended below, or pick the column that says how far each item's record goes (tr).";

// A dataset's ``last_recurrent_mapping`` (how its newest repairable model read
// the columns) as { mapping, unit, from }, or null when it doesn't fit these
// columns: a refit from a saved dataset starts there, not from a fresh guess.
export function savedRecurrentMapping(saved, columns) {
  const m = saved?.mapping;
  if (!m || !m.x || !(m.i || m.one_stream)) return null;
  const have = new Set(columns || []);
  const keys = ["i", "x", "c", "n", "tl", "tr", "mode", "ws", "we"];
  const fields = keys.filter((k) => typeof m[k] === "string" && m[k]);
  const z = Array.isArray(m.z) ? m.z.filter(Boolean) : [];
  if ([...fields.map((k) => m[k]), ...z].some((c) => !have.has(c))) return null;
  const meant = m.c && m.c_map ? { c_map: m.c_map } : m.c && m.c_invert ? { c_invert: true } : {};
  return {
    mapping: { i: "", x: "", c: "", n: "", tl: "", tr: "", mode: "", ...Object.fromEntries(fields.map((k) => [k, m[k]])),
               ...meant, ...(!m.i ? { one_stream: true } : {}), ...(z.length ? { z } : {}) },
    unit: saved.unit || "",
    from: saved.model_name || "",
  };
}

// The repairable Data step: the shared selectors (ColumnMapper) with i first,
// only those the repairable fit takes (no range: xl / xr aren't read), the
// failure mode sent as ``mode``.
export const RECURRENT_ROWS = ["i", "x", "c", "n", "tl", "tr", "e"];
export const RECURRENT_KEYS = { e: "mode" };
export const RECURRENT_WORDS = {
  i: "which item each row belongs to",
  x: "the value at each failure, counted from new",
  c: "a failure, or the end of the record",
  n: "how many failures the row stands for",
  tl: "start of record: observed only from this value",
  tr: "end of record: observed only up to this value",
  e: "optional: each failure's cause",
};
export const RECURRENT_NONE = {
  c: "— none: every row is a failure —",
  tl: "— none: watched from new —",
  tr: "— none: each record ends at its last failure —",
};

// What stops a repairable mapping, or needs saying, beside its selector:
// [{ row, text, note? }] (``note``: said, but doesn't stop Next).
export function recurrentIssues(map, windows = "", recordEnd = "", datasetEnd = null) {
  const out = [];
  if (!map.i && !map.one_stream) out.push({ row: "i", text: `Pick a column for ${roleName("i")}: which item each row belongs to.` });
  if (!map.x) out.push({ row: "x", text: pickValue("events") });
  if (map.i && map.x && map.i === map.x) out.push({ row: "x", text: `${roleNames(["x", "i"], "events")} are the same column: pick a different one for each.` });
  // Counts at inspections: x is each inspection's time, n the failures it found; no status or record ends.
  if (map.panel) {
    if (!map.n) out.push({ row: "n", text: `Pick a column for ${roleName("n", "events")}: the failures each inspection found since the one before.` });
    if (map.c || map.tr || map.tl) out.push({ row: map.c ? "c" : map.tr ? "tr" : "tl", text: "Counts at inspections take no status, start or end of record: each system is watched to its last inspection. Leave them out of the reading." });
    return out;
  }
  if (out.length === 0 && !map.tr && !map.c && !(map.ws && map.we) && !String(windows || "").trim()
      && !String(recordEnd ?? "").trim() && !(datasetEnd > 0)) {
    out.push({ row: "tr", text: NO_RECORD_END, note: true });
  }
  return out;
}

// What's wrong with a typed end of test, in words (null: fine or blank).
export function recordEndIssue(value) {
  const v = String(value ?? "").trim();
  if (!v) return null;
  const n = Number(v);
  return Number.isFinite(n) && n > 0 ? null : "Enter the time the test stopped, above 0.";
}

// Each system's own end of record as it's typed ({ system: text }): { ends } ({ system: number }) once every one is
// there, else { issue } in words.
export function ownRecordEnds(typed, systems) {
  const ends = {};
  const without = [];
  for (const sid of systems || []) {
    const v = String(typed?.[sid] ?? "").trim();
    if (!v) without.push(sid);
    else if (recordEndIssue(v)) return { issue: `${sid}: enter the time its record ran to, above 0.` };
    else ends[sid] = Number(v);
  }
  if (!without.length) return { ends };
  const named = without.length > 3 ? `${without.slice(0, 3).join(", ")} and ${without.length - 3} more` : without.join(", ");
  return { issue: `Give every system the time its record ran to. Still empty: ${named}.` };
}

// How many systems had no failures, as typed: a whole number, or blank for none. What's wrong with it, or null.
export function eventFreeIssue(value) {
  const v = String(value ?? "").trim();
  if (!v) return null;
  const n = Number(v);
  return Number.isInteger(n) && n >= 0 && n <= 2000 ? null : "Enter a whole number, up to 2,000.";
}

// The column fields a repairable fit is sent as (api.js recurrentForm):
// [[field, value]], in order: i, x, the optional modifiers, the covariates.
export function recurrentFields(mapping) {
  const out = [["i", mapping.i], ["x", mapping.x]];
  if (!mapping.i && mapping.one_stream) out.push(["one_stream", "true"]);
  if (mapping.panel) out.push(["panel", "true"]);
  // Ids typed two ways read as one system, and how many systems had no failures (so have no row).
  if (mapping.i && mapping.same_ids) out.push(["same_ids", "true"]);
  if (Number(mapping.event_free) > 0) out.push(["event_free", String(mapping.event_free)]);
  ["c", "n", "tl", "tr", "t", "mode", "ws", "we", "downtime", "cost", "block"].forEach((k) => { if (mapping[k]) out.push([k, mapping[k]]); });
  // What the status column's values mean, where they aren't the codes themselves.
  if (mapping.c && mapping.c_map) out.push(["c_map", JSON.stringify(mapping.c_map)]);
  else if (mapping.c && mapping.c_invert) out.push(["c_invert", "true"]);
  (mapping.z || []).forEach((col) => out.push(["z", col]));
  return out;
}

// A saved dataset's reading (datasetReading.js) as the repairable fit's
// mapping, so a fit from a saved dataset asks no column questions:
// { mapping, unit, status, missing }.
//   - i, x, c, n, tl, tr and the failure mode e (sent as ``mode``); the
//     covariates (the reading's Z) only for the covariate models
//     (recurrentWithCovariates), so the other models' requests are as before;
//   - ``c_map`` or ``c_invert``: what c's values mean, where they're words or
//     1 = a failure ("end of record" and the like the server reads itself);
//   - ``status``: readingCodes.codedStatus (a 0/1 column that says the same is
//     used in their place);
//   - ``missing``: what the reading lacks for this model, in words (no i: a
//     repairable model follows each system), or a unit column this fit can't
//     read; null when it can be fitted.
export function recurrentMappingFromReading(r, facts = {}, nRows = 0) {
  if (!r) return null;
  const { words, flipped, ...status } = codedStatus(r, facts, nRows);
  const mapping = {
    i: r.i || "", x: r.x || "", c: status.c, n: r.n || "", tl: r.tl || "", tr: r.tr || "", mode: r.e || "",
    ...(words ? { c_map: words } : flipped ? { c_invert: true } : {}),
    // No item column, every row one stream (one fleet, one system): the fit reads it as one system.
    ...(!r.i && r.one_stream ? { one_stream: true } : {}),
  };
  const unit = r.unit || guessUnit(mapping.x) || guessUnit(mapping.tr);
  const missing = missingFor("repairable", r) || unitColumnProblem(r);
  return { mapping, unit, status, missing };
}

// The mapping with the reading's covariates, for the covariate models.
export function recurrentWithCovariates(mapping, r) {
  const z = (r?.z || []).filter(Boolean);
  return z.length ? { ...mapping, z } : mapping;
}

// A dataset saved before readings, whose newest repairable model read its
// columns (savedRecurrentMapping): the guessed reading with that model's
// roles laid over it, and what its status values mean, so a refit starts where
// the last one did.
export function readingWithRecurrentMapping(r, kept, facts = {}, nRows = 0) {
  if (!r || !kept?.mapping) return r;
  const m = kept.mapping;
  const roles = { i: m.i, x: m.x, c: m.c, n: m.n, tl: m.tl, tr: m.tr, e: m.mode };
  const cols = new Set(Object.values(roles).filter(Boolean));
  const next = { ...r };
  for (const k of ROLES) if (next[k] && cols.has(next[k])) next[k] = "";
  Object.assign(next, Object.fromEntries(Object.entries(roles).map(([k, v]) => [k, v || ""])));
  next.c_invert = !!m.c_invert;
  next.c_map = m.c_map || null;
  next.one_stream = !m.i && !!m.one_stream;
  next.unit = kept.unit || r.unit || "";
  const out = withZ(next, r, facts, nRows);
  if (m.z?.length) {
    // That model's covariates are the Z; the reading's others are left out.
    const z = m.z.filter((c) => !cols.has(c));
    const dropped = out.z.filter((c) => !z.includes(c));
    out.not_used = [...(out.not_used || []).filter((c) => !z.includes(c)), ...dropped];
    out.z = z;
  }
  return out;
}

// A column named like the times between failures (gap, interval, between, TBF).
export const GAP_WORDS = /gap|interval|between|tbf|inter.?arrival|since.?(the.?)?(last|prev|one.before|failure.before)/i;

const cellOf = (row, k, col) => (Array.isArray(row) ? row[k] : row?.[col]);

// SWR-J04: does x look like the times between failures? Its name says so and,
// in row order, its values fall within a system (``i``; none: one stream).
// Read as failure times, gaps give a confident wrong answer. ``known``: the whole table's times are
// known not to run on (the dataset's same_items), so the name needn't say so.
export function looksLikeGaps(x, i, columns, rows, known = false) {
  if (!x || !(known || GAP_WORDS.test(String(x)))) return false;
  const cols = columns || [];
  const kx = cols.indexOf(x);
  const ki = i ? cols.indexOf(i) : -1;
  if (kx < 0) return false;
  const last = new Map();
  for (const row of rows || []) {
    const v = Number(cellOf(row, kx, x));
    const raw = cellOf(row, kx, x);
    if (raw == null || String(raw).trim() === "" || !Number.isFinite(v)) continue;
    const sys = ki >= 0 ? String(cellOf(row, ki, i) ?? "") : "";
    if (last.has(sys) && v < last.get(sys)) return true;
    last.set(sys, v);
  }
  return false;
}

// The gaps are the app's own, made from dates when the data was saved (datesToDays.js: "Days since the failure
// before"), so there's nothing to ask about them.
export const madeGaps = (x) => /\bsince the failure before( \(\d+\))?$/.test(String(x || ""));

// Those gaps added up: each time counts from the first failure on file, which is day 0 and not one of the rows.
export const fromFirstFailure = (x) => /\bsince the failure before( \(\d+\))? summed( \d+)?$/.test(String(x || ""));

// The rows with a column of the gaps summed within each system, in row order:
// { columns, rows, column } (``column``: the new column's name, "<x> summed",
// made unique). A blank gap stays blank and adds nothing.
export function withSummedGaps(columns, rows, x, i) {
  const cols = columns || [];
  const kx = cols.indexOf(x);
  const ki = i ? cols.indexOf(i) : -1;
  let column = `${x} summed`;
  for (let n = 2; cols.includes(column); n += 1) column = `${x} summed ${n}`;
  const total = new Map();
  const out = (rows || []).map((row) => {
    const cells = Array.isArray(row) ? [...row] : cols.map((c) => row?.[c]);
    const raw = cells[kx];
    const v = Number(raw);
    if (raw == null || String(raw).trim() === "" || !Number.isFinite(v)) return [...cells, ""];
    const sys = ki >= 0 ? String(cells[ki] ?? "") : "";
    const sum = (total.get(sys) || 0) + v;
    total.set(sys, sum);
    // Rounded to 12 significant figures, so 0.1 + 0.2 reads 0.3.
    return [...cells, roundSig(sum, 12)];
  });
  return { columns: [...cols, column], rows: out, column };
}

// SWR-J06 / SWR-J07: is the mapped data counts at inspections? A count column
// (n) and no status, start or end of record, with a 0 count (an inspection
// that found nothing, which only counts at inspections have) or a count
// column named like counts found per period.
const COUNT_WORDS = /since|per (week|day|month|period|interval|inspection|upload)|defects|crashes|found|failures|faults|misfires|count/i;
export function looksLikeCounts(mapping, facts = {}) {
  const m = mapping || {};
  if (!m.n || m.c || m.tr || m.tl || m.ws || m.we) return false;
  const f = facts?.[m.n] || {};
  const zeros = (f.lowRows?.zero ?? 0) > 0 || (f.nonpositive ?? 0) > 0;
  return zeros || COUNT_WORDS.test(String(m.n));
}

// The rows with the gaps summed (withSummedGaps) as CSV text, every cell as
// it was (quoted only where it holds a comma, quote or line break).
export function summedGapsCsv(columns, rows, x, i) {
  const out = withSummedGaps(columns, rows, x, i);
  const cell = (v) => {
    const t = String(v ?? "");
    return /[",\n\r]/.test(t) ? `"${t.replaceAll('"', '""')}"` : t;
  };
  const text = [out.columns, ...out.rows].map((r) => r.map(cell).join(",")).join("\n");
  return { text, column: out.column };
}

// The same as a File to upload as a new dataset: { file, column }.
export function summedGapsFile(columns, rows, x, i, name = "gaps summed.csv") {
  const { text, column } = summedGapsCsv(columns, rows, x, i);
  return { file: new File([text], name, { type: "text/csv" }), column };
}
