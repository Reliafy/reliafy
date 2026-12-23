// Number formatting for results (#310, #311): thousands separators, about
// three significant figures, and no scientific notation for everyday sizes
// (0.001 up to 10 million). Callers format; components only display.

import { levelPct } from "./levels.js";

const MISSING = "—";

// 4573.2 → "4,570"; 580.28 → "580"; 0.58371 → "0.584"; 12 → "12";
// 0.000123 → "1.23e-4"; 2.5e8 → "2.5e8". sig sets the significant figures
// (pass 4 where a reader compares close values). keepZeros keeps all `sig`
// figures ("1.00", not "1") where the reader judges which side of a value it falls.
// ``round`` "up" or "down" rounds toward +∞ or −∞ at those figures, for a figure that must not
// be shown past the exact value on one side: a lower bound down (4.447 → "4.44"), a required
// test time up (1,944.9 → "1,950").
export function formatNumber(v, { sig = 3, keepZeros = false, round = null } = {}) {
  if (v == null || v === "") return MISSING;
  let n = Number(v);
  if (!Number.isFinite(n)) return MISSING;
  if (n === 0) return "0";
  if (round === "up" || round === "down") n = roundSigToward(n, sig, round);
  const a = Math.abs(n);
  if (a < 0.001 || a >= 1e7) {
    const [m, e] = n.toExponential(sig - 1).split("e");
    const mant = m.includes(".") && !keepZeros ? m.replace(/\.?0+$/, "") : m;
    return `${mant}e${Number(e)}`;
  }
  return new Intl.NumberFormat("en-US", { maximumSignificantDigits: sig, ...(keepZeros ? { minimumSignificantDigits: sig } : {}) }).format(n);
}

// ``n`` rounded to ``sig`` significant figures toward +∞ ("up") or −∞ ("down"). A value
// already at those figures (within floating-point noise) stays as it is.
export function roundSigToward(n, sig, dir) {
  if (!Number.isFinite(n) || n === 0) return n;
  const scale = 10 ** (sig - 1 - Math.floor(Math.log10(Math.abs(n))));
  const x = n * scale;
  const near = Math.round(x);
  const k = Math.abs(x - near) < 1e-9 * Math.max(1, Math.abs(x)) ? near : (dir === "up" ? Math.ceil(x) : Math.floor(x));
  return Number((k / scale).toPrecision(sig));
}

// A count in full with thousands separators, in the one locale: 12345 → "12,345", 7 → "7".
// Never rounded to significant figures (formatNumber would show 12,345 readings as "12,300").
// A fractional value rounds to the nearest whole number.
export function formatCount(v) {
  if (v == null || v === "") return MISSING;
  const n = Number(v);
  if (!Number.isFinite(n)) return MISSING;
  return new Intl.NumberFormat("en-US", { maximumFractionDigits: 0 }).format(Math.round(n));
}

// A number rounded to `sig` significant figures, kept a number (not text): for data
// handed on rather than shown (an export cell, a tool result, a URL value).
// 0.9999999999999997 → 1 (sig 4); 1234.5678 → 1230 (sig 3). Anything not a finite
// number is returned as it is.
export function roundSig(v, sig = 3) {
  if (typeof v !== "number" || !Number.isFinite(v)) return v;
  return Number(v.toPrecision(sig));
}

// A value at a set number of decimals, written with a true minus (U+2212), never a hyphen, for a
// column lined up to the same decimals (a boundary table's z values): (-1.16, { decimals: 2 }) →
// "−1.16", (2.06, { decimals: 2 }) → "2.06", (-0.001, { decimals: 2 }) → "0.00" (no "−0.00").
// ``signed`` writes "+" before a positive value too.
export function formatFixed(v, { decimals = 2, signed = false } = {}) {
  if (v == null || v === "") return MISSING;
  const n = Number(v);
  if (!Number.isFinite(n)) return MISSING;
  const text = formatDecimals(Math.abs(n), { min: decimals, max: decimals });
  const zero = text.replace(/[0.,]/g, "") === "";
  return `${zero ? "" : n < 0 ? "−" : signed ? "+" : ""}${text}`;
}

// A value as it was entered or read, in full: every whole digit, up to `max`
// decimals (at least `min`), with thousands separators: (12345.678) → "12,345.678",
// (1234.56, { max: 1 }) → "1,234.6", (12.5, { min: 2, max: 2 }) → "12.50". For a
// typed interval, a meter reading or an amount of money, where rounding to
// significant figures would change what the person entered (12,345 h isn't "12,300 h").
export function formatDecimals(v, { max = 3, min = 0 } = {}) {
  if (v == null || v === "") return MISSING;
  const n = Number(v);
  if (!Number.isFinite(n)) return MISSING;
  return new Intl.NumberFormat("en-US", { minimumFractionDigits: min, maximumFractionDigits: Math.max(min, max) }).format(n);
}

