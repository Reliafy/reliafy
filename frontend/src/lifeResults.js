// Plain-words helpers for a fitted non-repairable model's results (#288, #292, #293):
// the distribution comparison, the lowest-criterion label, a confidence bound
// as a label, and the time at a reliability read off a curve.
// Pure functions, so `node --test` covers them.
import { formatCount, formatDecimals, formatNumber, formatPercent, formatPercentDecimals, roundSig, singularUnit } from "./format.js";

import { levelPct } from "./levels.js";
import { unitInText } from "./components/unitText.js";
import { calendarUnit, convertTime } from "./friendlyTime.js";
import { ungroup } from "./typedNumber.js";

// What a less familiar distribution is, beside its name in the sentence.
const GLOSS = {
  rayleigh: "a Weibull with β = 2",
  exponential: "a constant failure rate",
  gumbel: "the smallest-extreme-value distribution",
  gumbel_lev: "the largest-extreme-value distribution",
  expo_weibull: "a Weibull with a second shape parameter",
};

const LABELS = { aic: "AIC", aic_c: "AICc", bic: "BIC", neg_ll: "−log L" };
export const criterionLabel = (key) => LABELS[key] || "AIC";

// Best fit's candidates as table rows, lowest criterion first:
// { id, name, value, delta, current, source } (``source``
// the candidate as given, for a caller's own columns). ``currentId``
// marks the distribution on screen. Candidates without a finite value for
// the criterion are left out.
export function compareRows(candidates, criterion = "aic", currentId = null) {
  const rows = (candidates || [])
    // A missing score (null: a shape that couldn't be fitted) is no score, never 0 (CMA-J03).
    .filter((c) => c?.[criterion] != null && c[criterion] !== "" && Number.isFinite(Number(c[criterion])))
    .map((c) => ({ id: c.id, name: c.name, value: Number(c[criterion]), k: c.k ?? null, source: c }))
    .sort((a, b) => a.value - b.value);
  if (!rows.length) return [];
  const best = rows[0].value;
  return rows.map((r) => {
    const delta = r.value - best;
    return { ...r, delta, current: r.id === currentId };
  });
}

// The comparison as a label: "Lowest AIC: Rayleigh (a Weibull with β = 2)". No grading of the
// others (their Δ is in the table). A fixed-shape special case that ranks first gets the
// assumption it makes said beside it.
// ``glossed`` false for shapes that aren't life distributions (a degradation path called "Exponential"
// is no constant failure rate).
export function bestFitSentence(rows, criterion = "AIC", { glossed = true } = {}) {
  if (!rows?.length) return "";
  const [best, ...rest] = rows;
  const gloss = glossed && GLOSS[best.id] ? ` (${GLOSS[best.id]})` : "";
  const note = best.id === "rayleigh" && rest.some((r) => r.id === "weibull")
    ? " Rayleigh assumes the Weibull shape is exactly 2; the Weibull estimates it, so its bounds also carry "
      + "that uncertainty." : "";
  return `Lowest ${criterion}: ${best.name}${gloss}.${note}`;
}

// A confidence bound as a label, in the README's sentence form: "at least 38% (90% one-sided)".
// ``fmt`` formats the values; ``noun`` names the quantity ("B10: at least 3 (97.5% one-sided)");
// ``credible``: a fit with a prior, whose bounds are credible ones ("95% one-sided credible", as formatBound says).
export function boundWords(level, bound, lower, upper, fmt = String, noun = "", credible = false) {
  const lv = levelPct(Number(level) / 100), kind = credible ? " credible" : "";
  const head = noun && noun !== "it" ? `${noun}: ` : "";
  if (bound === "two-sided" && lower != null && upper != null)
    return `${head}${fmt(lower)} to ${fmt(upper)} (${lv} two-sided${kind})`;
  // A bound below what can be shown ("under 0.0000001%") or exactly 0 never reads "at least under …" or
  // "at least 0%": it's named as the lower bound; an upper bound under the floor is at most the floor.
  if (bound === "lower" && lower != null) {
    const shown = fmt(lower);
    if (String(shown).startsWith("under ") || Number(lower) === 0) return `${head}lower bound ${shown} (${lv} one-sided${kind})`;
    return `${head}at least ${shown} (${lv} one-sided${kind})`;
  }
  if (bound === "upper" && upper != null) {
    const shown = String(fmt(upper)).replace(/^under /, "");
    return `${head}at most ${shown} (${lv} one-sided${kind})`;
  }
  return "";
}

