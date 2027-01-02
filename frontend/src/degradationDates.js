// Calendar dates beside a degradation model's times, when every item's time counts from the same day (a plant
// started in 2012, read at 4, 8 and 12 years). The day is kept with the model (its ``time_zero``); the time
// asked about is kept in this browser. Pure but for the guarded localStorage memo, so `node --test` covers it.
import { calendarUnit, convertTime } from "./friendlyTime.js";
import { formatDay, formatMonth } from "./dates.js";

const DAY = 86400000;
const ISO_DAY = /^\d{4}-\d{2}-\d{2}$/;

// Whether times in this unit can be dates.
export const datable = (unit) => !!calendarUnit(unit);

// The day a time falls on, and the time a day is at; null without a day to count from.
export function dayAt(time, start, unit) {
  const days = convertTime(time, unit, "days");
  if (days == null || !ISO_DAY.test(start || "")) return null;
  const at = new Date(Date.parse(`${start}T00:00:00Z`) + Math.round(days) * DAY);
  const year = at.getUTCFullYear();
  return year >= 1 && year <= 9999 ? at.toISOString().slice(0, 10) : null;
}
export function timeAt(day, start, unit) {
  if (!ISO_DAY.test(day || "") || !ISO_DAY.test(start || "")) return null;
  return convertTime((Date.parse(`${day}T00:00:00Z`) - Date.parse(`${start}T00:00:00Z`)) / DAY, "days", unit);
}

// The day a time falls on, as shown: "Jul 2029" for a model in months or years, "3 Jul 2029" in a shorter unit.
export function dateText(time, start, unit) {
  const day = dayAt(time, start, unit);
  if (!day) return "";
  return ["months", "years"].includes(calendarUnit(unit)) ? formatMonth(day, { utc: true }) : formatDay(day);
}

// A chart's time axis from ``lo`` to ``hi`` marked in calendar years: { tickvals, ticktext }, or null without a
// day to count from or when the span holds fewer than two new years.
export function yearTicks(lo, hi, start, unit, most = 9) {
  const [a, b] = [dayAt(lo, start, unit), dayAt(hi, start, unit)];
  if (!a || !b) return null;
  const [first, last] = [Number(a.slice(0, 4)) + (a.endsWith("-01-01") ? 0 : 1), Number(b.slice(0, 4))];
  if (last - first < 1) return null;
  const step = [1, 2, 5, 10, 20, 50, 100, 200, 500].find((s) => (last - first) / s <= most - 1) || 1000;
  const years = [];
  for (let y = Math.ceil(first / step) * step; y <= last; y += step) years.push(y);
  return { tickvals: years.map((y) => timeAt(`${String(y).padStart(4, "0")}-01-01`, start, unit)), ticktext: years.map(String) };
}

// The time asked about for a model, kept in this browser: { day } where it has a day to count from, else { time }.
const KEY = "reliafy.degradationBy";
const KEPT = 50;
export function keptBy(modelId) {
  try { return JSON.parse(localStorage.getItem(KEY) || "{}")[modelId] || {}; } catch { return {}; }
}
export function keepBy(modelId, value) {
  try {
    const { [modelId]: _, ...rest } = JSON.parse(localStorage.getItem(KEY) || "{}");
    localStorage.setItem(KEY, JSON.stringify(Object.fromEntries([...Object.entries(rest).slice(1 - KEPT), [modelId, value]])));
  } catch { /* private window or full storage: it's asked again next time */ }
}
