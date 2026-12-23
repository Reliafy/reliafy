// Competing risks (#177): read a fit's stored incidence curves at a time and
// say what they mean. The curves are SurPyval's (Aalen-Johansen, with
// Aalen's 90% bounds); these helpers only look a step function up and word
// it. Pure, so `node --test` covers them.
import { csvTime, csvValue } from "./csv.js";
import { formatNumber, formatPercent } from "./format.js";
import { LEVEL_TEXT, ciPct, levelPct } from "./levels.js";

// The value of a right-continuous step curve at ``t``: the last point at or
// before it (the curve's first value before its first point).
export function stepAt(xs, ys, t) {
  if (!xs?.length || !ys?.length || !Number.isFinite(t)) return null;
  let lo = 0;
  let hi = xs.length - 1;
  if (t < xs[0]) return ys[0] ?? null;
  while (lo < hi) {
    const mid = Math.ceil((lo + hi) / 2);
    if (xs[mid] <= t) lo = mid;
    else hi = mid - 1;
  }
  return ys[lo] ?? null;
}

// Each failure mode at ``t``: { name, failures, cif, lower, upper, share },
// in the fit's order (most failures first). ``share`` is the mode's part of
// all the failures by then.
export function causesAt(result, t) {
  const c = result?.curves;
  if (!c) return [];
  const rows = (result.causes || []).map((k) => ({
    name: k.name,
    failures: k.failures,
    cif: stepAt(c.x, c.cif?.[k.name], t),
    lower: stepAt(c.x, c.lower?.[k.name], t),
    upper: stepAt(c.x, c.upper?.[k.name], t),
  }));
  const total = rows.reduce((s, r) => s + (r.cif || 0), 0);
  return rows.map((r) => ({ ...r, share: total > 0 && r.cif != null ? r.cif / total : null }));
}

// A probability as a percentage: whole numbers from 10%, two figures below.
export const pct = (p) => formatPercent(p);

const cap = (s) => (s ? s.charAt(0).toUpperCase() + s.slice(1) : s);

// When the mode with the highest chance changes, as a label, from the fit's ``leads``:
// "Seal leak to 2,810 hours, then bearing wear". Empty when one mode is highest throughout.
export function leadSentence(leads, unit = "") {
  if (!leads || leads.length < 2) return "";
  const [first, then] = leads;
  return `${cap(first.cause)} to ${formatNumber(then.from)}${unit ? ` ${unit}` : ""}, then ${then.cause}`;
}

// A regression coefficient as a label (#177's advanced choice): "duty_pct, per +1: hazard ratio 1.13".
export function effectSentence(coef, ratioLabel) {
  if (!coef || coef.ratio == null) return "";
  return `${coef.covariate}, per +1: ${ratioLabel || "ratio"} ${formatNumber(coef.ratio, { sig: 3 })}`;
}

// The all-cause curve's key: "any mode" in the calculator and the tables.
export const ANY_MODE = "__any__";

// The chance of failing from any mode by ``t``, with its band (90%, the
// all-cause Kaplan-Meier bounds): { cif, lower, upper }.
export function anyAt(result, t) {
  const c = result?.curves;
  if (!c) return { cif: null, lower: null, upper: null };
  return {
    cif: stepAt(c.x, c.all, t),
    lower: stepAt(c.x, c.all_lower, t),
    upper: stepAt(c.x, c.all_upper, t),
  };
}

// The stored curves of one mode (or ANY_MODE): { y, lower, upper }.
export function modeCurves(result, mode) {
  const c = result?.curves || {};
  if (mode === ANY_MODE) return { y: c.all || [], lower: c.all_lower || [], upper: c.all_upper || [] };
  return { y: c.cif?.[mode] || [], lower: c.lower?.[mode] || [], upper: c.upper?.[mode] || [] };
}

// The first time a step curve reaches ``p``: the curve is non-decreasing and
// right-continuous, so it is the first stored point at or above it. Null if
// it never gets there within the data.
export function firstReach(xs, ys, p) {
  if (!xs?.length || !ys?.length || !Number.isFinite(p)) return null;
  for (let i = 0; i < xs.length; i += 1) {
    const y = ys[i];
    if (y != null && Number.isFinite(y) && y >= p - 1e-12) return xs[i];
  }
  return null;
}

