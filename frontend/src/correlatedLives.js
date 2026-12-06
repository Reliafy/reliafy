// Correlated lives (two or more lives of one unit, joined by a copula): the fit
// options the Model step builds, what stops a fit before it's sent, the times typed
// into the joint-reliability calculator and its answer as labelled tiles. Pure
// functions, so `node --test` covers them (backend/correlated_lives.py does the maths).
import { formatBound, formatNumber, formatPercent } from "./format.js";

// A chance to three significant figures ("75.8%", "72.6%").
export const pct3 = (v) => formatPercent(v, { sig: 3 });

export const CORRELATED_ID = "correlated_lives";
export const MAX_LIVES = 6;
export const DEFAULT_MARGIN = "weibull";

// The fit option for the server: the other lives (the first is the reading's x and c),
// each life's distribution and the copula. ``opts`` is the Model step's state:
// { lives: [{ x, c }], margins: [ids], copula }.
export function correlatedOption(opts) {
  const o = opts || {};
  const lives = (o.lives || []).filter((l) => l?.x).map((l) => ({ x: l.x, ...(l.c ? { c: l.c } : {}) }));
  const n = lives.length + 1;
  const margins = Array.from({ length: n }, (_, k) => (o.margins || [])[k] || DEFAULT_MARGIN);
  return { lives, margins, copula: o.copula || "best" };
}

// The families a number of lives can take: Frank, Clayton, Gumbel and Joe join two lives only.
export const familiesFor = (families, nLives) =>
  (families || []).filter((f) => f.max_lives == null || nLives <= f.max_lives);

// What stops a correlated-lives fit, in words (null when nothing does): it needs a
// second life, each life its own column and its own status column.
export function correlatedProblem(opts, mapping) {
  const o = opts || {};
  const m = mapping || {};
  if (!m.x) return "Correlated lives need the first life's time column in the reading.";
  const lives = (o.lives || []).filter((l) => l?.x);
  if (!lives.length) return "Choose the column of the second life.";
  const cols = [m.x, ...lives.map((l) => l.x)];
  if (new Set(cols).size !== cols.length) return "Each life needs its own column.";
  const status = [m.c, ...lives.map((l) => l.c)].filter(Boolean);
  if (new Set(status).size !== status.length) return "Each life needs its own status column.";
  if (status.some((s) => cols.includes(s))) return "A status column can't also be a life's time column.";
  if (cols.length > MAX_LIVES) return `At most ${MAX_LIVES} lives in one fit.`;
  return null;
}

// The calculator's typed times: one number of zero or more per life, else what to fix.
export function parseJointTimes(texts, names = []) {
  const at = [];
  for (let k = 0; k < names.length; k += 1) {
    const t = String((texts || [])[k] ?? "").replace(/,/g, "").trim();
    const v = Number(t);
    if (!t || !Number.isFinite(v)) return { error: `Enter a time for ${names[k] || `life ${k + 1}`}.` };
    if (v < 0) return { error: `The time for ${names[k] || `life ${k + 1}`} can't be negative.` };
    at.push(v);
  }
  return { at };
}

// The joint-reliability answer as labelled tiles (at most four): the joint reliability with its
// 90% one-sided lower bound, the chance every life has failed by its time ("Both fail by t", the
// joint CDF) with its 90% one-sided upper bound, and what each would be if the lives were unrelated
// (the products). Each life's own figures are eachLifeRows'. An older answer without the joint
// failure keeps the earlier tiles (the product, then each life's own reliability).
export function jointTiles(answer, lives = [], unit = "") {
  if (!answer) return [];
  const u = unit ? ` ${unit}` : "";
  const at = (answer.at || []).map((t, k) => `${lives[k]?.column || `life ${k + 1}`} ${formatNumber(t)}${u}`).join(", ");
  const joint = { label: "Joint reliability", value: pct3(answer.reliability),
    hint: formatBound(answer.reliability, { lower: answer.lower }, { side: "lower", fmt: pct3 }) || undefined,
    title: at };
  const product = { label: "Product of each life's reliability", value: pct3(answer.independent) };
  if (answer.all_fail == null) {
    const each = (answer.each || []).map((r, k) => ({ label: `${lives[k]?.column || `Life ${k + 1}`} reliability`, value: pct3(r) }));
    return [joint, product, ...each].slice(0, 4);
  }
  const n = (answer.at || answer.each || []).length;
  return [
    joint,
    { label: `${n > 2 ? "All" : "Both"} fail by t`, value: pct3(answer.all_fail),
      hint: formatBound(answer.all_fail, { upper: answer.all_fail_upper }, { side: "upper", fmt: pct3 }) || undefined,
      title: at },
    product,
    { label: "Product of each life's failure probability", value: pct3(answer.all_fail_independent) },
  ];
}

// Each life on its own at its time, for the rows under the tiles: { life, at, reliability, failure }.
// Empty for an older answer, whose tiles still carry each life's reliability.
export function eachLifeRows(answer, lives = [], unit = "") {
  if (!answer || answer.all_fail == null) return [];
  const u = unit ? ` ${unit}` : "";
  return (answer.each || []).map((r, k) => ({
    life: lives[k]?.column || `Life ${k + 1}`,
    at: answer.at?.[k] == null ? "—" : `${formatNumber(answer.at[k])}${u}`,
    reliability: pct3(r),
    failure: r == null ? pct3(null) : pct3(1 - r),
  }));
}
