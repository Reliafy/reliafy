// "Fit a life model…" on the Modelling tab (Derryn, 9 Nov 2026: "'From history' needs to include
// the class and Bayesian"): which data (this position's history, the class's pooled history, or
// both: this position's with the class's as the prior) and which method (a plain fit, or with a
// prior: the class's history, a saved model, numbers you know or a B10 you believe). These are the
// dialog's rules and the request it sends; the arithmetic is the server's (fit_life.py).

import { baselineOf, priorEntryError, priorNames } from "./bayesUpdate.js";
import { formatNumber, formatRange } from "./format.js";

export const DATA_CHOICES = [
  { value: "position", label: "This position's history" },
  { value: "class", label: "The class's pooled history" },
  { value: "both", label: "Both: this position's, with the class's as a prior" },
];
export const METHOD_CHOICES = [
  { value: "mle", label: "Plain fit" },
  { value: "bayes", label: "With a prior" },
];
export const PRIOR_CHOICES = [
  { value: "class", label: "The class's history" },
  { value: "model", label: "A saved model" },
  { value: "library", label: "A library record" },
  { value: "params", label: "Numbers I know" },
  { value: "around", label: "Numbers, each with its own range or spread" },
  { value: "b10", label: "A B10 I believe" },
];

// The numbers typed under one kind of prior, for the other that asks for the same ones: nothing is typed twice.
// The changes to make to the state (none where there's nothing to carry).
export function carryNumbers(s, kind) {
  const dist = s.distribution === "best" ? "weibull" : s.distribution;
  const names = (AROUND_PARAMS[dist] || []).map(([k]) => k);
  if (kind === "around") {
    const typed = names.filter((k) => num(s.params?.[k]) != null && !s.around?.[k]?.about);
    return typed.length ? { around: { ...s.around, ...Object.fromEntries(typed.map((k) => [k, { ...s.around?.[k], about: s.params[k] }])) } } : {};
  }
  if (kind === "params") {
    const typed = names.filter((k) => num(s.around?.[k]?.about) != null && !s.params?.[k]);
    return typed.length ? { params: { ...s.params, ...Object.fromEntries(typed.map((k) => [k, s.around[k].about])) } } : {};
  }
  return {};
}

// Trust (a weight or a width) applies where the prior is evidence or numbers; around/between and a
// B10 state their own ranges.
export const showsTrust = (kind) => ["class", "model", "params"].includes(kind);

// "Numbers, each with its own range or spread": the rows for each distribution (a parameter left empty is
// the data's alone; an exponential's by its mean life or its rate).
export const AROUND_PARAMS = {
  weibull: [["alpha", "Characteristic life (alpha)"], ["beta", "Shape (beta)"]],
  exponential: [["mean", "Mean life"], ["failure_rate", "Failure rate"]],
  lognormal: [["mu", "mu (log of the median)"], ["sigma", "sigma (spread)"]],
};
// A maker's uncertainty is often one number, the standard deviation of the parameter's natural log ("a
// spread of 0.3 on the log scale"): the 90% range it means, value × e^(±1.645 × spread). mu is a log already,
// so its range is mu ± 1.645 × spread.
export const AROUND_BY = [
  { value: "bounds", label: "Two bounds" },
  { value: "spread", label: "A spread on the log scale" },
];
const Z90 = 1.6448536269514722;
export function spreadBounds(name, about, spread) {
  const v = num(about), s = num(spread);
  if (!Number.isFinite(v) || !(s > 0) || v == null || (name !== "mu" && !(v > 0))) return null;
  return name === "mu" ? [v - Z90 * s, v + Z90 * s] : [v * Math.exp(-Z90 * s), v * Math.exp(Z90 * s)];
}
const aroundDist = (s) => (s.distribution && s.distribution !== "best" ? s.distribution : "weibull");
const num = (v) => (v === "" || v == null ? null : Number(v));

// The rows typed, as the server takes them ({name: {about?, between: [lo, hi]}}); null with a
// problem in words.
export function aroundParams(s) {
  const out = {};
  for (const [name, label] of AROUND_PARAMS[aroundDist(s)]) {
    const r = s.around?.[name] || {};
    if (s.aroundBy === "spread") {
      if (num(r.about) == null && num(r.spread) == null) continue;
      const between = spreadBounds(name, r.about, r.spread);
      if (!between) return { problem: `Give ${label} its value and a spread above 0, or leave it empty.` };
      out[name] = { about: num(r.about), between };
      continue;
    }
    const about = num(r.about), lo = num(r.lo), hi = num(r.hi);
    if (about == null && lo == null && hi == null) continue;
    if (lo == null || hi == null || !Number.isFinite(lo) || !Number.isFinite(hi)) return { problem: `Give ${label} both bounds, or leave it empty.` };
    if (!(lo < hi)) return { problem: `For ${label}, the low bound must be below the high one.` };
    if (about != null && !(lo < about && about < hi)) return { problem: `For ${label}, “about” must lie between the bounds.` };
    out[name] = { ...(about != null ? { about } : {}), between: [lo, hi] };
  }
  if (aroundDist(s) === "exponential" && out.mean && out.failure_rate) return { problem: "Give the mean life or the failure rate, not both." };
  if (!Object.keys(out).length) return { problem: "Give at least one parameter's bounds (the others are left to the data)." };
  return { params: out };
}

