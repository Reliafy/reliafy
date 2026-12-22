// A repairable fit counts its times from a start, and people know when a record ended as a date
// (NEW-J18: "I have dates, not days"). When the data keeps its dates beside the days counted from
// them, the day the count started is found here, so the end can be given as a date.
import { dayNumber, dayOrder } from "./datesToDays.js";
import { looksLikeDate } from "./datasetGuess.js";

const val = (v) => String(v ?? "").trim();
const isDays = (unit) => /^days?$/i.test(val(unit));

// The day (since 1970) the times count from, or null: some column of dates runs exactly alongside
// `x` in every row shown. `columns`, `rows`: a dataset's detail (its first rows).
export function countStart(columns, rows, x, unit) {
  const at = (columns || []).indexOf(x);
  if (at < 0 || !isDays(unit) || (rows || []).length < 2) return null;
  for (let k = 0; k < columns.length; k += 1) {
    const cells = rows.map((r) => val(r[k]));
    if (k === at || !cells.every((c) => c && looksLikeDate(c))) continue;
    const order = dayOrder(cells) || "dmy";
    const starts = rows.map((r, i) => {
      const [day, time] = [dayNumber(cells[i], order), Number(val(r[at]) === "" ? NaN : r[at])];
      return day == null || !Number.isFinite(time) ? NaN : day - time;
    });
    if (starts.every((s) => Math.abs(s - starts[0]) < 0.01)) return starts[0];
  }
  return null;
}

// A time counted from `start` as an ISO day ("" when it isn't one), and a day as a time.
export function dayOfTime(time, start) {
  const n = Number(val(time) === "" ? NaN : time);
  return start == null || !Number.isFinite(n) ? "" : new Date(Math.floor(start + n + 1e-6) * 86400000).toISOString().slice(0, 10);
}
export function timeOfDay(iso, start) {
  const day = dayNumber(iso);
  return start == null || day == null ? "" : String(Math.round((day - start) * 1e4) / 1e4);
}
