// Number formatting for results (#310, #311): thousands separators, about
// three significant figures, and no scientific notation for everyday sizes
// (0.001 up to 10 million). Callers format; components only display.

const MISSING = "—";

// 4573.2 → "4,570"; 580.28 → "580"; 0.58371 → "0.584"; 12 → "12";
// 0.000123 → "1.23e-4"; 2.5e8 → "2.5e8". sig sets the significant figures
// (pass 4 where a reader compares close values).
export function formatNumber(v, { sig = 3 } = {}) {
  if (v == null || v === "") return MISSING;
  const n = Number(v);
  if (!Number.isFinite(n)) return MISSING;
  if (n === 0) return "0";
  const a = Math.abs(n);
  if (a < 0.001 || a >= 1e7) {
    const [m, e] = n.toExponential(sig - 1).split("e");
    const mant = m.includes(".") ? m.replace(/\.?0+$/, "") : m;
    return `${mant}e${Number(e)}`;
  }
  return new Intl.NumberFormat("en-US", { maximumSignificantDigits: sig }).format(n);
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
export function formatPercent(fraction, { sig = 2 } = {}) {
  if (fraction == null || fraction === "") return MISSING;
  const p = Number(fraction) * 100;
  if (!Number.isFinite(p)) return MISSING;
  const a = Math.abs(p);
  if (a === 0) return "0%";
  if (a >= 10) return `${Math.round(p).toLocaleString("en-US")}%`;
  return `${formatNumber(p, { sig })}%`;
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

// A data cell for a preview table: a number with a long fraction reads at
// four significant figures ("3.438740588637919" → "3.439"); whole numbers,
// short decimals and text stay as they were, so ids and codes aren't touched.
export function formatCell(cell) {
  if (cell == null) return "";
  const text = String(cell);
  if (typeof cell !== "number" && !/^\s*-?\d*\.\d+(e-?\d+)?\s*$/i.test(text)) return text;
  const n = Number(cell);
  if (!Number.isFinite(n) || Number.isInteger(n)) return text;
  const digits = text.replace(/e.*$/i, "").replace(/[-.\s]/g, "").replace(/^0+/, "");
  return digits.length > 4 ? formatNumber(n, { sig: 4 }) : text;
}