// The time at which a falling curve ``y`` (over ``x``) first reaches
// ``target``, by linear interpolation; null when it never does on the grid.
// An exponential fit's mean life: γ + 1/λ, the offset γ included when the fit has one
// (an offset exponential fails at none before γ). Null without a rate.
// An updated model's λ is a middle value of what the data and the prior allow, and one over it isn't
// the mean of the lives they allow: its own mean is given, the one the page's heading quotes.
export function exponentialMean(result) {
  const own = result?.method === "bayesian_update" ? Number(result.life?.mttf?.value ?? result.metrics?.mttf) : NaN;
  if (own > 0) return own;
  const rate = (result?.params || []).find((p) => p.name === "failure_rate")?.value;
  if (!(rate > 0)) return null;
  const gamma = Number(result?.extras?.gamma) || 0;
  return gamma + 1 / rate;
}

// A fit's median life (B50) as the model gives it: ``{ value }``, or ``{ between: [a, b] }`` for
// inspection data (the estimate knows only the interval it falls in). Read off the drawn curve
// (``fromCurve()``) only for a fit that carries no B-lives at all: a curve on a grid is never a
// count model's quantile or a step estimate's (Turnbull 5,020 h against B50 4,000–5,000; a discrete
// Weibull's 277 against its 278). Null when it isn't reached.
export function medianLife(result, fromCurve) {
  const b50 = result?.life?.b_lives?.find((b) => b.label === "B50");
  if (b50?.value != null) return { value: b50.value };
  if (b50?.between) return { between: b50.between };
  if (result?.life?.b_lives) return null;
  const v = fromCurve ? fromCurve() : null;
  return v == null ? null : { value: v };
}

export function timeAtValue(x, y, target) {
  if (!x || !y) return null;
  for (let i = 1; i < x.length; i++) {
    const a = y[i - 1];
    const b = y[i];
    if (a == null || b == null) continue;
    if (a >= target && b <= target) {
      const f = a === b ? 0 : (a - target) / (a - b);
      return x[i - 1] + f * (x[i] - x[i - 1]);
    }
  }
  return null;
}

// ---- The Calculator's answer sentence ----
// Pure wording and input checks, so the sentence never rounds the answer away
// and every refused value gets a message.

const MAX_PERCENT_DECIMALS = 8;

// A probability as a percentage that keeps the answer near both ends:
// 0.9982 → "99.82%" (not "100%"), 0.00177 → "0.177%", 0.5714 → "57.1%".
// Only exactly 0 and 1 read "0%" and "100%". Near 100% the decimals are
// chosen so the distance from 100% shows two significant figures, the same
// information "0.18%" carries at the other end. Between 90% and 99% that
// means two decimals (98.97%, never "99%"), so a value just short of a round
// threshold is never rounded up to it. Trailing zeros are dropped only when
// the value is exactly that number: 0.57 → "57%", but 0.98996 → "99.00%".
export function precisePercent(fraction) {
  if (fraction == null || fraction === "") return "—";
  const f = Number(fraction);
  if (!Number.isFinite(f)) return "—";
  const p = f * 100;
  if (p === 0) return "0%";
  if (p === 100) return "100%";
  // Outside 0–100 (a model that isn't a proper probability): as it comes.
  if (p < 0 || p > 100) return formatPercent(f, { sig: 3 });
  if (p < 1e-7) return "under 0.0000001%";
  // Small chances: three significant figures in plain decimals ("0.000964%",
  // never "9.64e-4%").
  if (p < 10) return exactTrimPercent(f, Math.min(MAX_PERCENT_DECIMALS, 2 - Math.floor(Math.log10(p))));
  const gap = 100 - p;
  const decimals = gap >= 10 ? 1 : Math.min(MAX_PERCENT_DECIMALS, Math.max(2, 1 - Math.floor(Math.log10(gap))));
  // Closer to 100% than the decimals can show: say so rather than print 100%.
  if (Math.round(p * 10 ** decimals) / 10 ** decimals >= 100) return `>99.${"9".repeat(MAX_PERCENT_DECIMALS)}%`;
  return exactTrimPercent(f, decimals);
}

// A percentage to `decimals` places, with trailing zeros dropped only when
// the value really is the shorter number (so a rounded "99.00%" keeps its
// zeros and never reads as an exact 99%).
function exactTrimPercent(f, decimals) {
  const p = f * 100;
  let d = decimals;
  for (let k = 0; k < decimals; k += 1) {
    if (Math.abs(p - Math.round(p * 10 ** k) / 10 ** k) < 1e-9 * Math.max(1, Math.abs(p))) { d = k; break; }
  }
  return formatPercentDecimals(f, { decimals: d });
}

