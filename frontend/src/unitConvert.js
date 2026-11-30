// A saved model fitted in another unit of the same kind as the diagram's
// (days in an hours diagram) is converted before the analysis. The backend's
// twin is unit_factor / conversion_note in backend/units.py and
// backend/services/model_units.py: the same aliases and the app's one calendar
// convention (24 hours a day, 7 days a week, 365.25 / 12 days a month,
// 365.25 days a year). A model in a unit of another kind (cycles in hours)
// converts only through the block's usage rate (cycles per hour).
import { formatNumber, singularUnit } from "./format.js";
import { unitInText } from "./components/unitText.js";
const ALIASES = {
  h: "hour", hr: "hour", hrs: "hour", hours: "hour",
  s: "second", sec: "second", secs: "second", seconds: "second",
  min: "minute", mins: "minute", minutes: "minute",
  d: "day", days: "day",
  wk: "week", wks: "week", weeks: "week",
  mo: "month", mon: "month", mth: "month", mths: "month", months: "month",
  y: "year", yr: "year", yrs: "year", years: "year",
  kms: "km", kilometre: "km", kilometres: "km", kilometer: "km", kilometers: "km",
  miles: "mile", mi: "mile",
};
const BLANK = new Set(["-", "unit", "units", "unspecified", "none", "n/a"]);
const DAYS_PER = { second: 1 / 86400, minute: 1 / 1440, hour: 1 / 24, day: 1, week: 7, month: 365.25 / 12, year: 365.25 };
const KM_PER = { km: 1, mile: 1.609344 };
const PLURAL = { second: "seconds", minute: "minutes", hour: "hours", day: "days", week: "weeks",
  month: "months", year: "years", km: "kilometres", mile: "miles" };
// Model kinds the analysis converts (model_units.convertible_kind).
const KINDS = new Set([undefined, null, "", "distribution", "regression", "repairable"]);

export function normalizeUnit(unit) {
  const key = String(unit ?? "").trim().toLowerCase().replace(/\.$/, "");
  if (!key || BLANK.has(key)) return null;
  return ALIASES[key] || key;
}

// How many of `to` make one `from` (days → hours: 24), or null when the units
// are the same, of different kinds (cycles and hours), blank or unknown.
export function unitFactor(from, to) {
  const a = normalizeUnit(from), b = normalizeUnit(to);
  if (!a || !b || a === b) return null;
  for (const table of [DAYS_PER, KM_PER]) {
    if (a in table && b in table) return table[a] / table[b];
  }
  return null;
}

// {from, to, factor, text} for a block's model the analysis converts to the
// diagram's unit, or null. `text` is what the block says: "Fitted in days,
// shown in hours".
export function blockConversion(model, diagramUnit) {
  if (!model || typeof model !== "object" || !KINDS.has(model.kind)) return null;
  const factor = unitFactor(model.unit, diagramUnit);
  if (factor == null) {
    // Another kind of unit (cycles in hours): converted by the block's usage rate, when it has one.
    const rate = usageRate(model);
    if (rate == null || !otherKind(model.unit, diagramUnit)) return null;
    const w = rateWords(model.unit, diagramUnit);
    return { from: w.from, to: w.to, factor: 1 / rate, rate,
      text: `Fitted in ${w.from}, used at ${formatNumber(rate)} ${w.from} per ${w.per}` };
  }
  const from = PLURAL[normalizeUnit(model.unit)];
  const to = PLURAL[normalizeUnit(diagramUnit)];
  return { from, to, factor, text: `Fitted in ${from}, shown in ${to}` };
}

// A block's usage rate (``model.usage_rate``): its model's units per one of the diagram's (30
// cycles per hour), when set and above 0; else null. Twin of model_units.usage_rate.
export function usageRate(model) {
  if (!model || model.kind === "two_clock") return null;
  const raw = model.usage_rate;
  if (raw == null || raw === "" || typeof raw === "boolean") return null;
  const v = Number(raw);
  return Number.isFinite(v) && v > 0 ? v : null;
}

// Whether two units are both known and of different kinds (cycles and hours): no calendar converts
// them, only a usage rate.
export function otherKind(from, to) {
  const a = normalizeUnit(from), b = normalizeUnit(to);
  return !!a && !!b && a !== b && unitFactor(from, to) == null;
}

// A unit of running time of the diagram's own unit ("flight hours" in hours): a warning, not a
// refusal (rbd_analysis._operating_base).
const OPERATING = /^(?:flight|flying|flown|operating|operation|engine|run|running|service|power[- ]?on|machine|motor|pump|block|air|hobbs|tach)\s+(\S.*)$/i;
const OPERATING_ABBREV = { fh: "hour", fhs: "hour", oh: "hour", ehrs: "hour", eh: "hour", rh: "hour" };
function operatingBase(unit) {
  const text = String(unit ?? "").trim().slice(0, 64);
  const key = text.toLowerCase().replace(/\.$/, "");
  if (OPERATING_ABBREV[key]) return OPERATING_ABBREV[key];
  const m = text.match(OPERATING);
  return m ? normalizeUnit(m[1]) : null;
}

// Whether a block's model needs a usage rate before the diagram can be worked out: a model the
// analysis converts, in a unit of another kind from the diagram's, other than running time of the
// diagram's own unit. ``withRate``: also when it already has one (the rate field shows then too).
export function needsUsageRate(model, diagramUnit, { withRate = false } = {}) {
  if (!model || typeof model !== "object" || !KINDS.has(model.kind)) return false;
  if (!otherKind(model.unit, diagramUnit)) return false;
  if (operatingBase(model.unit) === normalizeUnit(diagramUnit)) return false;
  return withRate || usageRate(model) == null;
}

// The words for a block's rate: {from: "cycles", to: "hours", per: "hour", label: "Cycles per hour"}.
export function rateWords(modelUnit, diagramUnit) {
  const from = unitInText(modelUnit) || "units";
  const to = unitInText(diagramUnit) || "hours";
  const per = singularUnit(to) || to;
  return { from, to, per, label: `${from[0].toUpperCase()}${from.slice(1)} per ${per}` };
}

// The units a block's figures are written in (the block dialog's "Mean life"
// echo): ``own``, the model's unit (or the diagram's when the model has none),
// and, when the model's differs and the analysis converts it, the diagram's
// (``other``) with the factor from one to the other: "133 d (3,201 h)".
export function echoUnits(model, unit) {
  const mine = String(model?.unit ?? "").trim();
  if (!mine || !normalizeUnit(mine)) return { own: unit, other: null, factor: null };
  const conv = blockConversion(model, unit);
  if (!conv) return { own: mine, other: null, factor: null };
  return { own: mine, other: unit, factor: conv.factor };
}