// The time by which a share ``p`` (0–1) of units have failed from ``mode``
// (a mode's name or ANY_MODE): { time, lower, upper, top, last }. The 90%
// range comes from the band: the upper curve reaches ``p`` first (the
// earliest time), the lower one last (the latest). ``time`` is null when
// the curve never reaches ``p`` within the data; ``top`` is then how far it
// gets by ``last``, the last time in the data.
//
// A time to a share failed is a life, so its bound is one-sided (the B-life
// rule, levels.js): the 90% one-sided lower bound, where the chance's 90%
// one-sided upper bound (the fit's ``one_sided``) first reaches ``p``;
// ``bound`` "lower" and no ``upper``. A fit saved without them gives the
// two-sided range from the band, ``bound`` "two-sided".
export function timeToChance(result, mode, p) {
  const xs = result?.curves?.x || [];
  const { y, lower, upper } = modeCurves(result, mode);
  const known = y.filter((v) => v != null && Number.isFinite(v));
  const one = result?.one_sided;
  const oneUpper = one ? (mode === ANY_MODE ? one.all_upper : one.upper?.[mode]) : null;
  if (oneUpper?.length) {
    return {
      time: firstReach(xs, y, p), lower: firstReach(xs, oneUpper, p), upper: null, bound: "lower",
      level: one.level, top: known.length ? Math.max(...known) : null, last: xs.length ? xs[xs.length - 1] : null,
    };
  }
  return {
    bound: "two-sided",
    time: firstReach(xs, y, p),
    lower: firstReach(xs, upper, p),
    upper: firstReach(xs, lower, p),
    top: known.length ? Math.max(...known) : null,
    last: xs.length ? xs[xs.length - 1] : null,
  };
}

// How much data stands behind each mode's curve, for Diagnostics: each
// mode's failures and the width of its band at the horizon. A mode resting
// on fewer than ``few`` failures is flagged (a warning on the method).
export const FEW_FAILURES = 5;
export function modeSupport(result, few = FEW_FAILURES) {
  const rows = (result?.causes || []).map((k) => {
    const at = k.at || {};
    const width = at.lower != null && at.upper != null ? at.upper - at.lower : null;
    return { name: k.name, failures: k.failures, share: k.share ?? null, cif: at.cif ?? null, lower: at.lower ?? null,
             upper: at.upper ?? null, width, few: Number(k.failures) < few };
  });
  const thin = rows.filter((r) => r.few);
  const fewest = rows.reduce((m, r) => Math.min(m, Number(r.failures) || 0), Infinity);
  const words = !rows.length ? ""
    : thin.length
      ? `Fewer than ${few} failures: ${thin.map((r) => cap(r.name)).join(", ")}.`
      : `Fewest failures in a mode: ${formatNumber(fewest)}.`;
  return { rows, words };
}

// The widest band (90%) at the horizon, as a label: "Widest band by 5,000 hours: bearing wear,
// 28% to 52%." Empty without bands.
export function widestBand(result, unit = "") {
  const rows = modeSupport(result).rows.filter((r) => r.width != null);
  if (!rows.length) return "";
  const w = rows.reduce((a, b) => (b.width > a.width ? b : a));
  const when = `${formatNumber(result.horizon)}${unit ? ` ${unit}` : ""}`;
  return `Widest band by ${when}: ${w.name}, ${pct(w.lower)} to ${pct(w.upper)} of units.`;
}

// The incidence table for the Data tab: one row per stored time where any
// curve steps (the failure times), each mode's chance and any mode's.
export function incidenceRows(result) {
  const c = result?.curves || {};
  const xs = c.x || [];
  const names = (result?.causes || []).map((k) => k.name);
  const out = [];
  let prev = null;
  xs.forEach((x, i) => {
    const vals = names.map((n) => c.cif?.[n]?.[i] ?? null);
    const any = c.all?.[i] ?? null;
    const key = [...vals, any].join("|");
    if (key !== prev && (any || vals.some(Boolean))) out.push({ x, modes: vals, any });
    prev = key;
  });
  return out;
}

