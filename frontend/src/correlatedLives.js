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

// The times asked for, in words for a label: "4,000 hours" when every life has the same one, else
// each in the lives' order, "1,669.8 and 2,982.4 hours".
export function timesWords(at, unit = "") {
  const t = (at || []).map((v) => formatNumber(v, { sig: 5 }));
  if (!t.length) return "t";
  const words = t.every((v) => v === t[0]) ? t[0] : `${t.slice(0, -1).join(", ")} and ${t[t.length - 1]}`;
  return unit ? `${words} ${unit}` : words;
}

// The times in the model page's address, so a copied link opens on them: one number when every life has
// the same time ("4000"), else one per life ("1000,2000"). ``timesOfAddress`` reads it for ``n`` lives:
// null when it isn't that.
export const addressOfTimes = (at) => ((at || []).every((v) => v === at[0]) ? String(at[0]) : at.join(","));
export function timesOfAddress(text, n) {
  if (!text) return null;
  const at = String(text).split(",").map((v) => (v.trim() ? Number(v) : NaN));
  if (at.some((v) => !Number.isFinite(v) || v < 0)) return null;
  if (at.length === 1) return Array.from({ length: n }, () => at[0]);
  return at.length === n ? at : null;
}

// The answer as labelled tiles (at most four), the times in each label: the chance every life survives
// its time with its 90% one-sided lower bound, the chance every life has failed by its time (the joint
// CDF) with its 90% one-sided upper bound, and each beside what it would be if the lives were unrelated
// (the products). Each life's own figures are eachLifeRows'. An older answer without the joint failure
// has the first two, then each life's own reliability.
export function jointTiles(answer, lives = [], unit = "") {
  if (!answer) return [];
  const n = (answer.at || answer.each || []).length;
  const all = n > 2 ? "All" : "Both";
  const when = timesWords(answer.at, unit);
  const survive = { label: `${all} survive to ${when}`, value: pct3(answer.reliability),
    hint: formatBound(answer.reliability, { lower: answer.lower }, { side: "lower", fmt: pct3 }) || undefined };
  const apart = { label: `${all} survive, if unrelated`, value: pct3(answer.independent) };
  if (answer.all_fail == null) {
    const each = (answer.each || []).map((r, k) => ({ label: `${lives[k]?.column || `Life ${k + 1}`} reliability`, value: pct3(r) }));
    return [survive, apart, ...each].slice(0, 4);
  }
  return [
    survive,
    apart,
    { label: `${all} fail by ${when}`, value: pct3(answer.all_fail),
      hint: formatBound(answer.all_fail, { upper: answer.all_fail_upper }, { side: "upper", fmt: pct3 }) || undefined },
    { label: `${all} fail, if unrelated`, value: pct3(answer.all_fail_independent) },
  ];
}

// Where each copula ties the lives together most (guide: correlated-lives). Kept by family, not sent with the
// fit, so a model saved before has it too.
const STRONGEST = {
  gaussian: "evenly, early and late", student_t: "at both ends, early and late", frank: "evenly, less at the ends",
  clayton: "early failures", gumbel: "long lives", joe: "long lives",
  clayton_survival: "long lives", gumbel_survival: "early failures", joe_survival: "early failures",
};
export const strongestLink = (copula) => STRONGEST[copula?.id] || null;

// What the data themselves show at those times, as rows beside the model's chances: in how many units every
// life was still running after its time, and in how many every life had failed by it. A unit is unknown when a
// life stopped being watched before its time (and nothing else settles it); units unknown leave the share out,
// which would be wrong either way. [] when the rows can't be counted: some not sent, or standing for several units.
export function seenInData(result, at) {
  const p = result?.pairs;
  const lives = result?.lives || [];
  if (!p?.x?.length || p.x.length !== (at || []).length || p.drawn !== p.rows || p.rows !== result.n) return [];
  if (lives.some((l) => l.failures + l.running !== result.n)) return []; // failed at an unknown time before the one given
  const seen = { survived: 0, survivedUnknown: 0, failed: 0, failedUnknown: 0 };
  for (let i = 0; i < p.rows; i += 1) {
    const past = p.x.map((x, k) => (x[i] > at[k] || (p.running[k][i] && x[i] >= at[k]) ? true : p.running[k][i] ? null : false));
    if (past.every((v) => v === true)) seen.survived += 1;
    else if (!past.includes(false)) seen.survivedUnknown += 1;
    if (past.every((v) => v === false)) seen.failed += 1;
    else if (!past.includes(true)) seen.failedUnknown += 1;
  }
  const all = lives.length > 2 ? "All" : "Both";
  const row = (label, count, unknown) => ({ label, count: `${formatNumber(count)} of ${formatNumber(p.rows)}`,
    share: unknown ? `${formatNumber(unknown)} not known` : pct3(count / p.rows) });
  return [row(`${all} survived`, seen.survived, seen.survivedUnknown), row(`${all} failed`, seen.failed, seen.failedUnknown)];
}

// The distributions tried for each life that asked for Best, for a table: { life, name, aic, delta, chosen }.
export const livesCompared = (result) => (result?.lives || []).flatMap((l) =>
  (l.compared || []).map((t) => ({ life: l.column, name: t.name, aic: t.aic, delta: t.delta_aic, chosen: !!t.chosen })));

// Every parameter of the model for the Data tab's list: each life's, by its column, then the copula's.
export function everyParameter(result) {
  const lives = (result?.lives || []).flatMap((life) =>
    (life.params || []).map((p) => ({ name: `${life.column} ${p.name}`, value: p.value, ci: p.ci })));
  return [...lives, ...(result?.copula?.params || []).map((p) => ({ name: `copula ${p.name}`, value: p.value, ci: p.ci }))];
}

// The charts a model has (one saved before Dec 2026 has the first only), as the switch's options, each
// with its card's title.
export function jointViews(result) {
  const r = result || {};
  const all = (r.lives || []).length > 2 ? "All" : "Both";
  return [
    r.curve?.x?.length && { value: "survive", label: `${all} survive`, title: "Every life surviving to the same time" },
    r.curve?.all_fail?.length && { value: "fail", label: `${all} fail`, title: "Every life failed by the same time" },
    r.pairs?.x?.length > 1 && { value: "pairs", label: "Each unit", title: "One life against another, a dot for each unit" },
  ].filter(Boolean);
}

// The units for the chart of life ``across`` against life ``up``: those where both failed, and those where
// one or both was still running (drawn at how long it had run).
export function pairPoints(pairs, across = 0, up = 1) {
  const out = { failed: { x: [], y: [] }, running: { x: [], y: [] } };
  (pairs?.x?.[across] || []).forEach((v, i) => {
    const to = pairs.running?.[across]?.[i] || pairs.running?.[up]?.[i] ? out.running : out.failed;
    to.x.push(v);
    to.y.push(pairs.x[up]?.[i]);
  });
  return out;
}

// Each life on its own at its time, for the rows under the tiles: { life, at, reliability, failure }.
// Empty for an older answer, whose tiles still carry each life's reliability.
export function eachLifeRows(answer, lives = []) {
  if (!answer || answer.all_fail == null) return [];
  return (answer.each || []).map((r, k) => ({
    life: lives[k]?.column || `Life ${k + 1}`,
    at: answer.at?.[k] == null ? "—" : formatNumber(answer.at[k], { sig: 5 }),
    reliability: pct3(r),
    failure: r == null ? pct3(null) : pct3(1 - r),
  }));
}