// A number in plain figures at any size, never scientific notation: 2.01e-7 → "0.000000201",
// 2.5e8 → "250,000,000". For an answer someone acts on (a test interval), where "2.01e-7" hides
// how wrong an input was.
export function formatPlain(v, { sig = 3 } = {}) {
  if (v == null || v === "") return MISSING;
  const n = Number(v);
  if (!Number.isFinite(n)) return MISSING;
  if (n === 0) return "0";
  return new Intl.NumberFormat("en-US", { maximumSignificantDigits: sig, maximumFractionDigits: 20 }).format(n);
}

// A probability written as a decimal (a fault tree's top event, gates, basic events and cut sets),
// one form everywhere: plain figures at 3 significant figures, never scientific notation
// (0.000579 → "0.000579", 0.1025 → "0.103"), and a chance near 1 keeps the decimals that tell it
// from 1 (0.999421 → "0.999421", never "1"). A share of it goes as a percentage (faultTree.js
// shareText).
export function formatProbability(v, { sig = 3 } = {}) {
  if (v == null || v === "") return MISSING;
  const n = Number(v);
  if (!Number.isFinite(n)) return MISSING;
  if (n > 0.5 && n < 1) {
    const max = Math.max(sig, Math.ceil(-Math.log10(1 - n)) + sig - 1);
    return formatDecimals(n, { max });
  }
  // Safety-level chances (1e-9 is routine in a fault tree) read as powers of ten below 0.0001:
  // "1.00 × 10⁻⁹", never "0.00000000100" or "1e-9".
  if (n > 0 && n < 0.0001) {
    const [mant, exp] = n.toExponential(sig - 1).split("e");
    const sup = String(Number(exp)).replace(/-/g, "⁻").replace(/\d/g, (d) => "⁰¹²³⁴⁵⁶⁷⁸⁹"[d]);
    return `${mant} × 10${sup}`;
  }
  return formatPlain(n, { sig });
}

// The smallest expected count or chance shown as a figure; anything above 0 and under it reads
// "< 0.0001" (the exact value goes in the element's title: expectedTitle).
export const SMALL_FLOOR = 0.0001;
const SMALL_TEXT = "< 0.0001";

// An expected count (failures, outages, repairs over a window) or a chance written as a decimal:
// plain figures at any size, never scientific notation, and anything above 0 under 0.0001 as
// "< 0.0001", never "8.3e-6" or a "0" that hides a real value. 0.000834 → "0.000834";
// 0.0123 → "0.0123"; 4573.2 → "4,570"; 8.3e-6 → "< 0.0001"; 0 → "0". A negative value
// (a difference) is written in plain figures, mirrored: −8.3e-6 → "> −0.0001".
// ``approx`` writes "≈ " before a figure (an expected count: "≈ 3.2"), never before
// "< 0.0001" or an exact 0.
export function formatExpected(v, { sig = 3, approx = false } = {}) {
  if (v == null || v === "") return MISSING;
  const n = Number(v);
  if (!Number.isFinite(n)) return MISSING;
  if (n === 0) return "0";
  if (Math.abs(n) < SMALL_FLOOR) return n > 0 ? SMALL_TEXT : "> −0.0001";
  return `${approx ? "≈ " : ""}${formatPlain(n, { sig })}`;
}

// The exact value behind a figure formatExpected shortened to "< 0.0001", for its title
// ("0.0000083"); undefined when the figure is shown as it is.
export function expectedTitle(v, { sig = 3 } = {}) {
  const n = Number(v);
  if (v == null || v === "" || !Number.isFinite(n) || n === 0 || Math.abs(n) >= SMALL_FLOOR) return undefined;
  return formatPlain(n, { sig });
}

// A number for reading, with very small or large values as "5.16 × 10⁻²⁶"
// rather than "5.16e-26" (formatNumber's compact form).
const SUPERSCRIPT = { "-": "⁻", 0: "⁰", 1: "¹", 2: "²", 3: "³", 4: "⁴", 5: "⁵", 6: "⁶", 7: "⁷", 8: "⁸", 9: "⁹" };
export function formatReadable(v, { sig = 3 } = {}) {
  const text = formatNumber(v, { sig });
  const m = /^(-?[\d.]+)e(-?\d+)$/.exec(text);
  if (!m) return text;
  return `${m[1]} × 10${m[2].split("").map((ch) => SUPERSCRIPT[ch] ?? ch).join("")}`;
}

