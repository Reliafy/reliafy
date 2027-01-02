// What a fleet forecast rests on, one phrase each: the use, the horizon and its start, what counts as a
// failure, any warranty limit. The forecast's own page and its shared copy (a public link, a report) say it
// with these words. Also why some saved models aren't in a new forecast's list. Pure functions.
import { formatDate } from "./dates.js";
import { formatCount, formatNumber, roundSig } from "./format.js";
import { itemsWithoutUsage, laterStart, periodsText } from "./fleetUsage.js";
import { horizonWords, periodStep } from "./fleetPeriods.js";
import { unitInText } from "./components/unitText.js";

const blank = (v) => v === null || v === undefined || v === "";
const typed = (v) => formatNumber(v, { sig: 6 });
// "4,500 hours", "1 month".
const inUnit = (v, unit) => {
  const u = unit ? unitInText(unit) : "";
  return `${typed(v)}${u ? ` ${Number(v) === 1 ? u.replace(/s$/i, "") : u}` : ""}`;
};

export function countingText({ settings = {}, repairable = false, unit = "" }) {
  if (repairable) return "every failure counted (repairable)";
  if ((settings.method || "renewals") === "single") return "first failures only";
  return settings.strategy === "age" && !blank(settings.replace_at)
    ? `replaced at ${inUnit(settings.replace_at, unit)} or on failure`
    : "failed items replaced";
}

// "warranty 12 months in service or 20,000 km": whichever limit comes first. Null without one, or where
// the forecast doesn't apply it (planned replacement, a later start with replacements, repairable items).
export function warrantyText({ settings = {}, repairable = false, unit = "", today }) {
  const single = (settings.method || "renewals") === "single";
  if (repairable || (!single && (settings.strategy === "age" || laterStart(settings.start_date, today)))) return null;
  const limits = [
    !blank(settings.warranty_periods) && `${periodsText(settings.warranty_periods, settings.period_label || "periods")} in service`,
    !blank(settings.warranty_use) && inUnit(settings.warranty_use, unit),
  ].filter(Boolean);
  return limits.length ? `warranty ${limits.join(" or ")}` : null;
}

// The data the forecast's life was fitted to, after its name: " · 31 failed, 29 running". Empty for a life typed in,
// or a model whose data aren't units failed and still running.
export function modelDataText(split) {
  if (!split) return "";
  const parts = [[split.failed, "failed"], [split.running, "running"], [split.other, "other censored"]].filter(([n]) => n > 0);
  return parts.length ? ` · ${parts.map(([n, word]) => `${formatCount(n)} ${word}`).join(", ")}` : "";
}

// What the warranty limit leaves out, as labelled counts: "Already out of warranty: 12 units. Warranty ends
// during the forecast: 0 units." Null without a limit the forecast applies.
export function warrantyLeftOutText(forecast = {}) {
  const { out_of_warranty: out, warranty_ends: ends } = forecast;
  if (out == null) return null;
  const units = (n) => `${formatCount(n)} ${n === 1 ? "unit" : "units"}`;
  return `Already out of warranty: ${units(out)}.${ends == null ? "" : ` Warranty ends during the forecast: ${units(ends)}.`}`;
}

// A dated month or quarter isn't given its own days: usage is per period, so February has January's.
// null for periods of one length.
export function equalUseText(label) {
  const word = /^(month|quarter)s?$/i.exec(String(label || "").trim())?.[1]?.toLowerCase();
  return word ? `Every ${word} counts as the same use, however many days it has.` : null;
}

// Which day the items' use is as at when the forecast starts later: today, carried on to the start (someone
// typed the ages expected at the start, and the forecast aged them again). Null when it starts today.
export function carriedUseText({ start, today }) {
  const later = laterStart(start, today);
  return later ? `Each item’s use is as it is today: the forecast carries it on to ${formatDate(later)} at its usage rate.` : null;
}

// The same where the ages are read in (a paste, a file), before they're typed.
export function enteredUseText({ start, today }) {
  const later = laterStart(start, today);
  return later ? `Give each item’s use as it is today, not at ${formatDate(later)}: the forecast carries it on to then at its usage rate.`
    : "Give each item’s use as it is today.";
}

