// New dataset, where the file has dates and no lengths of time (a CMMS list of failure dates): the
// days are worked out here, from another date on the row, from one start date, or from the failure
// before, and added as a column. The file's own columns are kept as they were. Pure: the dialog
// (components/DatesToDays.jsx) asks, and nothing is added until the button is pressed.
import { formatDay } from "./dates.js";
import { parseClockText, parseDayText } from "./dateFields.js";
import { readSheet } from "./datasetSplit.js";
import { looksLikeDate, looksLikeYear, namedYear } from "./datasetGuess.js";
import { writeCsv } from "./readingChecks.js";

const DAY = 86400000;
const SLASHED = /^(\d{1,2})[/.-](\d{1,2})[/.-](\d{2,4})(.*)$/;
const NAMED = /^(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.? (\d{1,2}),? (\d{4})$/i;
const val = (v) => String(v ?? "").trim();

// Which way round a column's "03/04/2024" are: "dmy" or "mdy" when a day past 12 settles it, null
// when every one reads both ways, and "" when none is written that way.
export function dayOrder(cells) {
  const parts = (cells || []).map((c) => SLASHED.exec(val(c))).filter(Boolean);
  if (!parts.length) return "";
  if (parts.some((m) => Number(m[1]) > 12)) return "dmy";
  return parts.some((m) => Number(m[2]) > 12) ? "mdy" : null;
}

// A cell as days since 1970 (a clock time as part of a day), or null. ``order``: "mdy" for month first.
export function dayNumber(cell, order = "dmy") {
  let t = val(cell);
  if (!t) return null;
  const clock = /^(.*?\d)[ T]+(\d{1,2}:\d{2})(?::\d{2}(?:\.\d+)?)?\s*(am|pm)?Z?$/i.exec(t);
  let part = 0;
  if (clock) {
    const at = parseClockText(`${clock[2]}${clock[3] || ""}`);
    if (!at) return null;
    part = (Number(at.slice(0, 2)) * 60 + Number(at.slice(3))) / 1440;
    t = clock[1];
  }
  const named = NAMED.exec(t);
  if (named) t = `${named[2]} ${named[1]} ${named[3]}`;
  const slashed = SLASHED.exec(t);
  if (slashed && order === "mdy") t = `${slashed[2]}/${slashed[1]}/${slashed[3]}`;
  const iso = parseDayText(t.replace(/^(\d{4})[/.-](\d{1,2})[/.-](\d{1,2})$/, (_, y, mo, d) => `${y}-${mo.padStart(2, "0")}-${d.padStart(2, "0")}`), { loose: true });
  const ms = iso ? Date.parse(`${iso}T00:00:00Z`) : NaN;
  return Number.isNaN(ms) ? null : ms / DAY + part;
}
const isoOf = (n) => new Date(Math.floor(n) * DAY).toISOString().slice(0, 10);

// A cell as a calendar year, or null.
const yearNumber = (cell) => (looksLikeYear(cell) ? Math.round(Number(val(cell))) : null);

// The file's columns of dates: every value but the blanks reads as one. [{ name, order, first, last,
// blanks }] (first and last as ISO days; ``order`` as dayOrder). A column of calendar years ("install_year")
// is one too, with ``years`` and its first and last as years: the ages are then counted in years. ``atFirst``:
// how many of its rows give the first year, of how many.
export function dateColumns(text, noHeader = false) {
  if (!text) return [];
  const { header, rows } = readSheet(text, noHeader);
  return header.flatMap((name, k) => {
    const cells = rows.map((r) => val(r[k]));
    const given = cells.filter(Boolean);
    if (given.length && namedYear(name) && given.every(looksLikeYear)) {
      const all = given.map(yearNumber);
      const first = Math.min(...all);
      return [{ name, years: true, order: "", first: String(first), atFirst: { n: all.filter((y) => y === first).length, of: all.length }, last: String(Math.max(...all)), blanks: cells.length - given.length }];
    }
    if (!given.length || !given.every(looksLikeDate)) return [];
    const order = dayOrder(given);
    const days = given.map((c) => dayNumber(c, order || "dmy"));
    if (days.some((d) => d == null)) return [];
    return [{ name, order, first: isoOf(Math.min(...days)), last: isoOf(Math.max(...days)), blanks: cells.length - given.length }];
  });
}

// The column that says which unit a row is about, and whether it's all one: { column, one } or null.
// ``column`` repeats down the file (a tag on many rows); a column of ids, each once, isn't it.
export function repeatedItem(text, column, noHeader = false) {
  if (!text || !column) return null;
  const { header, rows } = readSheet(text, noHeader);
  const k = header.indexOf(column);
  if (k < 0) return null;
  const items = rows.map((r) => val(r[k])).filter(Boolean);
  const kinds = new Set(items);
  if (items.length < 2 || kinds.size === items.length) return null;
  return { column, one: kinds.size === 1 ? items[0] : null };
}

// How many units went in before the first date in ``date`` (the first removal, say): { n, of, first } with
// ``first`` an ISO day, or null. Those that also came out before then may not be in the file (late entry).
export function inBefore(text, { date, column, order = "dmy", noHeader = false }) {
  if (!text) return null;
  const { header, rows } = readSheet(text, noHeader);
  const days = (name) => rows.map((r) => dayNumber(r[header.indexOf(name)], order)).filter((d) => d != null);
  const [ends, starts] = [days(date), days(column)];
  if (!ends.length || !starts.length) return null;
  const first = Math.min(...ends);
  return { n: starts.filter((d) => d < first).length, of: starts.length, first: isoOf(first) };
}

// The file with the days added.
//   date    the column of dates the days run to
//   from    { kind: "column", column } | { kind: "start", day } (ISO) | { kind: "previous", item } (item: "" for all one)
//   end     ISO day the record ran on to after the last failure (one start date only), or ""
//   record  ISO day the record starts on (from a column only), or "": each unit's age that day is added as the column
//           "Observed from (days)", 0 for one that went in later, so its days before the record aren't counted as watched
//   until   ISO day: a row with no ``date`` has run to here (from a column only), with a status column added
//   order   "mdy" for month first
//   years   the columns hold calendar years, and so do ``day``, ``end`` and ``until``: the ages come out in years. One
//           that came and went in the same year counts half a year (``half``, how many): 0 would say it never ran
// Returns { text, column, status, observed, n, running, left, half, recordEnd, problem }: ``left`` rows had nothing to count from
// and are left out; ``problem`` (with no text) says why it can't be done.
export function addDays(text, { date, from, until = "", end = "", record = "", order = "dmy", noHeader = false, years = false }) {
  const sheet = readSheet(text, noHeader);
  const at = sheet.header.indexOf(date);
  const col = (name) => sheet.header.indexOf(name);
  const read = years ? yearNumber : (cell, o) => dayNumber(cell, o);
  const day = (r, k) => read(r[k], order);
  const say = years ? String : (n) => formatDay(typeof n === "string" ? n : isoOf(n));
  const What = years ? "Years" : "Days";
  const free = (name) => { let out = name; for (let k = 2; col(out) >= 0; k += 1) out = `${name} (${k})`; return out; };
  if (at < 0) return { problem: `Pick the column of ${years ? "years" : "dates"}.` };
  const today = until ? read(until) : null;
  const watched = record && from.kind === "column" && !years ? read(record) : null;
  let recordEnd = null;
  let rows = sheet.rows.map((r) => ({ r, d: day(r, at) }));
  let name;
  let left = 0;
  let half = 0;
  if (from.kind === "column") {
    const k = col(from.column);
    if (k < 0) return { problem: `Pick the column the ${What.toLowerCase()} run from.` };
    name = `${What} from ${from.column} to ${date}`;
    const all = rows.length;
    rows = rows.map((x) => ({ ...x, s: day(x.r, k), running: x.d == null }))
      .filter((x) => x.s != null && (x.d != null || today != null));
    left = all - rows.length;
    rows.forEach((x) => { x.days = (x.d ?? today) - x.s; });
    if (years) rows.filter((x) => x.days === 0).forEach((x) => { x.days = 0.5; half += 1; });
    const back = rows.find((x) => x.days < 0);
    if (back) {
      return { problem: `“${val(back.r[back.running ? k : at])}” is before the date it's counted ${back.running ? `to (${say(until)})` : `from (“${val(back.r[k])}”)`}. `
        + `Check those ${years ? "years" : "dates"}, or swap the two columns.` };
    }
    const early = watched == null ? null : rows.find((x) => (x.d ?? today) <= watched);
    if (early) {
      return { problem: `The record can't start on ${say(record)}: ${early.running ? `a unit is still running on ${say(until)}` : `“${date}” has ${say(early.d)}`}. `
        + "Give a day before the first one in the file." };
    }
  } else {
    const dated = rows.filter((x) => x.d != null).sort((a, b) => a.d - b.d); // in date order, as a record runs
    left = rows.length - dated.length;
    rows = dated;
    if (!rows.length) return { problem: `“${date}” has no ${years ? "years" : "dates"}.` };
    if (from.kind === "start") {
      const s = read(from.day);
      const one = years ? "year" : "date";
      if (s == null) return { problem: `Give the start ${one}.` };
      if (rows[0].d < s) return { problem: `The first ${one}, ${say(rows[0].d)}, is before the start ${one}.` };
      const stop = end ? read(end) : null;
      const last = rows[rows.length - 1].d;
      if (stop != null && stop < Math.floor(last)) return { problem: `The last ${one}, ${say(last)}, is after the end of the record.` };
      if (stop != null) recordEnd = Math.max(stop, last) - s;
      name = `${What} since ${say(from.day)}`;
      rows.forEach((x) => { x.days = x.d - s; });
    } else {
      const k = from.item ? col(from.item) : -1;
      const last = new Map();
      name = `${What} since the failure before`;
      rows.forEach((x) => {
        const who = k < 0 ? "" : val(x.r[k]);
        x.days = last.has(who) ? x.d - last.get(who) : null;
        last.set(who, x.d);
      });
      left += rows.filter((x) => x.days == null).length;
      rows = rows.filter((x) => x.days != null);
    }
  }
  if (!rows.length) return { problem: "No row has both dates to count between." };
  const running = rows.filter((x) => x.running).length;
  const column = free(name);
  const status = from.kind === "column" && running > 0 ? free(`Status from ${years ? "years" : "dates"}`) : null;
  const observed = watched == null ? null : free("Observed from (days)");
  const width = sheet.header.length;
  const out = rows.map((x) => [...Array.from({ length: width }, (_, i) => x.r[i] ?? ""), String(tidy(x.days)),
    ...(status ? [x.running ? "running" : "failed"] : []), ...(observed ? [String(tidy(Math.max(0, watched - x.s)))] : [])]);
  const late = observed ? rows.filter((x) => x.s < watched).length : 0;
  return { text: writeCsv([...sheet.header, column, ...(status ? [status] : []), ...(observed ? [observed] : [])], out),
    column, status, observed, late, n: rows.length, running, left, half, recordEnd, problem: null };
}
// Whole days as they are; with clock times, to a thousandth of a day.
const tidy = (v) => Math.round(v * 1000) / 1000;