// The regression by mode in words, one line per mode: { mode, lines: [...] }.
export function effectsByMode(regression, level = LEVEL_TEXT) {
  if (!regression?.coefficients?.length) return [];
  const by = new Map();
  for (const c of regression.coefficients) {
    if (!by.has(c.cause)) by.set(c.cause, []);
    by.get(c.cause).push(c);
  }
  return [...by.entries()].map(([mode, rows]) => ({
    mode,
    lines: rows.map((c) => {
      const base = effectSentence(c, regression.ratio_label);
      if (!base) return { covariate: c.covariate, text: `${cap(mode)}: ${c.covariate}, no estimate` };
      const ci = c.ratio_ci?.[0] != null && c.ratio_ci?.[1] != null
        ? ` (${formatNumber(c.ratio_ci[0])} to ${formatNumber(c.ratio_ci[1])}, ${level} two-sided)` : "";
      return { covariate: c.covariate, text: `${cap(mode)}: ${base}${ci}`, p: c.p_value ?? null };
    }),
  }));
}

// The incidence curves as a table for "Download CSV": one row per time the
// curves step, each mode's chance of failing from it by then with its band,
// then any mode's. The header names the band's level and side, so the file
// says what its numbers are: [[header…], [row…], …].
export function incidenceCsv(result) {
  const c = result?.curves || {};
  const xs = c.x || [];
  const names = (result?.causes || []).map((k) => k.name);
  const level = ciPct(result);
  const u = result?.unit ? ` (${result.unit})` : "";
  const band = (what) => [`${what}: lower, ${level} two-sided`, `${what}: upper, ${level} two-sided`];
  const header = [`Time${u}`];
  for (const n of names) header.push(`${n}: chance of failing from it`, ...band(n));
  header.push("Any mode: chance of failing", ...band("Any mode"));
  const rows = [header];
  let prev = null;
  xs.forEach((x, i) => {
    const cells = [];
    for (const n of names) cells.push(csvValue(c.cif?.[n]?.[i]), csvValue(c.lower?.[n]?.[i]), csvValue(c.upper?.[n]?.[i]));
    cells.push(csvValue(c.all?.[i]), csvValue(c.all_lower?.[i]), csvValue(c.all_upper?.[i]));
    const key = cells.join("|");
    if (key !== prev) rows.push([csvTime(x), ...cells]);
    prev = key;
  });
  return rows;
}

// The time by which 10% of units have failed (B10), from any mode and from
// each mode, read off the curves as the Calculator's "Time to a chance"
// does: [{ mode, time, lower, bound, level, top, last }], any mode first.
export function bLives(result, p = 0.1) {
  const modes = [ANY_MODE, ...(result?.causes || []).map((k) => k.name)];
  return modes.map((mode) => ({ mode, ...timeToChance(result, mode, p) }));
}

// The B10 now and with each mode eliminated, the longest first: [{ label, cause (null for now), b_life,
// lower, confidence }]. A row that couldn't be fitted is left out (the panel says why).
export function eliminatedRows(result) {
  const now = result?.eliminated_now;
  return [
    now && { ...now, label: "As now", cause: null },
    ...(result?.eliminated || []).map((r) => ({ ...r, label: `No ${r.cause.toLowerCase()}` })),
  ].filter((r) => r && r.b_life != null).sort((a, b) => b.b_life - a.b_life);
}

// "Life by mode" as a table to download: each mode's own Weibull, every mode together as now, then
// each mode eliminated: its scale, shape and B10, with the bounds the page gives them.
export function livesCsv(result) {
  const u = result?.unit ? ` (${result.unit})` : "";
  const two = `${levelPct(0.9)} two-sided`;
  const bound = result?.own_lives?.find((r) => r.confidence)?.confidence ?? 0.9;
  const header = ["Life", "Failures", `Scale${u}`, `Scale: lower, ${two}`, `Scale: upper, ${two}`, "Shape", `Shape: lower, ${two}`,
    `Shape: upper, ${two}`, `B10${u}`, `B10: lower, ${levelPct(bound)} one-sided`, "Note"];
  const line = (label, r) => {
    const p = (name) => (r.params || []).find((x) => x.name === name);
    const cells = (name) => [csvValue(p(name)?.value ?? r[name]), csvValue(p(name)?.ci?.[0]), csvValue(p(name)?.ci?.[1])];
    return [label, r.failures ?? "", ...cells("alpha"), ...cells("beta"), csvValue(r.b_life), csvValue(r.lower), r.reason || r.gain_reason || ""];
  };
  return [
    header,
    ...(result?.own_lives || []).map((r) => line(`${cap(r.cause)}, as if the only mode`, r)),
    ...(result?.eliminated_now ? [line("As now, every mode", result.eliminated_now)] : []),
    ...(result?.eliminated || []).map((r) => line(`No ${r.cause.toLowerCase()}`, r)),
  ];
}