// When planned replacement at an age begins: with the forecast. Until a later start the items run to failure.
export function plannedFromText({ start, today }) {
  const later = laterStart(start, today);
  return later ? `Until ${formatDate(later)} items run to failure, not counted here; those still running and past the age then are replaced in the first period.`
    : "Items already past the age are replaced in the first period.";
}

// What an item's chance of failing covers and how it's worked out, for its column: the same chance asked of the
// model's Calculator starts at the age typed there, not at the forecast's start.
export function itemChanceText(forecast = {}, today) {
  const runs = Number(forecast.per_item_sims) > 0 ? ` (${formatCount(forecast.per_item_sims)} runs)` : "";
  const later = laterStart(forecast.start_date, today);
  const before = !later || forecast.model_kind === "recurrent" ? ""
    : forecast.method === "single" ? " An item that fails before then isn’t counted."
    : " An item that fails before then is replaced, and its replacement is counted.";
  const how = forecast.model_kind === "recurrent" ? "" : forecast.prob_any_method === "simulated" ? ` Simulated${runs}.` : " Exact, given the model.";
  return `The chance a unit fails at least once in the ${horizonWords(forecast, today)}, from its use today.${before}${how}`;
}

// What a use of `rate` a period is said by: the period, or for a use in years, which a shorter period makes a long
// decimal (0.083333 years a month), the year: {per, k} (`k` times the rate).
function saidPer(unit, period, word) {
  const months = periodStep(period)?.months;
  return /^years?$/i.test(String(unit || "")) && months && months < 12 ? { per: "year", k: 12 / months } : { per: word, k: 1 };
}

// The use each item is forecast at, as the server takes it: its estimate from API readings (when rates come from
// them), else its own rate, else the fleet's usage per period. "125 hours of use a month per item" only when that
// is every item's; else the lowest and highest, and how many different rates there are.
export function usageText({ settings = {}, items = [], unit = "" }) {
  const period = String(settings.period_label || "periods");
  const word = period.replace(/s$/i, "");
  const estimated = (settings.rate_source || "manual") === "estimated";
  const used = items.map((it) => (estimated && Number(it.estimated_rate_n) >= 1 && !blank(it.estimated_rate) ? it.estimated_rate
    : blank(it.rate) ? settings.default_rate : it.rate));
  if (!items.length) used.push(settings.default_rate);
  if (itemsWithoutUsage(settings, items) > 0 || used.some(blank) || (!items.length && !(Number(settings.default_rate) > 0))) return `no usage per ${word} yet`;
  const rates = [...new Set(used.map(Number))].sort((a, b) => a - b);
  const { per, k } = saidPer(unit, period, word);
  const said = (rate) => (k === 1 ? rate : roundSig(rate * k, 4));
  if (rates.length === 1) return `${inUnit(said(rates[0]), unit)} of use a ${per} per item`;
  return `${typed(said(rates[0]))} to ${inUnit(said(rates.at(-1)), unit)} of use a ${per}, by item (${formatCount(rates.length)} rates)`;
}

export function forecastAssumptions({ settings = {}, items = [], repairable = false, unit = "", today }) {
  const period = String(settings.period_label || "periods");
  const start = laterStart(settings.start_date, today);
  return [
    usageText({ settings, items, unit }),
    periodsText(settings.periods ?? 12, period),
    start ? `starting ${formatDate(settings.start_date)}` : null,
    countingText({ settings, repairable, unit }),
    settings.rate_source === "estimated" ? "rates from API readings" : null,
    warrantyText({ settings, repairable, unit, today }),
  ].filter(Boolean);
}

// The saved models a forecast can't run on, counted by why, as a sentence for the new forecast's form
// ("Not listed: 1 fitted by failure mode, 2 with no distribution…"), or "" when every one is listed.
const NOT_LISTED = [
  ["competing_risks", "fitted by failure mode"],
  ["nonparametric", "with no distribution (Kaplan-Meier and the like)"],
  ["flexible", "a spline"],
  ["discrete", "of whole counts"],
  ["per_demand", "per demand"],
];
export function notListedText(models) {
  const parts = NOT_LISTED.map(([kind, words]) => [models.filter((m) => m.kind === kind).length, words])
    .filter(([n]) => n).map(([n, words]) => `${n} ${words}`);
  if (!parts.length) return "";
  return `Not listed: ${parts.join(", ")}. A forecast ages each item along one life distribution (two groups included), `
    + "so fit every failure as one to forecast with it.";
}
