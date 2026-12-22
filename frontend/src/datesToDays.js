// New dataset, where the file has dates and no lengths of time (a CMMS list of failure dates): the
// days are worked out here, from another date on the row, from one start date, or from the failure
// before, and added as a column. The file's own columns are kept as they were. Pure: the dialog
// (components/DatesToDays.jsx) asks, and nothing is added until the button is pressed.
import { formatDay } from "./dates.js";
import { parseClockText, parseDayText } from "./dateFields.js";
import { readSheet } from "./datasetSplit.js";
import { looksLikeDate } from "./datasetGuess.js";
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

// The file's columns of dates: every value but the blanks reads as one. [{ name, order, first, last,
// blanks }] (first and last as ISO days; ``order`` as dayOrder).
export function dateColumns(text, noHeader = false) {
  if (!text) return [];
  const { header, rows } = readSheet(text, noHeader);
  return header.flatMap((name, k) => {
    const cells = rows.map((r) => val(r[k]));
    const given = cells.filter(Boolean);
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

// The file with the days added.
//   date    the column of dates the days run to
//   from    { kind: "column", column } | { kind: "start", day } (ISO) | { kind: "previous", item } (item: "" for all one)
//   end     ISO day the record ran on to after the last failure (one start date only), or ""
//   until   ISO day: a row with no ``date`` has run to here (from a column only), with a status column added
//   order   "mdy" for month first
// Returns { text, column, status, n, running, left, recordEnd, problem }: ``left`` rows had nothing to count from
// and are left out; ``problem`` (with no text) says why it can't be done.
export function addDays(text, { date, from, until = "", end = "", order = "dmy", noHeader = false }) {
  const sheet = readSheet(text, noHeader);
  const at = sheet.header.indexOf(date);
  const col = (name) => sheet.header.indexOf(name);
  const day = (r, k) => dayNumber(r[k], order);
  const free = (name) => { let out = name; for (let k = 2; col(out) >= 0; k += 1) out = `${name} (${k})`; return out; };
  if (at < 0) return { problem: "Pick the column of dates." };
  const today = until ? dayNumber(until) : null;
  let recordEnd = null;
  let rows = sheet.rows.map((r) => ({ r, d: day(r, at) }));
  let name;
  let left = 0;
  if (from.kind === "column") {
    const k = col(from.column);
    if (k < 0) return { problem: "Pick the column the days run from." };
    name = `Days from ${from.column} to ${date}`;
    const all = rows.length;
    rows = rows.map((x) => ({ ...x, s: day(x.r, k), running: x.d == null }))
      .filter((x) => x.s != null && (x.d != null || today != null));
    left = all - rows.length;
    rows.forEach((x) => { x.days = (x.d ?? today) - x.s; });
    const back = rows.find((x) => x.days < 0);
    if (back) {
      return { problem: `“${val(back.r[back.running ? k : at])}” is before the date it's counted ${back.running ? `to (${formatDay(until)})` : `from (“${val(back.r[k])}”)`}. `
        + "Check those dates, or swap the two columns." };
    }
  } else {
    const dated = rows.filter((x) => x.d != null).sort((a, b) => a.d - b.d); // in date order, as a record runs
    left = rows.length - dated.length;
    rows = dated;
    if (!rows.length) return { problem: `“${date}” has no dates.` };
    if (from.kind === "start") {
      const s = dayNumber(from.day);
      if (s == null) return { problem: "Give the start date." };
      if (rows[0].d < s) return { problem: `The first date, ${formatDay(isoOf(rows[0].d))}, is before the start date.` };
      const stop = end ? dayNumber(end) : null;
      const last = rows[rows.length - 1].d;
      if (stop != null && stop < Math.floor(last)) return { problem: `The last date, ${formatDay(isoOf(last))}, is after the end of the record.` };
      if (stop != null) recordEnd = Math.max(stop, last) - s;
      name = `Days since ${formatDay(from.day)}`;
      rows.forEach((x) => { x.days = x.d - s; });
    } else {
      const k = from.item ? col(from.item) : -1;
      const last = new Map();
      name = "Days since the failure before";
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
  const status = from.kind === "column" && running > 0 ? free("Status from dates") : null;
  const width = sheet.header.length;
  const out = rows.map((x) => [...Array.from({ length: width }, (_, i) => x.r[i] ?? ""), String(tidy(x.days)),
    ...(status ? [x.running ? "running" : "failed"] : [])]);
  return { text: writeCsv([...sheet.header, column, ...(status ? [status] : [])], out), column, status, n: rows.length, running, left, recordEnd, problem: null };
}
// Whole days as they are; with clock times, to a thousandth of a day.
const tidy = (v) => Math.round(v * 1000) / 1000;
