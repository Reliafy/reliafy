// New dataset, failures heaped on a few whole ages (REL-03: 158 returns at ages 1 to 6 months). A count
// "in month 3" is a failure somewhere between 2 and 3 months, but an age of 3 is read as exactly 3: the
// same returns forecast 747 instead of 454. The dialog (components/WholeAges.jsx) says what it sees and
// asks what a whole age means; the failures are then read as ranges, from two added columns. Pure:
// nothing changes until the button is pressed.
import { readSheet } from "./datasetSplit.js";
import { writeCsv } from "./readingChecks.js";
import { statusMeaning } from "./lifeData.js";

// The units people count in whole steps of: a failure at 412 hours was read off a meter, one at 3 months wasn't.
const STEPS = { weeks: "week", months: "month", quarters: "quarter", years: "year" };
const MIN_FAILURES = 10; // fewer: a handful of whole ages says nothing
const MIN_PER_AGE = 3; // failures at each age, on average
const num = (v) => (String(v ?? "").trim() === "" ? NaN : Number(v));

function failedRows({ header, rows }, reading) {
  const at = (name) => (name ? header.indexOf(name) : -1);
  const x = at(reading.x), c = at(reading.c), n = at(reading.n);
  return rows.map((r) => ({
    r, age: num(r[x]), count: n < 0 ? 1 : num(r[n]) || 0,
    failed: c < 0 ? true : statusMeaning(r[c], reading) === 0,
    known: c < 0 || [0, 1].includes(statusMeaning(r[c], reading)),
  }));
}

// What the file holds: { step ("month"), failures, ages, first, last, zero } when its failures sit at a few
// whole ages, else null. ``reading``: one time per row, no ranges, readings, late entry or failure modes.
export function wholeAges(text, reading, noHeader = false) {
  const step = STEPS[String(reading?.unit || "").toLowerCase()];
  if (!text || !step || !reading.x || ["xl", "xr", "tl", "tr", "m", "e", "x2", "u"].some((k) => reading[k]) || reading.one_stream) return null;
  if (!reading.c && !reading.all_failed) return null;
  const rows = failedRows(readSheet(text, noHeader), reading);
  if (rows.some((k) => !k.known || !Number.isFinite(k.age) || k.age < 0)) return null;
  const failed = rows.filter((k) => k.failed);
  const failures = failed.reduce((s, k) => s + k.count, 0);
  if (failures < MIN_FAILURES || failed.some((k) => !Number.isInteger(k.age))) return null;
  const ages = [...new Set(failed.map((k) => k.age))].sort((a, b) => a - b);
  if (ages.length < 2 || failures < MIN_PER_AGE * ages.length) return null;
  return { step, failures, ages: ages.length, first: ages[0], last: ages[ages.length - 1], zero: ages[0] === 0 };
}

// What an age can mean, said on one of the file's own: [{ value, label }]. "during" isn't offered when a
// failure is at 0 (there is no month before the first).
export function ageMeanings(found) {
  const a = Math.min(Math.max(found.first, 3), found.last);
  const s = found.step;
  return [
    { value: "exact", label: `Exactly ${a} ${s}${a === 1 ? "" : "s"}` },
    ...(found.zero ? [] : [{ value: "during", label: `During ${s} ${a}: between ${a - 1} and ${a} ${s}s` }]),
    { value: "full", label: `${a} full ${s}${a === 1 ? "" : "s"}: between ${a} and ${a + 1} ${s}s` },
  ];
}

// The file with each failure as a range: two columns added, from and to; a unit still running has its age
// in the first and a blank in the second. { text, xl, xr, n (failures read as ranges) }
export function readAsRanges(text, reading, meaning, noHeader = false) {
  const sheet = readSheet(text, noHeader);
  const free = (name) => { let out = name; for (let k = 2; sheet.header.includes(out); k += 1) out = `${name} (${k})`; return out; };
  const xl = free(`${reading.x} from`), xr = free(`${reading.x} to`);
  const down = meaning === "during" ? 1 : 0;
  let n = 0;
  const rows = failedRows(sheet, reading).map((k) => {
    if (!k.failed) return [...k.r, String(k.age), ""];
    n += k.count;
    return [...k.r, String(k.age - down), String(k.age - down + 1)];
  });
  return { text: writeCsv([...sheet.header, xl, xr], rows), xl, xr, n };
}

export const sayAges = (f) => `${f.failures} failures at ${f.ages} whole ages, ${f.first} to ${f.last} ${f.step}s`;
