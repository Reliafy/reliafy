// A life answer in a friendlier calendar unit as well as the model's own
// ("9,730 days (≈ 26.6 years)"). The model's unit stays the primary value:
// inputs, parameters, plots, exports and the API all keep it; this only adds
// a second reading beside answer lines. It uses the app's one calendar
// convention (backend/services/strategy_calendar.py): 24 hours a day, 7 days a
// week, 365.25 / 12 days a month and 365.25 days a year, running all the time.
// Pure functions plus a guarded localStorage memo, so `node --test` covers them.
import { formatNumber, formatWithUnit } from "./format.js";

// Days in one of each calendar unit, smallest first.
const DAYS = { hours: 1 / 24, days: 1, weeks: 7, months: 365.25 / 12, years: 365.25 };
export const FRIENDLY_UNITS = Object.keys(DAYS);

// The spellings of each calendar unit a model's unit might use (backend/units.py
// UNIT_ALIASES, the calendar ones only). "Operating hours", cycles, km, a blank
// or a typed unit are not calendar time, so they get no friendly unit.
const ALIASES = {
  h: "hours", hr: "hours", hrs: "hours", hour: "hours", hours: "hours",
  d: "days", day: "days", days: "days",
  wk: "weeks", wks: "weeks", week: "weeks", weeks: "weeks",
  mo: "months", mon: "months", mth: "months", mths: "months", month: "months", months: "months",
  y: "years", yr: "years", yrs: "years", year: "years", years: "years",
};

export const FRIENDLY_CONVENTION =
  "A day is 24 hours, a month 365.25 / 12 days and a year 365.25 days, running all the time.";

// The model's unit as one of FRIENDLY_UNITS, or null when it isn't calendar time.
export function calendarUnit(unit) {
  const key = String(unit ?? "").trim().toLowerCase().replace(/\.$/, "");
  return ALIASES[key] || null;
}

// A time in the model's unit, in another calendar unit (null if either isn't one).
export function convertTime(value, from, to) {
  const f = calendarUnit(from);
  const t = calendarUnit(to);
  const n = Number(value);
  if (!f || !t || value == null || value === "" || !Number.isFinite(n)) return null;
  return (n * DAYS[f]) / DAYS[t];
}

// The default friendly unit for a headline value: the largest calendar unit in
// which it is at least 1 (9,730 days → years; 36 hours → days), else hours.
export function defaultFriendlyUnit(value, unit) {
  if (!calendarUnit(unit)) return null;
  for (const u of [...FRIENDLY_UNITS].reverse()) {
    const v = convertTime(value, unit, u);
    if (v != null && Math.abs(v) >= 1) return u;
  }
  return "hours";
}

// The unit to show beside the model's: the viewer's choice when it is one,
// else the default for the headline; null when the model's unit isn't
// calendar time.
export function pickFriendlyUnit(chosen, headline, unit) {
  if (!calendarUnit(unit)) return null;
  return calendarUnit(chosen) || defaultFriendlyUnit(headline, unit);
}

// A use in the model's unit as calendar time in ``to``, at a duty of ``perYear``
// (model units used a calendar year: 2,000 h at 6,000 h a year is a third of a
// year). Without a duty it is convertTime: running all the time.
export function calendarTime(value, unit, to, perYear) {
  const duty = Number(perYear);
  if (perYear == null || perYear === "" || !Number.isFinite(duty) || duty <= 0) {
    return convertTime(value, unit, to);
  }
  const t = calendarUnit(to);
  const n = Number(value);
  if (!t || !calendarUnit(unit) || value == null || value === "" || !Number.isFinite(n)) return null;
  return ((n / duty) * DAYS.years) / DAYS[t];
}

// "≈ 26.6 years" for a value in the model's unit, or "" when there's nothing
// to add (not calendar time, the same unit, or no number). ``perYear``: the
// duty typed with the answer (model units a year), else running all the time.
export function friendlyText(value, unit, friendly, opts, perYear) {
  const f = calendarUnit(friendly);
  if (!f || !calendarUnit(unit) || calendarUnit(unit) === f) return "";
  const v = calendarTime(value, unit, f, perYear);
  return v == null ? "" : `≈ ${formatWithUnit(v, f, opts)}`;
}

// "≈ 21.9–32.9 years" for a range in the model's unit, or "".
export function friendlyRange(lower, upper, unit, friendly, opts, perYear) {
  const f = calendarUnit(friendly);
  if (!f || !calendarUnit(unit) || calendarUnit(unit) === f) return "";
  const lo = calendarTime(lower, unit, f, perYear);
  const hi = calendarTime(upper, unit, f, perYear);
  return lo == null || hi == null ? "" : `≈ ${formatNumber(lo, opts)}–${formatWithUnit(hi, f, opts)}`;
}

// The basis of a calendar reading, said beside it: "at 6,000 hours a year" for
// a typed duty, else "if it runs all the time": an assumption, never the plain answer.
export function dutyBasis(perYear, unitWords) {
  const duty = Number(perYear);
  if (perYear == null || perYear === "" || !Number.isFinite(duty) || duty <= 0) return "if it runs all the time";
  return `at ${formatWithUnit(duty, unitWords)} a year`;
}

// The viewer's chosen friendly unit, remembered per browser (a convenience:
// without storage the default applies).
const KEY = "reliafy.friendlyTimeUnit";

export function loadFriendlyUnit() {
  try {
    return calendarUnit(window.localStorage.getItem(KEY));
  } catch {
    return null;
  }
}

export function saveFriendlyUnit(unit) {
  try {
    window.localStorage.setItem(KEY, calendarUnit(unit) || "");
  } catch {
    /* no storage: the choice lasts this page only */
  }
}