// A chance as a percentage that keeps `sig` significant figures of its smaller side, so a
// reliability near 100% never rounds up to it: 0.9995 → "99.95%", 0.99973 → "99.973%",
// 0.0005 → "0.05%", 0.98 → "98%", 0.64612 → "64.6%". Trailing zeros are dropped.
export function formatChanceSig(fraction, { sig = 3 } = {}) {
  if (fraction == null || fraction === "") return MISSING;
  const v = Number(fraction);
  if (!Number.isFinite(v)) return MISSING;
  if (v <= 0) return "0%";
  if (v >= 1) return "100%";
  const small = Math.min(v, 1 - v) * 100;
  const decimals = Math.min(12, Math.max(0, sig - 1 - Math.floor(Math.log10(small))));
  const text = (v * 100).toFixed(decimals);
  return `${decimals ? text.replace(/\.?0+$/, "") : text}%`;
}

// A fraction as a percentage: 0.5714 → "57%", 0.0532 → "5.3%", 0.00123 → "0.12%".
// With no ``sig``, 10% and above round to a whole percent; a ``sig`` asked for holds
// everywhere (0.10083 at { sig: 3 } → "10.1%", never "10%").
export function formatPercent(fraction, { sig } = {}) {
  if (fraction == null || fraction === "") return MISSING;
  const p = Number(fraction) * 100;
  if (!Number.isFinite(p)) return MISSING;
  const a = Math.abs(p);
  if (a === 0) return "0%";
  if (sig == null && a >= 10) return `${Math.round(p).toLocaleString("en-US")}%`;
  return `${formatNumber(p, { sig: sig ?? 2 })}%`;
}

// A fraction as a percentage at a set number of decimals: (0.95123, { decimals: 2 })
// → "95.12%"; for figures shown to a precision chosen for them (a simulation's
// tolerance, a column lined up to the same decimals). A chance short of 1 never
// shows as "100%", nor one above 0 as "0%": it keeps more decimals until it
// doesn't (0.999996 at 2 → "99.9996%"), and one no decimals show reads "< 0.0001%". Nearer 1 than twelve
// decimals can tell apart is rounding left by a sum, and keeps its decimals ("100.0%"). ``trim`` drops trailing zeros ("12.5%").
// ``signed`` writes "+" or "−" before a difference (not a chance, so kept at its decimals).
export function formatPercentDecimals(fraction, { decimals = 1, trim = false, signed = false } = {}) {
  if (fraction == null || fraction === "") return MISSING;
  const v = Number(fraction);
  if (!Number.isFinite(v)) return MISSING;
  const p = v * 100;
  const asked = Math.max(0, Math.min(12, Math.floor(decimals)));
  let d = asked;
  const r = (n) => Math.round(Math.abs(p) * 10 ** n) / 10 ** n;
  const flat = () => r(d) >= 100 || r(d) <= 0;
  if (!signed && v > 0 && v < 1) while (d < 12 && flat()) d += 1;
  if (!signed && v > 0 && r(d) <= 0) return "< 0.0001%"; // too small for any number of decimals (2e-32)
  if (d > asked && flat()) d = asked;
  const text = formatDecimals(Math.abs(p), { min: trim ? 0 : d, max: d });
  const sign = text.replace(/[0.,]/g, "") === "" ? "" : p < 0 ? (signed ? "−" : "-") : signed && p > 0 ? "+" : "";
  return `${sign}${text}%`;
}

// A chance as a whole percentage that never overstates certainty: ">99%"
// when it rounds to 100% but isn't 1, "<1%" when it rounds to 0% but isn't 0.
export function formatChance(fraction) {
  if (fraction == null || fraction === "") return MISSING;
  const v = Number(fraction);
  if (!Number.isFinite(v)) return MISSING;
  const r = Math.round(v * 100);
  if (r >= 100 && v < 1) return ">99%";
  if (r <= 0 && v > 0) return "<1%";
  return `${r}%`;
}

// The chance an item fails, from its life model: as formatPercent, except that a model is never sure, so
// what would round to 100% (or is 1 only because the rest is too small to store) reads ">99%".
export function formatFailureChance(fraction) {
  if (fraction == null || fraction === "") return MISSING;
  return Number(fraction) >= 0.995 ? ">99%" : formatPercent(fraction);
}