// The Data dropdown's options, each with its counts where they're known.
export function dataOptions({ positionCounts = null, cls = null, hasClass = true } = {}) {
  const tail = (c) => (c ? ` (${countsWords(c)})` : "");
  return [
    { value: "position", label: `This position's history${tail(positionCounts)}` },
    ...(hasClass ? [
      { value: "class", label: `The class's pooled history${cls ? ` (${cls.positions} position${cls.positions === 1 ? "" : "s"}, ${countsWords(cls)})` : ""}` },
      { value: "both", label: "Both: this position's, with the class's as a prior" },
    ] : []),
  ];
}

// The method and prior the data choice allows: Both is always with the class's history as the
// prior; the class's pooled history as the data can't also be the prior.
export function effective(s) {
  if (s.data === "both") return { method: "bayes", priorKind: "class" };
  if (s.method !== "bayes") return { method: "mle", priorKind: null };
  const priorKind = s.data === "class" && s.priorKind === "class" ? "model" : s.priorKind || "class";
  return { method: "bayes", priorKind };
}

// The prior choices offered for the data chosen.
export const priorChoices = (data) => PRIOR_CHOICES.filter((p) => !(data === "class" && p.value === "class"));

// Why the dialog can't ask yet (null once it can).
export function problem(s) {
  const { method, priorKind } = effective(s);
  if (method === "bayes" && s.distribution === "best" && (priorKind === "class")) return "“Best of” is for a plain fit: choose a distribution.";
  if (method === "bayes" && priorKind === "around") return aroundParams(s).problem || null;
  if (method === "bayes" && priorKind === "library") {
    if (!s.recordId) return "Pick a library record.";
    if (s.libMissing?.length) return `Give the record's ${s.libMissing.join(", ")}.`;
    const lo = num(s.libShape?.lo), hi = num(s.libShape?.hi);
    if ((lo != null || hi != null) && !(lo > 0 && hi > lo)) return "The shape's bounds must be low < high, both above 0.";
    return null;
  }
  if (method === "bayes" && priorKind !== "class" && !baselineOf({ ...s, kind: priorKind })) {
    const typed = priorKind === "params" && priorNames(s.distribution).map((k) => priorEntryError(k, s.params?.[k], s.unit)).find(Boolean);
    if (typed) return typed;
    return priorKind === "model" ? "Pick the model to use as the prior." : priorKind === "params"
      ? "Give the prior's numbers." : "Give the B10 with the values you'd be surprised under and over.";
  }
  return null;
}

// The request: {data, method, prior?, distribution, trust?, failure_mode_ids, exclude, age?}.
export function bodyOf(s) {
  const { method, priorKind } = effective(s);
  const out = { data: s.data, method, distribution: s.distribution || "weibull", failure_mode_ids: s.modes || [],
    exclude: [...(s.exclude || [])] };
  if (method === "bayes") {
    out.trust = s.trust || "guide";
    out.prior = priorKind === "class" ? { kind: "class" }
      : priorKind === "around" ? { kind: "around", distribution: aroundDist(s), unit: s.unit, params: aroundParams(s).params || {} }
        : priorKind === "library" ? { kind: "library", record_id: s.recordId,
          ...(s.libCov && Object.keys(s.libCov).length ? { covariates: s.libCov } : {}),
          ...(aroundDist(s) !== "exponential" && num(s.libShape?.lo) > 0 && num(s.libShape?.hi) > 0
            ? { shape: [num(s.libShape.lo), num(s.libShape.hi)] } : {}) }
        : { kind: priorKind, ...(baselineOf({ ...s, kind: priorKind }) || {}) };
  }
  if (Number(s.age) > 0) out.age = Number(s.age);
  return out;
}

// A plain fit of the class's pooled history (no prior, nothing left out, one distribution named)
// can be saved as the class's own model, which every position of the class can then take (From
// the class…) and which the class's forecast uses; anything else is this position's alone.
export function savesForClass(s, positionClass) {
  return !!(positionClass && s.data === "class" && effective(s).method === "mle" && !(s.exclude || new Set()).size
    && s.distribution && s.distribution !== "best");
}