// A time in a sentence: (1, "Months") → "1 month"; (1000, "Hours") → "1,000
// hours"; (0.5, "months") → "0.5 months". The number is shown as typed (up to
// six decimals), never rounded to three figures: it is the user's own input.
export function timeInWords(value, unit) {
  const n = Number(value);
  if (value == null || value === "" || !Number.isFinite(n)) return "—";
  const s = formatDecimals(n, { max: 6 });
  const u = unitInText(unit);
  return u ? `${s} ${s === "1" ? singularUnit(u) : u}` : s;
}

// The window a further time covers from a survived age, both ends as ages:
// "2,610 → 3,050 hours". The Calculator shows it beside its answer, so
// typing the end age where the further time goes is plain to see. Null when
// either is missing or the age is 0 (a new unit: the time is the age itself).
export function windowWords(age, further, unit) {
  const a = Number(age);
  const t = Number(further);
  if (age == null || age === "" || further == null || further === "") return null;
  if (!Number.isFinite(a) || !Number.isFinite(t) || a <= 0 || t < 0) return null;
  const n = (v) => formatDecimals(v, { max: 6 });
  const u = unitInText(unit);
  return `${n(a)} → ${n(a + t)}${u ? ` ${u}` : ""}`;
}

// The unit of a rate: "Months" → "per month". "" when there is no unit.
export function perUnit(unit) {
  const u = unitInText(unit);
  return u ? `per ${singularUnit(u)}` : "";
}

// A number, optionally followed by a unit: "1500", "1,500 hours", "1 year", "2.5e3 h".
const TIME_TEXT = /^([+-]?(?:\d+\.?\d*|\.\d+)(?:e[+-]?\d+)?)\s*([a-z][a-z .]*?)?\.?$/i;

// The app's calendar convention (friendlyTime.js), in words, for the larger
// of two calendar units: what "1 year = 8,766 hours" counted.
const CONVENTION_WORDS = {
  days: "24 hours a day",
  weeks: "7 days a week",
  months: "365.25 / 12 days a month",
  years: "365.25 days a year",
};
const CAL_ORDER = ["hours", "days", "weeks", "months", "years"];

const sameWord = (a, b) => singularUnit(String(a ?? "").trim().toLowerCase())
  === singularUnit(String(b ?? "").trim().toLowerCase());

// A time typed in a box, checked: blank is not zero, a negative time is
// refused, and every refusal says what to type. ``unit`` (the model's time
// unit) lets the time carry a unit of its own: "1 year" on a model in hours
// is 8,766 hours by the app's calendar convention (``note`` says so), "500
// cycles" on a model in cycles is 500. A calendar unit on a model whose unit
// isn't calendar time (or has none) can't be converted, and says so.
export function checkTime(text, { optional = false, example = null, unit = null } = {}) {
  const raw = ungroup(String(text ?? "").trim());
  const eg = example != null && Number.isFinite(Number(example)) && Number(example) > 0
    ? `, e.g. ${formatDecimals(Number(example), { max: 6 })}` : "";
  if (raw === "") {
    return optional ? { ok: true, value: 0, message: null }
      : { ok: false, value: null, message: `Enter a time${eg}.` };
  }
  const m = TIME_TEXT.exec(raw);
  const v = m ? Number(m[1]) : NaN;
  if (!Number.isFinite(v)) return { ok: false, value: null, message: `Enter a number${eg}.` };
  if (v < 0) {
    return { ok: false, value: null,
             message: optional ? "Time can't be negative. Enter 0 or more, or leave this empty."
               : "Time can't be negative. Enter 0 or more." };
  }
  const typed = (m[2] || "").trim();
  if (!typed) return { ok: true, value: v, message: null };
  const model = unitInText(unit);
  const modelCal = calendarUnit(unit);
  const typedCal = calendarUnit(typed);
  if (model && (sameWord(typed, model) || (modelCal && typedCal === modelCal))) {
    return { ok: true, value: v, message: null };
  }
  if (modelCal && typedCal) {
    const value = convertTime(v, typedCal, modelCal);
    const bigger = CAL_ORDER.indexOf(typedCal) > CAL_ORDER.indexOf(modelCal) ? typedCal : modelCal;
    const typedWords = `${formatNumber(v, { sig: 6 })} ${v === 1 ? singularUnit(typedCal) : typedCal}`;
    return { ok: true, value, message: null,
             note: `${typedWords} = ${formatNumber(value, { sig: 4 })} ${model}, counting ${CONVENTION_WORDS[bigger]}.` };
  }
  if (modelCal) {
    return { ok: false, value: null,
             message: `Enter a number of ${model}, or a time in hours, days, weeks, months or years.` };
  }
  if (!model) {
    return { ok: false, value: null,
             message: "This model has no time unit, so a time with a unit can't be converted. Enter a number." };
  }
  return { ok: false, value: null,
           message: `This model's times are in ${model}, which can't be converted from ${typed}. Enter a number of ${model}.` };
}