// A target percentage as it was typed: 0.995 → "99.5%", 0.9999 → "99.99%"
// (formatPercent rounds 99.5 to "100%", which restates the target).
export function formatTarget(fraction) {
  if (fraction == null || fraction === "") return MISSING;
  const p = Number(fraction) * 100;
  if (!Number.isFinite(p)) return MISSING;
  return `${Number(p.toPrecision(10))}%`;
}

// A plural unit read for exactly one: "hours" → "hour", "flight hours" →
// "flight hour", "Kilometres" → "Kilometre". Only the last word changes, and
// only a plain word of four or more letters ending in a single "s"; anything
// that might not be a plain plural ("kWh", "ms", "Celsius", "batteries",
// "boxes") is left alone. The backend's twin is singular_unit in
// backend/units.py.
export function singularUnit(unit) {
  const text = String(unit ?? "");
  const m = text.match(/^(.*?)([A-Za-z]{4,})$/s);
  if (!m) return text;
  const word = m[2];
  if (!/s$/i.test(word) || /(ss|us|is|ies|ses|xes|zes|ches|shes)$/i.test(word)) return text;
  return m[1] + word.slice(0, -1);
}

// A value with its unit: (4573.2, "hours") → "4,570 hours"; (1, "hours") →
// "1 hour" (only when the shown number is exactly "1").
// ``opts.plain``: in plain figures at any size (formatPlain).
export function formatWithUnit(v, unit, opts) {
  const s = opts?.plain ? formatPlain(v, opts) : formatNumber(v, opts);
  if (!unit || s === MISSING) return s;
  return `${s} ${s === "1" ? singularUnit(unit) : unit}`;
}

// A data cell for a preview table: as it was recorded ("13447.2"), so it can be checked against the
// file; only a computed number's long fraction is rounded, to four figures or one place past the point
// ("3.438740588637919" → "3.439", "13447.21234567" → "13,447.2"). Ids, codes and text aren't touched.
const RECORDED_DIGITS = 8;
export function formatCell(cell) {
  if (cell == null) return "";
  const text = String(cell);
  if (typeof cell !== "number" && !/^\s*-?\d*\.\d+(e-?\d+)?\s*$/i.test(text)) return text;
  const n = Number(cell);
  if (!Number.isFinite(n) || Number.isInteger(n)) return text;
  const digits = text.replace(/e.*$/i, "").replace(/[-.\s]/g, "").replace(/^0+/, "");
  if (digits.length <= RECORDED_DIGITS) return text;
  return formatNumber(n, { sig: Math.max(4, String(Math.trunc(Math.abs(n))).length + 1) });
}

// ---------------------------------------------------------------------------
// Ranges and bounds: the one wording (design system README, "Bounds"; guideline
// docs/design-system/components/format.md).

// A bound end as text: a number goes through `fmt`; text someone already
// formatted passes as it is. null for anything that can't be shown (missing,
// NaN, ±Infinity, or text that is only a stand-in such as "—").
function boundPart(v, fmt) {
  if (v == null || v === "") return null;
  if (typeof v === "string") {
    const t = v.trim();
    return !t || t === MISSING || /^[-+]?(nan|infinity|∞)$/i.test(t) ? null : t;
  }
  const n = Number(v);
  if (!Number.isFinite(n)) return null;
  const s = fmt(n);
  return s == null || s === "" || s === MISSING ? null : String(s);
}

// A unit after a shown number: "1 hour" when the number is exactly "1".
const withUnit = (s, unit) => (unit ? `${s} ${s === "1" ? singularUnit(unit) : unit}` : s);

// A range between two numbers: (980, 1450) → "980–1,450". Either end negative
// reads "−5 to 3" so the dash can't be taken for a minus. "—" if either end is
// missing or not finite. `fmt` formats each end (formatNumber by default).
//
// Two different ends never read the same: with formatNumber, formatPlain or formatExpected
// the figures go up (to 6) until they differ ((0.012341, 0.012349) → "0.01234–0.01235", not
// "0.0123–0.0123"). Ends that still read the same are written once: two ends both under 0.0001
// read "< 0.0001", and a range of whole counts from 0 to 0 reads "0" (never "0–0").
const WIDENS = new Set([formatNumber, formatPlain, formatExpected]);
function rangeEnds(lo, hi, fmt) {
  let a = boundPart(lo, fmt);
  let b = boundPart(hi, fmt);
  if (a == null || b == null || a !== b || !WIDENS.has(fmt)) return [a, b];
  if (typeof lo === "string" || typeof hi === "string" || Number(lo) === Number(hi)) return [a, b];
  for (let sig = 4; sig <= 6 && a === b; sig += 1) {
    a = boundPart(lo, (n) => fmt(n, { sig }));
    b = boundPart(hi, (n) => fmt(n, { sig }));
  }
  return [a, b];
}
export function formatRange(lo, hi, fmt = formatNumber) {
  const [a, b] = rangeEnds(lo, hi, fmt);
  if (a == null || b == null) return MISSING;
  if (a === b) return a;
  // A true minus, as a signed difference has beside it: a hyphen by a dash reads as neither.
  return /^[-−]/.test(a) || /^[-−]/.test(b) ? `${a.replace(/^-/, "−")} to ${b.replace(/^-/, "−")}` : `${a}–${b}`;
}