// The preview's key: whenever the request (or what's missing) changes.
export const previewKey = (s) => JSON.stringify({ body: bodyOf(s), problem: problem(s) });

// The Data choices as the dialog's chips (short: the grid's label says "Data").
export const DATA_CHIPS = [
  { value: "position", label: "This position", title: "This position's own history" },
  { value: "class", label: "The class", title: "Every position of the same class, pooled" },
  { value: "both", label: "Both", title: "This position's history, with the class's other positions' history as a prior" },
];

// The method's one line, the result pane's subtitle.
export const METHOD_LINE = {
  mle: "Maximum likelihood: the numbers that make the data most likely, with 90% confidence bounds.",
  bayes: "Bayesian: the prior moved by the data, with 90% credible intervals.",
  MPP: "Probability plot: a straight line through the points on probability paper, as drawn by hand. No bounds on the B-lives.",
  MPS: "Maximum product spacing: the numbers that space the data most evenly along the curve.",
  MSE: "Mean square error: the curve closest to the data's own estimate, by least squares.",
  MOM: "Method of moments: the distribution's mean and spread matched to the data's.",
};

// "For": every failure of the position, one mode by name, or "3 of 8 picked".
export function forWords(modes = [], picked = []) {
  if (!picked.length || !modes.length) return "All failures of this position";
  if (picked.length === 1) return modes.find((m) => m.id === picked[0])?.text || "1 picked";
  return `${picked.length} of ${modes.length} picked`;
}

// The history's one-line summary: "2 failures, 1 suspension".
export function countsWords(counts) {
  if (!counts) return "";
  const f = counts.failures || 0;
  const s = counts.suspensions || 0;
  return `${f} failure${f === 1 ? "" : "s"}, ${s} suspension${s === 1 ? "" : "s"}`;
}

// A history row as the table shows it: when (the day it ended, or began if still running),
// what happened, its age in the result's unit, and failure or suspension. With no life yet (fitted
// today) a fit can't count it (none).
export function historyRow(r, unit = "") {
  const u = String(unit || "").toLowerCase();
  const n = (v) => formatNumber(v, { sig: 4 });
  const age = r.c === 2 ? formatRange(r.xl, r.xr, n) : n(r.x);
  const what = r.c === 1 ? (r.status === "removed" ? "Removed" : "Still running") : (r.failure_mode || "Failed");
  const none = !((r.c === 2 ? r.xr : r.x) > 0);
  return { none, when: r.to || r.from || "", what: [what, r.item, r.position].filter(Boolean).join(" · "), age: `${age}${u ? ` ${u}` : ""}`,
    kind: none ? "Not counted yet" : r.c === 1 ? "Suspension" : "Failure" };
}

// A refusal's words as shown: the distribution named as everywhere else in the
// app ("a plain weibull fit" → "a plain Weibull fit"), the server's id
// otherwise left as it came.
export function refusalWords(text) {
  return String(text ?? "").replace(/\b(plain|a|an) (weibull|exponential|lognormal|normal|gamma|gumbel|logistic|loglogistic|beta|uniform)( fit| model)\b/g,
    (_, pre, d, post) => `${pre} ${d[0].toUpperCase()}${d.slice(1)}${post}`);
}

// The link a refusal offers: a plain fit that can't be done switches to a fit with a prior.
export const refusalSwitch = (method) => (method === "mle" ? { to: "bayes", label: "Fit with a prior instead" } : null);

// What a library record as the prior means for the distribution chosen, in one line.
export function libraryPriorWords(distribution, record = null) {
  if (record?.kind === "life") {
    const bounded = (record.params || []).some((p) => Array.isArray(p.ci));
    return `A snapshot of a saved ${record.family || ""} model: the fit is in its family and unit, each parameter about its value`
      + (bounded ? ", between the record's bounds." : ", within about 30% (the record has no bounds).");
  }
  const lead = rateWords(record);
  if (distribution === "weibull" || distribution === "lognormal") {
    return `${lead}The record gives a failure rate: for this distribution it's a prior on the mean life (one over the rate), `
      + `with the ${distribution === "weibull" ? "shape" : "spread"} between the bounds below (0.5 to 5 if left empty). `
      + "The B10 and the other lives follow from the two.";
  }
  const conjugate = !record || (record.kind === "rate" && /^gamma/i.test(String(record.distribution || "")));
  return lead + (conjugate
    ? "On an exponential the record's distribution is the prior exactly (conjugate: worked out in closed form)."
    : "On an exponential the record's rate, 90% between its 5% and 95% values, is the prior on the failure rate.")
    + " The B10 follows from it.";
}

