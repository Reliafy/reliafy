// Replacement over a shutdown calendar (Strategy › Replacement): the form's
// logic, kept out of the component so it can be tested. The server turns the
// dates into model time with "today = 0"; the form sends dates as given.

import * as dates from "./dates.js";
import { csvNumber, toCsv } from "./csv.js";

import { formatPercentDecimals } from "./format.js";
export const TIME_UNITS = ["Hours", "Days", "Weeks", "Months", "Years"];
export const EVERY_UNITS = ["days", "weeks", "months", "years"];

export const METHODS = [
  { value: "dp", label: "Exact, on a fine time grid", hint: "Free. Works for any calendar." },
  { value: "integration", label: "Exact, in continuous time", hint: "Free. Only with no replacement between shuts." },
  { value: "sampling", label: "Sampled", pro: true, hint: "For calendars whose pattern takes very long to repeat." },
];

const ALIASES = {
  h: "Hours", hr: "Hours", hrs: "Hours", hour: "Hours", hours: "Hours",
  d: "Days", day: "Days", days: "Days",
  wk: "Weeks", wks: "Weeks", week: "Weeks", weeks: "Weeks",
  mo: "Months", mon: "Months", mth: "Months", mths: "Months", month: "Months", months: "Months",
  y: "Years", yr: "Years", yrs: "Years", year: "Years", years: "Years",
};

// A model's unit as one of TIME_UNITS, or "" when it isn't a unit of time
// (cycles, km) or is blank.
export function timeUnit(unit) {
  const key = String(unit || "").trim().toLowerCase().replace(/\.$/, "");
  return ALIASES[key] || "";
}

// How the shut dates become model time, said before Calculate. A model in hours is taken to run all day: that is
// wrong for a unit that runs part of the year, so it says how to give the life of one.
export function calendarClock(unit, onPosition = false) {
  if (timeUnit(unit) !== "Hours") {
    return "Dates become model time at 24 hours, 7 days, an average month (365.25/12 days) or 365.25 days per unit.";
  }
  if (onPosition) return "Dates become hours at this position's duty (24 hours a day where it has none).";
  return "Dates become hours at 24 a day (8,766 a year). For a unit that runs fewer, give its life in years: Type "
    + "parameters, with the life in hours divided by its hours a year, and Years as the model time unit.";
}

const pad = (n) => String(n).padStart(2, "0");

// Today in the viewer's own time zone, as YYYY-MM-DD.
export function localToday(now = new Date()) {
  return `${now.getFullYear()}-${pad(now.getMonth() + 1)}-${pad(now.getDate())}`;
}

// "2027-03-17" → "17 Mar 2027" (read as a calendar date: no time zone shift).
export function formatDate(iso) {
  if (!iso) return "—";
  return dates.formatDate(new Date(`${iso}T00:00:00Z`), { utc: true }) || String(iso);
}

// Dates typed in a box: one per line or comma-separated, each YYYY-MM-DD.
export function parseDates(text) {
  const parts = String(text || "").split(/[\s,;]+/).map((s) => s.trim()).filter(Boolean);
  const bad = parts.filter((p) => !/^\d{4}-\d{2}-\d{2}$/.test(p) || Number.isNaN(new Date(`${p}T00:00:00Z`).getTime()));
  return { dates: parts.filter((p) => !bad.includes(p)), bad };
}

export function newShut(today, i = 0) {
  return i === 0
    ? { name: "Annual shutdown", cost: "", how: "every", every: "12", everyUnit: "months", start: today, dates: "" }
    : { name: `Shut ${i + 1}`, cost: "", how: "every", every: "3", everyUnit: "months", start: today, dates: "" };
}

const num = (v) => (v === "" || v == null ? null : Number(v));