// The level as shown: 0.9 → "90%"; a percentage (95) is read as one; anything
// else is the app's one level. levels.js writes the text.
function levelText(level) {
  const v = Number(level);
  if (level == null || level === "" || !Number.isFinite(v)) return levelPct(undefined);
  return levelPct(v > 1 && v <= 100 ? v / 100 : v);
}

// A value with its bound, in one of the README's layouts. `side` is "two"
// (an interval), "lower" (a one-sided lower bound: a life, a chance of
// surviving) or "upper" (a one-sided upper bound: a chance of failing).
// `level` is a fraction (0.9) or percentage (90); the text comes from
// levels.js. `unit` is written once, after the number or range. `fmt` formats
// numbers (formatNumber by default); a bound or value already formatted as
// text passes through as it is. `credible`: a Bayesian credible interval, said
// after its sides ("90% two-sided credible").
//
//   form "row" (a Panel fact row or table cell; the value sits on its own line):
//     "980–1,450 h · 90% two-sided", "≥ 980 h · 90% one-sided", "≤ 4% · 90% one-sided"
//     "" when the side's bound is missing (the value stands alone).
//   form "sentence" (running text):
//     "1,200 h (980 to 1,450, 90% two-sided)", "1,200 h (at least 980, 90% one-sided)",
//     "3% (at most 4%, 90% one-sided)"; the value alone when the bound is missing,
//     "—" when the value is.
//   form "bracket" (the sentence form's bracket alone, beside a value shown on its own):
//     "(980 to 1,450 h, 90% two-sided)", "(at least 980 h, 90% one-sided)",
//     "(at most 4%, 90% one-sided)"; "" when the bound is missing. The unit goes
//     after the bound, since there is no value to carry it.
//
// A two-sided interval missing an end (or with an infinite end) isn't shown as
// one-sided: its level would be wrong. The value then stands alone.
export function formatBound(value, { lower = null, upper = null } = {}, { side = "two", level, unit = "", form = "row", fmt = formatNumber, credible = false } = {}) {
  const pct = levelText(level);
  const kind = credible ? " credible" : "";
  // Both ends of a two-sided interval together, so they're widened until they differ (formatRange).
  const [lo, hi] = side === "two" ? rangeEnds(lower, upper, fmt) : [boundPart(lower, fmt), boundPart(upper, fmt)];
  if (form === "sentence" || form === "bracket") {
    const v = form === "sentence" ? boundPart(value, fmt) : "";
    if (v == null) return MISSING;
    // In a sentence the unit follows the value; in a bracket alone, the bound.
    const head = form === "sentence" ? withUnit(v, unit) : "";
    const u = (s) => (form === "bracket" ? withUnit(s, unit) : s);
    let inner = null;
    if (side === "lower") inner = lo != null ? `at least ${u(lo)}, ${pct} one-sided${kind}` : null;
    else if (side === "upper") inner = hi != null ? `at most ${u(hi)}, ${pct} one-sided${kind}` : null;
    else inner = lo != null && hi != null ? `${lo === hi ? u(lo) : `${lo} to ${u(hi)}`}, ${pct} two-sided${kind}` : null;
    if (form === "bracket") return inner ? `(${inner})` : "";
    return inner ? `${head} (${inner})` : head;
  }
  if (side === "lower") return lo != null ? `≥ ${withUnit(lo, unit)} · ${pct} one-sided${kind}` : "";
  if (side === "upper") return hi != null ? `≤ ${withUnit(hi, unit)} · ${pct} one-sided${kind}` : "";
  if (lo == null || hi == null) return "";
  return `${withUnit(formatRange(lo, hi, (t) => t), unit)} · ${pct} two-sided${kind}`;
}