// What a rate record's numbers mean as a life, so its scale can be checked before it's used: a
// chance per demand needs the demands a year to become a rate; a rate per hour is said as the mean
// life it implies ("3.47e-8 per hour is a mean life of about 2.88e7 hours, 3,290 years").
export function rateWords(record) {
  if (!record || record.kind === "life") return "";
  if (record.kind === "per_demand") {
    return "The record is a chance of failing per demand, not a life: give how many demands a year below and it "
      + "becomes a failure rate (per calendar hour), then a prior on life. ";
  }
  const rate = Number(record.mean);
  if (!(rate > 0) || !/hour/i.test(String(record.units || ""))) return "";
  const hours = 1 / rate;
  const clock = /calendar/i.test(String(record.units)) ? " (calendar)" : /running|operat/i.test(String(record.units)) ? " (running)" : "";
  return `Its mean rate, ${formatNumber(rate)} per hour${clock}, is a mean life of about ${formatNumber(hours)} hours `
    + `(${formatNumber(hours / 8766)} years): check that's the scale you expect for this part. `;
}

// The form as it opens: `start` (what the opener chose for it: Refit…, a library record from
// Use as a prior…) and `link`, the row a refit replaces (its failure modes kept).
export function initialFit(start = {}, link = null) {
  return {
    data: start.data || "position", method: start.method || "mle", priorKind: start.priorKind || "class",
    modelId: start.modelId || null, distribution: start.priorKind === "library" ? "exponential" : "weibull", trust: "guide", unit: "hours",
    params: {}, b10: {}, shape: {}, around: {}, recordId: start.recordId || null, libShape: {},
    // The library record's covariates (a pipe's length, the clock...) and the labels of those still needed.
    libCov: start.covariates || {}, libMissing: [],
    modes: (link?.failure_modes || []).map((f) => f.id), exclude: new Set(), age: "",
  };
}

// The fit's own choices, in a form that compares: blanks dropped (a number typed and cleared
// again is no change), sets and lists sorted. The age asked about is a question, not the fit.
function settled(v) {
  if (v instanceof Set) return settled([...v]);
  if (Array.isArray(v)) return [...v].map(settled).sort();
  if (v && typeof v === "object") {
    const out = {};
    for (const k of Object.keys(v).sort()) {
      const x = settled(v[k]);
      if (x === "" || x == null || (typeof x === "object" && !Array.isArray(x) && !Object.keys(x).length)) continue;
      out[k] = x;
    }
    return out;
  }
  return typeof v === "string" ? v.trim() : v;
}

// Has anything in the fit been changed since it opened? Leaving it for another row asks
// "Discard this fit?" only then.
export function fitChanged(opened, now) {
  // libMissing is worked out from the record's covariates, not chosen.
  const { age: _a, libMissing: _m, ...a } = opened || {};
  const { age: _b, libMissing: _n, ...b } = now || {};
  return JSON.stringify(settled(a)) !== JSON.stringify(settled(b));
}

// The pane's heading: what it does, then the position it's for.
export const fitTitle = (link = null, start = {}) => (start?.update ? "Update with new failures" : link ? "Refit the life model" : "Fit a life model");

// A model row as the prior of a fit (its ⋯ "Update with new failures…" / "Update with this
// position's history…"): {start, link}. An earlier fit with a prior (role bayesian) is updated in
// place: its own prior kept, the position's history now, the row replaced. Any other Weibull,
// exponential or lognormal model starts a new fit with it as the prior.
export function priorFrom(row) {
  const start = { method: "bayes", priorKind: "model", modelId: row.model_id };
  return row.role === "bayesian" ? { start: { ...start, update: true }, link: row } : { start, link: null };
}

// What the fit pane opens with: what the opener chose (`seed`), else, on a reload, the row named in
// the address (?fit=<position>&prior=<row>) as its prior; null while the rows are still being read.
export function fitPreset(seed = null, from = null, rows = null) {
  if (seed) return { start: seed.start || {}, link: seed.link || null };
  if (!from) return { start: {}, link: null };
  if (!rows) return null;
  const row = rows.find((l) => l.id === from);
  return row ? priorFrom(row) : { start: {}, link: null };
}

// An earlier update as the prior brings its own prior with it, so how much to trust it isn't asked:
// the preview says so (trust "kept"); before it answers, an update opened on its own row.
export function keepsOwnPrior(s, start = {}, preview = null) {
  if (preview) return preview.trust?.id === "kept";
  return !!start?.update && effective(s).priorKind === "model" && s.modelId === start.modelId;
}