// Where the Calculator's "At a time" starts: a time inside the data, rounded
// (310, not 307.4). The middle failure time when the fit carries its failures
// (``times``), else the B10 life read off the reliability curve, else the
// middle of the curve's grid. ``from`` says which, for the words beside it.
export function startingTime(curves, times) {
  const round = (v) => roundSig(Number(v), 2);
  const fails = (times || []).map(Number).filter((v) => Number.isFinite(v) && v > 0).sort((a, b) => a - b);
  if (fails.length) {
    const k = Math.floor(fails.length / 2);
    const median = fails.length % 2 ? fails[k] : (fails[k - 1] + fails[k]) / 2;
    return { t: round(median), from: "median" };
  }
  const b10 = timeAtValue(curves?.x, curves?.sf, 0.9);
  if (b10 != null && b10 > 0) return { t: round(b10), from: "b10" };
  const x = curves?.x || [];
  return { t: x.length ? round(x[Math.floor(x.length / 2)]) : 0, from: "grid" };
}

// The words beside the starting time, until it is changed.
export const STARTING_WORDS = {
  median: "Starts at the middle failure time in the data.",
  b10: "Starts at the B10 life (reliability 90%).",
  // A Bayesian update: the curve is the average over the posterior, the B10 the posterior's median.
  average: "Starts where the average over the posterior is about 90%. The B10 above is the posterior's median.",
};

// Which way "good" runs for each function: reliability (and density, which
// has no cautious side) keep the side as chosen; failure probability, hazard
// and cumulative hazard rise as reliability falls.
const FALLS_WITH_RELIABILITY = new Set(["ff", "hf", "Hf"]);

// The bound side after the function changes. A lower bound on reliability
// and an upper bound on the probability of failure are the same statement,
// so a one-sided bound flips when the function's direction does; two-sided
// and none stay as they are.
export function boundSideFor(fromFn, toFn, bound) {
  if (bound !== "lower" && bound !== "upper") return bound;
  if (FALLS_WITH_RELIABILITY.has(fromFn) === FALLS_WITH_RELIABILITY.has(toFn)) return bound;
  return bound === "lower" ? "upper" : "lower";
}

// Where a chart has to end to show ``reach``: the next 1-2-5 value at least
// a tenth past it (100 → 200, 76 → 100, 470 → 1,000). A coarse ladder, so
// typing a few times past the end asks for a few ranges, not one each.
export function stretchTo(reach) {
  const r = Number(reach);
  if (!Number.isFinite(r) || r <= 0) return null;
  const want = r * 1.1;
  const decade = 10 ** Math.floor(Math.log10(want));
  for (const m of [1, 2, 5, 10]) {
    if (m * decade >= want) return roundSig(m * decade, 12);
  }
  return 10 * decade;
}

// The counts beside the fit statistics: BIC and AICc use n = the observed failures
// (SurPyval's sample size; right-censored rows add nothing), not the rows, so a card that
// shows the rows also shows the failures and says which n the criteria use. ``gof``: the
// fit's entries (BIC/AICc carry ``n`` from fits made since); ``n``: the rows (observations).
// { facts: [{ key, label, value }], note } — note null when no entry carries its n.
export function fitStatsCounts(gof, n) {
  const icN = (gof || []).map((g) => g?.n).find((v) => v != null && Number.isFinite(Number(v)));
  const facts = [];
  if (icN != null) facts.push({ key: "failures", label: "Failures", value: formatCount(Number(icN)) });
  if (n != null) facts.push({ key: "n", label: "Observations", value: formatCount(Number(n)) });
  const named = (gof || []).filter((g) => g?.n != null).map((g) => g.label);
  const note = icN != null && named.length
    ? `${named.slice().reverse().join(" and ")} use n = failures (${formatCount(Number(icN))}).` : null;
  return { facts, note };
}