// The request body from the form, or { error } saying what's missing.
export function buildRequest({ model, unit, today, shuts, failureCost, anytimeCost, maxAge, method }) {
  if (!model || !model.distribution_id) return { error: "Choose a non-repairable model." };
  if (model.kind === "regression") return { error: "Pick a plain distribution: regression models aren't supported here." };
  if (!timeUnit(unit)) return { error: "Choose the model's time unit: the shut dates are turned into model time with it." };
  if (num(failureCost) == null || !(Number(failureCost) > 0)) return { error: "Enter what a failure costs." };
  const opportunities = [];
  for (const [i, s] of shuts.entries()) {
    const name = String(s.name || "").trim() || `Shut ${i + 1}`;
    if (s.cost === "" || s.cost == null || !(Number(s.cost) >= 0)) return { error: `Enter what replacing at “${name}” costs.` };
    if (s.how === "dates") {
      const { dates, bad } = parseDates(s.dates);
      if (bad.length) return { error: `“${name}”: ${bad[0]} isn't a date (use YYYY-MM-DD).` };
      if (!dates.length) return { error: `“${name}”: list its dates.` };
      opportunities.push({ name, cost: Number(s.cost), dates });
    } else {
      if (!(Number(s.every) > 0)) return { error: `“${name}”: say how often it comes.` };
      opportunities.push({ name, cost: Number(s.cost), every: Number(s.every), every_unit: s.everyUnit || "days",
                           start: s.start || today });
    }
  }
  if (!opportunities.length && num(anytimeCost) == null) {
    return { error: "Add a shut, or a cost for replacing between shuts." };
  }
  return {
    body: {
      distribution_id: model.distribution_id,
      params: model.params,
      extras: model.extras || null,
      unit: timeUnit(unit),
      today,
      opportunities,
      failure_cost: Number(failureCost),
      anytime_cost: num(anytimeCost),
      max_age: num(maxAge),
      method: method || "dp",
    },
  };
}

// The schedule rows shown by default: the shuts the rule uses (``used``, the
// kinds whose rule line says they replace) or where a replacement is likely
// (chance ≥ 0.1%); all of them when none is, or when asked.
export function visibleSchedule(rows, showAll = false, used = []) {
  const list = rows || [];
  if (showAll) return list;
  const likely = list.filter((r) => (r.chance || 0) >= 1e-3 || used.includes(r.kind));
  return likely.length ? likely : list;
}

// "+23%" for how much dearer a rule is than the best.
export function dearer(fraction) {
  if (fraction == null || !Number.isFinite(fraction)) return "—";
  if (Math.abs(fraction) < 0.0005) return "the same";
  const p = fraction * 100;
  return Math.abs(p) >= 10 ? `${p > 0 ? "+" : ""}${Math.round(p)}%` : formatPercentDecimals(fraction, { decimals: 1, signed: p > 0 });
}

// The calendar answer as CSV: the rule and its cost a year, what simpler
// rules cost, then every shut in the plan by date (threshold age and chance).
export function calendarCsv(result) {
  const r = result || {};
  const n = csvNumber;
  const unit = String(r.unit || "").toLowerCase();
  const rows = [
    ["today", r.today ?? ""], ["model_time_unit", r.unit ?? ""], ["method", r.method ?? ""],
    ["cost_per_year", n(r.cost_per_year) ?? ""], ["cost_per_year_se", n(r.cost_per_year_se) ?? ""],
    ["recommendation", r.recommendation ?? ""],
    [],
    ["rule", "cost_per_year", "vs_best"],
    ...(r.comparisons || []).map((c) => [c.label, n(c.cost_per_year) ?? "", n(c.vs_optimal) ?? ""]),
    [],
    ["date", "shut", "price", `replace_if_older_than_${unit || "model_units"}`, "chance"],
    ...(r.schedule || []).map((s) => [s.date, s.kind, n(s.price) ?? "", s.threshold == null ? "never" : n(s.threshold),
                                       n(s.chance) ?? ""]),
  ];
  return toCsv(rows);
}

// "4 weeks", "1 month": a shut's "every" unit (stored singular) with its count.
export function everyUnitText(every, unit) {
  const u = String(unit || "").trim().replace(/s$/i, "");
  if (!u) return "";
  return Number(every) === 1 ? u : `${u}s`;
}
