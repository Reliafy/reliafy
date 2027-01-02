// The logic behind the shared Horizon control (components/ui/Horizon.jsx), kept apart so it's
// tested without a browser. A horizon is {value, unit}: any positive number in a unit the caller
// offers ("30 days", "6 weeks", "2 years", "500 operating hours"). Presets are shortcuts only.
//
// Calendar units convert through the app's one convention (unitConvert.js: 24 hours a day, 7 days
// a week, 365.25 / 12 days a month, 365.25 days a year); any other unit (operating hours, cycles,
// a diagram's own unit) is the caller's to read.
import { formatCount, formatDecimals, singularUnit } from "./format.js";
import { normalizeUnit, unitFactor } from "./unitConvert.js";

// The calendar units a caller can offer, as {value, label}.
export const CALENDAR_UNITS = [
  { value: "hours", label: "hours" },
  { value: "days", label: "days" },
  { value: "weeks", label: "weeks" },
  { value: "months", label: "months" },
  { value: "years", label: "years" },
];

// A unit list as {value, label} (strings allowed).
export const unitOptions = (units = CALENDAR_UNITS) =>
  units.map((u) => (typeof u === "string" ? { value: u, label: u } : u));

// A horizon in another unit (6 weeks in days: 42), or null when the units don't convert
// (operating hours to days) or the horizon isn't a number.
export function convertHorizon(h, toUnit) {
  const v = Number(h?.value);
  if (!h || !Number.isFinite(v)) return null;
  if (normalizeUnit(h.unit) === normalizeUnit(toUnit)) return v;
  const f = unitFactor(h.unit, toUnit);
  return f == null ? null : v * f;
}

// A calendar horizon in days (null for a unit that isn't on the calendar).
export const horizonDays = (h) => convertHorizon(h, "days");

// Whole days for a server that takes a whole number of days (up to 366 on the due list):
// rounded up, so 1.5 weeks looks 11 days ahead, never fewer than asked.
export function wholeDays(h) {
  const d = horizonDays(h);
  return d == null ? null : Math.ceil(d - 1e-9);
}

// The words for a horizon: "30 days", "1 week", "2.5 years", "500 operating hours".
export function horizonText(h, units = null) {
  if (!h) return "";
  const v = Number(h.value);
  const label = unitOptions(units || CALENDAR_UNITS).find((u) => u.value === h.unit)?.label || h.unit || "";
  const n = Number.isInteger(v) ? formatCount(v) : formatDecimals(v, { max: 2 });
  return `${n} ${v === 1 ? singularUnit(label) : label}`.trim();
}

// Two horizons the same (a preset matching the value).
export const sameHorizon = (a, b) => !!a && !!b && Number(a.value) === Number(b.value) && a.unit === b.unit;

// What's wrong with a typed value, or null when it's a horizon the caller takes.
//   whole   only whole numbers (a server that counts whole days)
//   max     the longest horizon the caller takes, {value, unit}: a value past it is refused with
//           the limit in words, never clamped without a word
//   maxWhy  why there's a limit, after it ("the longest the due list looks ahead")
export function checkHorizon(text, unit, { whole = false, max = null, maxWhy = "", units = null } = {}) {
  const raw = String(text ?? "").trim().replace(/,/g, "");
  const unitWords = unitOptions(units || CALENDAR_UNITS).find((u) => u.value === unit)?.label || unit || "";
  if (raw === "") return `Enter how many ${unitWords}.`;
  const v = Number(raw);
  if (!Number.isFinite(v)) return "Enter a number, such as 30.";
  if (v <= 0) return "Enter a number above 0.";
  if (whole && !Number.isInteger(v)) return `Enter a whole number of ${unitWords}.`;
  if (max) {
    const limit = convertHorizon(max, unit);
    const asked = convertHorizon({ value: v, unit }, max.unit);
    if (asked != null && asked > Number(max.value) + 1e-9) {
      const inUnit = limit != null && unit !== max.unit ? ` (about ${horizonText({ value: Math.floor(limit * 10) / 10, unit }, units)})` : "";
      return `At most ${horizonText(max, units)}${inUnit}${maxWhy ? `: ${maxWhy}` : ""}.`;
    }
  }
  return null;
}

// The horizon a typed value makes, or null while it isn't one (checkHorizon says why).
export function typedHorizon(text, unit, opts = {}) {
  if (checkHorizon(text, unit, opts)) return null;
  return { value: Number(String(text).trim().replace(/,/g, "")), unit };
}

// A horizon from a remembered or linked value, or `fallback` when it isn't one the caller takes.
export function validHorizon(h, { units = CALENDAR_UNITS, fallback = null, ...opts } = {}) {
  if (!h || typeof h !== "object") return fallback;
  if (!unitOptions(units).some((u) => u.value === h.unit)) return fallback;
  return typedHorizon(String(h.value), h.unit, { ...opts, units }) || fallback;
}

// A per-viewer remembered horizon (localStorage; a convenience, so any failure is ignored).
export function rememberedHorizon(key, opts = {}, storage = globalThis.localStorage) {
  try {
    const raw = storage?.getItem(key);
    return validHorizon(raw ? JSON.parse(raw) : null, opts);
  } catch {
    return opts.fallback ?? null;
  }
}

export function rememberHorizon(key, h, storage = globalThis.localStorage) {
  try {
    if (h) storage?.setItem(key, JSON.stringify({ value: Number(h.value), unit: h.unit }));
    else storage?.removeItem(key);
  } catch {
    // Not remembered on this device; the control still works.
  }
}
