// Plain-words helpers for a fitted recurrent-event model (#65): parameter
// names in full, the growth shape with its range, a rate with its unit, and
// the model's family. Labelled numbers only: no reading of the outcome. Pure functions, so `node --test` covers them.
import { formatBound, formatCount, formatNumber, formatPercentDecimals, formatRange, formatWithUnit, roundSig } from "./format.js";
import { ciLevelOf, ciPct, levelPct } from "./levels.js";
import { checkFigure } from "./modelChecks.js";
import { apart, systemNoun } from "./systemNames.js";

// "Hours" → "hour", for "per hour"; any other unit as written, lower case.
export function perUnit(unit) {
  const u = String(unit || "").trim().toLowerCase();
  if (!u) return "";
  return /^(seconds|minutes|hours|days|weeks|months|years|cycles|kilometres|miles|operations|rounds)$/.test(u)
    ? u.slice(0, -1)
    : u;
}

// Each model's parameters by their plain names. ``time``: in the model's time
// unit; ``rate``: per unit time; ``pct``: a repair's effectiveness.
const NAMES = {
  crow_amsaa: { alpha: ["Scale α", "time"], beta: ["Shape β"] },
  duane: { alpha: ["Growth shape α"], b: ["Rate constant b"] },
  hpp: { lambda: ["Failure rate λ", "rate"] },
  cox_lewis: { alpha: ["Log-rate intercept α"], beta: ["Log-linear slope β", "rate"] },
  // Software reliability growth: a, the faults expected in all; b, the rate each is found at.
  goel_okumoto: { a: ["Faults expected in all a"], b: ["Rate each fault is found b", "rate"] },
  yamada_delayed_s: { a: ["Faults expected in all a"], b: ["Rate faults are found b", "rate"] },
  inflection_s: { a: ["Faults expected in all a"], b: ["Rate faults are found b", "rate"],
    psi: ["Inflection ψ (faults found only once others are fixed)"] },
  musa_okumoto: { lambda0: ["Failure rate at the start λ₀", "rate"], theta: ["Drop in the rate per failure θ"] },
  renewal: { alpha: ["Scale α", "time"], beta: ["Shape β"], q: ["Share of age kept q (a repair restores 1 − q)"],
    rho: ["Repair efficiency ρ"] },
  g1: { alpha: ["Scale α", "time"], beta: ["Shape β"], q: ["Gap factor q"] },
};

// The model's family: "nhpp" (minimal repair), "regression" (covariates) or
// "renewal" (imperfect repair). Results saved before #65 carry none.
export const familyOf = (r) => r?.family || "nhpp";

// The renewal model's parameters are its distribution's (time between failures).
const RENEWAL_NAMES = {
  weibull: { alpha: ["Scale α", "time"], beta: ["Shape β"] },
  lognormal: { mu: ["Log-mean μ"], sigma: ["Log-spread σ"] },
  gamma: { alpha: ["Shape α"], beta: ["Rate β", "rate"] },
  exponential: { failure_rate: ["Failure rate λ", "rate"] },
};

function namesFor(r) {
  const id = r?.model?.id;
  if (id === "g1") return NAMES.g1;
  if (id === "renewal") return RENEWAL_NAMES[r?.renewal?.dist || "weibull"] || RENEWAL_NAMES.weibull;
  if (familyOf(r) === "renewal") {
    // ARI's own parameters are its baseline's.
    return id === "ari" ? { ...NAMES[r.baseline?.id || "crow_amsaa"], rho: NAMES.renewal.rho } : NAMES.renewal;
  }
  if (familyOf(r) === "regression") return NAMES[r.baseline?.id || "crow_amsaa"] || {};
  return NAMES[id] || NAMES.crow_amsaa;
}

// A parameter's plain label, its unit included: "Scale α (hours)".
export function paramLabel(r, name) {
  const spec = namesFor(r)[name];
  const unit = String(r?.unit || "").trim().toLowerCase();
  if (!spec) return name;
  if (spec[1] === "time" && unit) return `${spec[0]} (${unit})`;
  if (spec[1] === "rate" && unit) return `${spec[0]} (per ${perUnit(unit)})`;
  return spec[0];
}

// A rate parameter shown per 1,000 (or 10,000…) units of time when it is
// small, so it never reads in scientific notation: an HPP rate of 9.81e-4 per
// hour is "0.981 per 1,000 hours". { label, value, ci, scale }.
export function scaledParam(r, p) {
  const spec = namesFor(r)[p?.name];
  const v = Number(p?.value);
  let k = 1;
  if (spec?.[1] === "rate" && Number.isFinite(v) && v !== 0) {
    while (Math.abs(v) * k < 0.1 && k < 1e9) k *= 10;
    if (k > 1 && k < 1000) k = 1000;
  }
  if (k === 1) return { label: paramLabel(r, p.name), value: p.value, ci: p.ci, scale: 1 };
  const unit = String(r?.unit || "").trim().toLowerCase();
  const per = `per ${formatCount(k)} ${unit || "time units"}`;
  return {
    label: `${spec[0]} (${per})`,
    value: v * k,
    ci: Array.isArray(p.ci) ? p.ci.map((c) => (c == null ? c : c * k)) : p.ci,
    scale: k,
  };
}

// A failure rate in words, per 1,000 (or 10,000…) units of time when it is
// small, never in scientific notation: 9.821e-4 per hour reads
// { value: "0.9821", per: "per 1,000 hours" }. ``unit`` is plural ("hours").
export function rateScale(rate) {
  const v = Number(rate);
  let k = 1;
  if (Number.isFinite(v) && v !== 0) {
    while (Math.abs(v) * k < 0.1 && k < 1e9) k *= 10;
    if (k > 1 && k < 1000) k = 1000;
  }
  return k;
}

export function rateWords(rate, unit, sig = 4, k = rateScale(rate)) {
  const v = Number(rate);
  const u = String(unit || "").trim();
  if (rate == null || !Number.isFinite(v)) return { value: "—", per: "", k: 1 };
  const per = k === 1
    ? (u ? `per ${u.replace(/s$/, "")}` : "")
    : `per ${formatCount(k)} ${u || "time units"}`;
  return { value: formatNumber(v * k, { sig }), per, k };
}

// Shape first: the reading turns on it. The restoration parameter leads an
// imperfect-repair model.
const ORDER = ["q", "rho", "beta", "alpha", "b", "lambda"];
export function orderedParams(r) {
  const params = [...(r?.params || [])];
  if (familyOf(r) === "nhpp" && r?.model?.id === "crow_amsaa") {
    return params.sort((a, b) => ORDER.indexOf(a.name) - ORDER.indexOf(b.name));
  }
  if (familyOf(r) === "renewal") return params.sort((a, b) => ORDER.indexOf(a.name) - ORDER.indexOf(b.name));
  return params;
}

// An interval as "1.44–2.95"; null when it has no finite bounds (a fit that
// gives no interval).
export const ciText = (ci, sig = 3) => (ci && Number.isFinite(ci[0]) && Number.isFinite(ci[1])
  ? formatRange(ci[0], ci[1], (n) => formatNumber(n, { sig })) : null);

// A value (already written as text) with its two-sided interval, in a sentence:
// "β 1.35 (1.02 to 1.8, 90% two-sided)"; the text alone without one.
const withCi = (text, ci, level, fmt = (n) => formatNumber(n, { sig: 3 })) =>
  formatBound(text, { lower: ci?.[0], upper: ci?.[1] }, { level, form: "sentence", fmt });

// The growth parameter's symbol, as the parameter table names it (Duane's
// shape is its α).
const growthSymbol = (r) => (r?.model?.id === "duane" || (familyOf(r) === "regression" && r?.baseline?.id === "duane")
  ? "α" : r?.growth_basis?.symbol || "β");

// The growth shape with its range, no reading (what it means is in the guide):
// "β 1.35 (1.02 to 1.8, 90% two-sided)". Null when the model has no growth parameter.
export function growthReading(r) {
  const b = r?.growth_basis;
  if (!b || b.estimate == null) return null;
  const sym = growthSymbol(r);
  const est = formatNumber(b.estimate, { sig: 3 });
  let what;
  if (b.ci && ciText(b.ci)) what = withCi(`${sym} ${est}`, b.ci, ciLevelOf(r));
  else what = `${sym} ${est}${r.from_params ? " (built from parameters, no range)" : " (this fit gives no range)"}`;
  return { title: "Shape of the failure rate", text: what };
}

// A rate ratio as words for a chip: "×2.2", "×0.85".
// A small effect keeps a third figure (×1.03, not ×1).
const ratioSig = (v) => (Math.abs(v - 1) < 0.1 ? 3 : 2);
export const ratioText = (v) => (v == null ? "—" : `×${formatNumber(v, { sig: ratioSig(v) })}`);
export const ratioCiText = (ci) =>
  ci ? `${formatNumber(ci[0], { sig: ratioSig(ci[0]) })}–${formatNumber(ci[1], { sig: ratioSig(ci[1]) })}` : null;

// A percentage of a fraction, whole numbers: 0.793 → "79%".
export const pct = (v) => (v == null || !Number.isFinite(v) ? "—" : `${Math.round(v * 100)}%`);

// A share with its sign and enough digits to tell it from 0%: −0.14 → "−14%",
// −0.005 → "−0.5%".
export function signedPct(v) {
  if (v == null || !Number.isFinite(v)) return "—";
  const p = Math.abs(v * 100);
  const t = p >= 10 ? Math.round(p) : roundSig(p, 2);
  return `${v < 0 && t !== 0 ? "−" : ""}${t}%`;
}

// A restored share kept inside 0%–100%, saying so when it was clipped:
// "0% (clipped; unclipped −14%)". The Python export prints the unclipped value.
export function clippedPct(v) {
  if (v == null || !Number.isFinite(v)) return "—";
  const kept = Math.min(Math.max(v, 0), 1);
  return kept === v ? pct(v) : `${pct(kept)} (clipped; unclipped ${signedPct(v)})`;
}

// A repair's restored share's interval as shown: a share runs from 0% (as bad
// as old) to 100% (as good as new), so the range is shown inside those ends,
// each clipped end labelled with its unclipped value (the parameter table and
// the Python export keep it as fitted), and an end the interval reaches (or
// passes) is named in words. "0% (clipped; unclipped −14%) to 70%, reaching
// as bad as old". null without one.
export function restoresRange(rest) {
  const ci = rest?.effectiveness_ci;
  if (!ci || !Number.isFinite(ci[0]) || !Number.isFinite(ci[1])) return null;
  const top = rest?.parameter === "rho" && /failure rate/.test(rest?.what || "") ? "the most a repair can remove" : "as good as new";
  const lo = Math.min(Math.max(ci[0], 0), 1);
  const hi = Math.min(Math.max(ci[1], 0), 1);
  const old = ci[0] <= 0;
  const fresh = ci[1] >= 1;
  const reach = old && fresh ? `from as bad as old to ${top}` : old ? "reaching as bad as old" : fresh ? `reaching ${top}` : "";
  const text = `${clippedPct(ci[0])} to ${clippedPct(ci[1])}`;
  return { lo, hi, text, reach, words: `${text}${reach ? `, ${reach}` : ""}` };
}

// A bound's method by name, as said beside it: the headline and the Calculator
// use the same words.
export function boundMethodName(method) {
  return method === "crow" ? "Crow's exact method (MIL-HDBK-189C)"
    : method === "lr" ? "the likelihood-ratio method"
    : method === "chi_square" ? "the exact (chi-square) method" : "the Wald (delta) method";
}

// Which side and method each bound on a repairable model's page is, in
// words: the parameters' intervals (two-sided), and the MTBF's "≥" (one-sided,
// the demonstrated MTBF) with its method. [sentences].
export function boundsWords(r) {
  const lv = ciPct(r);
  const out = [];
  const params = r?.params || [];
  if (params.some((p) => p.ci)) {
    out.push(r.bounds_method === "lr"
      ? `Parameter, failure rate and faults intervals are ${lv} two-sided, by the likelihood ratio; the number of faults is a whole number, and an interval with no upper limit says the data don't rule out any number.`
      : r.bounds_method === "chi_square" ? `The rate's interval is ${lv} two-sided, exact (chi-square).`
      : `Parameter intervals are ${lv} two-sided, from the fit's information (Wald; a positive parameter's on the log scale).`);
    const q = params.find((p) => p.ci && p.ci_method === "lr");
    if (q) {
      out.push(`${paramLabel(r, q.name).split(" (")[0]}'s interval is a profile-likelihood one, so it can run past 0 or 1; `
        + "the restored share beside it is shown between 0% and 100%.");
    }
  }
  const dm = r?.demonstrated_mtbf;
  if (dm?.lower != null) {
    const how = boundMethodName(dm.method);
    out.push(`MTBF now's "at least" is a ${levelPct(dm.confidence || 0.9)} one-sided lower bound (the demonstrated MTBF), by ${how}; `
      + `its ${lv} interval is two-sided.`);
  }
  return out;
}

// "This is 1.7× the longest record in the data (11,800 hours): ..." for an
// answer past the end of the data (the server's ``beyond_data``). ``unit`` in
// words ("hours").
export function beyondDataWords(beyond, unit = "") {
  if (!beyond?.data_end) return null;
  const end = `${endNumber(beyond.data_end)}${unit ? ` ${unit}` : ""}`;
  // Not "1×": an answer a little past the end is said to be just that.
  const past = beyond.times < 1.05 ? "just past" : `${formatNumber(beyond.times, { sig: 2 })}×`;
  return `This is ${past} the longest record in the data (${end}). The data stop `
    + "there, so the answer assumes the fitted trend carries on unchanged past them.";
}

// How long a unit that's never renewed is costed over: "3 intervals (2,840 days)" where it's a whole number of
// them, else the time alone.
export function horizonWords(horizon, interval, unit = "") {
  const times = Number(horizon) / Number(interval);
  const whole = Math.round(times);
  return whole >= 2 && Math.abs(times - whole) < 0.01 ? `${whole} intervals (${formatWithUnit(horizon, unit)})` : formatWithUnit(horizon, unit);
}

// An optimal interval's 90% range from the fit: "18,500 hours to no upper limit"; null without one.
export function intervalRangeText(range, unit = "") {
  const [lo, hi] = range?.ci || [];
  if (lo == null) return null;
  return `${formatWithUnit(lo, unit)} to ${hi != null ? formatWithUnit(hi, unit) : "no upper limit"}`;
}

// What the data are: "4 systems, 30 failures".
export function dataText(r) {
  if (r?.n_systems == null) return null;
  const f = r.n_events === 1 ? "1 failure" : `${formatCount(r.n_events ?? 0)} failures`;
  if (r.trials?.blocks?.length) return `${f} in ${formatCount(r.end_of_observation)} trials, ${formatCount(r.trials.blocks.length)} blocks`;
  const sub = r.subset;
  if (sub?.systems?.length) {
    const of = sub.of ? ` of ${formatCount(sub.of)}` : "";
    const s = sub.systems.length === 1 ? `${sub.systems[0]} alone (1${of} systems)` : `${sub.systems.length}${of} systems`;
    return `${s}, ${f}`;
  }
  const s = r.n_systems === 1 ? "1 system" : `${formatCount(r.n_systems)} systems`;
  return `${s}, ${f}`;
}

// Where each system's record ends (``termination.ends``: [{end, systems}],
// most systems first), so a cut-short record is visible: "every system to
// 1,096 days", or "6 systems to 1,096 days; CV-03-GB to 995 days". Many
// different ends: their range. Null when the fit doesn't say.
export function recordEndsText(ends, r) {
  if (!Array.isArray(ends) || !ends.length) return null;
  const at = (v) => endWords(v, r);
  if (ends.length === 1) {
    return ends[0].systems.length === 1 ? `${ends[0].systems[0]} to ${at(ends[0].end)}` : `every system to ${at(ends[0].end)}`;
  }
  if (ends.length > 3) {
    const all = ends.map((g) => g.end);
    return `each system to its own end of record, from ${at(Math.min(...all))} to ${at(Math.max(...all))}`;
  }
  const who = (g) => (g.systems.length <= 2 ? g.systems.join(" and ") : `${g.systems.length} systems`);
  return ends.map((g) => `${who(g)} to ${at(g.end)}`).join("; ");
}

// The link that fits some of a saved model's systems by themselves: the new
// repairable model flow, started from the model's data and settings.
export function fitSystemsHref(modelId, systems = []) {
  const q = new URLSearchParams({ from: modelId });
  systems.forEach((s) => q.append("system", s));
  return `/models/recurrent/new?${q}`;
}

// An end of record in full ("215,270 hours", never "215,000"): rounded, it can
// fall before the last failure, which reads as an error in the data.
export const endNumber = (v) => formatNumber(v, { sig: 10 });
export const endWords = (v, r) => `${endNumber(v)}${unitWord(r) ? ` ${unitWord(r)}` : ""}`;

// How the record ends, said on every fit to data: "time-terminated at 1,000
// hours" (an end of test or end of record was given) or "record ends at the
// last failure (940 hours): failure-terminated". A fit saved before this was said
// shows it only when its warning tells (null otherwise).
export function terminationText(r) {
  if (!r || r.from_params || r.trials) return null; // trials are counted, not timed: their record has no end to say
  const term = r.termination
    || ((r.warnings || []).some((w) => w.id === "no_record_end") ? { kind: "failure", end: r.end_of_observation } : null);
  if (!term) return null;
  const at = term.end != null && Number.isFinite(term.end) ? endWords(term.end, r) : null;
  const one = r.n_systems === 1;
  if (term.source === "inspections") {
    return `counts at inspections: each system to its last inspection${at ? ` (the latest ${at})` : ""}`;
  }
  if (term.kind === "time") {
    const ends = recordEndsText(term.ends, r);
    if (ends) return `time-terminated: ${ends}`;
    if (!at) return "time-terminated";
    return one ? `time-terminated at ${at}` : `time-terminated: each system to its end of record (the latest ${at})`;
  }
  if (one) return `record ends at the last failure${at ? ` (${at})` : ""}: failure-terminated`;
  return "each system's record ends at its last failure: failure-terminated";
}

// ---- The model frame (components/model/) ------------------------------------
//
// A repairable model's page has the shared frame's tabs, those that apply:
//   failures  Failures over time: the MCF with the fitted curve [All | By cause]
//   effects   Effects: what changes the failure rate (covariate models only)
//   calc      Calculator: expected failures, failure rate and MTBF
//   plan      Plan ahead [Next failure | Release time | Growth projection | Overhaul interval | Overhaul and replace]
//   diag      Diagnostics: the trend, growth and fit checks (a fit to data)
//   data      Data: what it was fitted to, and every parameter

export const REC_TAB_LABELS = {
  failures: "Failures over time",
  effects: "Effects",
  calc: "Calculator",
  plan: "Plan ahead",
  diag: "Diagnostics",
  data: "Data",
};

export const PLAN_LABELS = { reach: "MTBF and target", next: "Next failure", release: "Release time", projection: "Growth projection", overhaul: "Overhaul interval",
  replace: "Overhaul and replace" };

// What each view gives you, in a line, for "Use this model" (RepairableNextSteps.jsx).
export const PLAN_STEPS = {
  reach: ["Check it against a target", "When its MTBF, or a trial's reliability, reaches the figure you need."],
  next: ["See when each system fails next", "Each system's next failure from where it is now, with its range."],
  release: ["Find when to stop testing", "The cheapest time to release, from the cost of testing and of a fault found in use."],
  projection: ["Project the growth", "Failures expected from here if the trend carries on, against a target."],
  overhaul: ["Find the best overhaul interval", "How long to run between overhauls for the lowest cost, from a repair's cost and an overhaul's."],
  replace: ["Plan overhauls and a replacement", "How often to overhaul, and after how many to replace, when an overhaul doesn't make it as good as new."],
};

const isTrialsClock = (r) => String(r?.unit || "").trim().toLowerCase() === "trials";

// Whether the model was fitted to event data (not built from parameters).
export const fittedToData = (r) => !r?.from_params && !!r?.mcf?.observed?.x?.length;

// The Plan ahead views that apply: each system's next failure (imperfect
// repair), and on a saved model (``modelId``) the growth projection (data
// models) and the overhaul interval (minimal repair). [{ value, label }].
// ``unsaved``: a fit not saved yet (the wizard's result), offered the saved
// model's views too, each asking for the save first (SWR-J03: Plan ahead only
// appeared after saving, with no hint it would).
// A fleet whose failures come more often with age asks when to overhaul, so that comes first, even when its
// record is too short to be sure of the trend (a shape of 1.83 on eight failures); a growth test's is the projection.
export function planViews(r, { modelId: savedId = null, paramsOnly = false, unsaved = false } = {}) {
  const modelId = savedId || (unsaved ? "unsaved" : null);
  const projection = modelId && !paramsOnly && !r?.from_params && "projection";
  // A software growth model's failures only slow down: no overhaul to time.
  const overhaul = modelId && familyOf(r) === "nhpp" && !isSoftwareGrowth(r) && "overhaul";
  // Overhaul every X, replace after N (Strategy › Overhaul and replace, the same tool): beside the overhaul interval.
  const replace = overhaul && "replace";
  // A software growth Poisson process (not a fault-count model): the cheapest time to stop testing.
  const release = modelId && isSoftwareGrowth(r) && !r?.fault_count && "release";
  // The MTBF against time and when it gets to a target: a rate that changes with time, so not a constant one.
  const reach = modelId && familyOf(r) === "nhpp" && !r?.fault_count && r?.model?.id !== "hpp" && "reach";
  const worse = r?.growth === "deteriorating" || (r?.growth === "stable" && r?.growth_basis?.estimate > r?.growth_basis?.no_trend);
  const ids = [
    familyOf(r) === "renewal" && (r?.next_failure?.units || []).length > 0 && "next",
    release,
    // Blocks of success or failure trials have no modes to project from and nothing to overhaul.
    ...(r?.trials ? [reach] : worse ? [overhaul, replace, projection, reach] : [reach, projection, overhaul, replace]),
  ].filter(Boolean);
  return ids.map((value) => ({ value, label: value === "reach" && isTrialsClock(r) ? "Reliability and target" : PLAN_LABELS[value] }));
}

// The tabs of a repairable model's page, in order: [{ id, label }].
export function recurrentTabs(r, ctx = {}) {
  const ids = [
    "failures",
    familyOf(r) === "regression" && (r?.coefficients || []).length > 0 && "effects",
    // A fault-count model's answers are on its Faults card; the Calculator reads a Poisson process.
    !r?.fault_count && "calc",
    planViews(r, ctx).length > 0 && "plan",
    fittedToData(r) && "diag",
    "data",
  ].filter(Boolean);
  // Success or failure trials open on the reliability of each block, not on failures against time.
  return ids.map((id) => ({ id, label: id === "failures" && r?.trials ? "Reliability by block" : REC_TAB_LABELS[id] }));
}

// The tabs' ids before the frame (and their old names), to the tab that holds
// them now and the view inside it.
const REC_ALIASES = {
  mcf: ["failures", "all"], cause: ["failures", "cause"], "by cause": ["failures", "cause"],
  cov: ["effects"], covariates: ["effects"],
  reach: ["plan", "reach"], target: ["plan", "reach"], next: ["plan", "next"], "next failure": ["plan", "next"], release: ["plan", "release"], "release time": ["plan", "release"],
  overhaul: ["plan", "overhaul"], projection: ["plan", "projection"], replace: ["plan", "replace"], "growth projection": ["plan", "projection"],
  gof: ["diag"], stats: ["diag"], trend: ["diag"], diagnostics: ["diag"], calculator: ["calc"],
};

// ``{ tab, view }``: the tab to open for what a link asks (an id, an old id
// or a name), else the first; ``view`` the switch inside it an old id meant.
export function resolveRecurrentTab(tabs, wanted) {
  if (!tabs?.length) return { tab: null, view: null };
  const w = String(wanted || "").trim().toLowerCase();
  const [id, view = null] = REC_ALIASES[w] || [w];
  const hit = tabs.find((t) => t.id === id || t.label.toLowerCase() === id);
  return hit ? { tab: hit.id, view } : { tab: tabs[0].id, view: null };
}

const sig3 = (v) => formatNumber(v, { sig: 3 });
const unitWord = (r) => String(r?.unit || "").trim().toLowerCase();
const withUnitR = (v, r) => `${sig3(v)}${unitWord(r) ? ` ${unitWord(r)}` : ""}`;

// Success or failure trials (the clock counts trials): the failures a trial are its chance of failing,
// so the reliability is what's left of 1. { value, ci } as fractions, or null for any other clock, or a
// rate that isn't a chance. ``failures`` over ``trials``; ``ci`` the two-sided range of the failures.
export function trialsReliability(unit, failures, trials = 1, ci = null) {
  const p = Number(failures) / Number(trials);
  if (String(unit || "").trim().toLowerCase() !== "trials" || failures == null || !(p >= 0 && p <= 1)) return null;
  const ok = ci && Number.isFinite(ci[0]) && Number.isFinite(ci[1]);
  return { value: 1 - p, ci: ok ? [Math.max(0, 1 - ci[1] / trials), Math.max(0, 1 - ci[0] / trials)] : null };
}
const share = (v) => formatPercentDecimals(v, { decimals: 1 });
export const trialsRange = (t) => (t?.ci ? `${share(t.ci[0])}–${share(t.ci[1])}` : null);
export const trialsShare = (t) => (t ? share(t.value) : null);

// "MTBF now 323 hours (at least 230, 90% one-sided)": the instantaneous MTBF at the end of
// the data, with the demonstrated lower bound (or the interval, 90% two-sided).
export function mtbfWords(r) {
  if (r?.mtbf == null || !Number.isFinite(r.mtbf)) return null;
  const trial = (r.rates_by_group || []).length ? null : trialsReliability(r.unit, r.rocof, 1, r.rocof_ci);
  if (trial) {
    const range = trial.ci ? ` (${share(trial.ci[0])} to ${share(trial.ci[1])}, ${ciPct(r)} two-sided)` : "";
    return `reliability ${r.from_params ? "at the horizon" : "now"} ${share(trial.value)} a trial${range}`;
  }
  const dm = r.demonstrated_mtbf;
  const mtbfText = dm?.lower != null
    ? formatBound(withUnitR(r.mtbf, r), { lower: dm.lower }, { side: "lower", level: dm.confidence || 0.9, form: "sentence", fmt: sig3 })
    : withCi(withUnitR(r.mtbf, r), r.mtbf_ci, ciLevelOf(r));
  // A covariate model: each level's MTBF, not a made-up average system.
  const groups = (r.rates_by_group || []).filter((g) => g.mtbf != null);
  if (groups.length) {
    return `MTBF now ${groups.map((g) => `${g.label} ${withUnitR(g.mtbf, r)}`).join(", ")}`;
  }
  const who = r.rates_at ? ", at the fleet's average covariates" : "";
  return `MTBF ${r.from_params ? "at the horizon" : "now"} ${mtbfText}${who}`;
}

// The growth shape in a few words: "β 2.06 (1.44 to 2.95, 90% two-sided)".
function shapeWords(r) {
  const b = r?.growth_basis;
  if (!b || b.estimate == null) return null;
  // A small log-linear slope reads per 1,000 (or more) units of time.
  const d = scaledParam(r, { name: b.parameter, value: b.estimate, ci: b.ci });
  const per = d.scale > 1 ? ` per ${formatCount(d.scale)} ${unitWord(r) || "time units"}` : "";
  return `${growthSymbol(r)} ${withCi(`${formatNumber(d.value, { sig: 3 })}${per}`, ciText(d.ci) ? d.ci : null, ciLevelOf(r))}`;
}

// The same with the parameter's name before its symbol, for the line under a model's name.
function namedShape(r) {
  const words = shapeWords(r);
  const name = { cox_lewis: "log-linear slope", duane: "growth shape" }[r?.model?.id] || "shape";
  return words && `${name} ${words}`;
}

// The covariate with the largest effect: "site Inland: failures ×2.2 (1.37 to 3.4, 90% two-sided)", its
// range rounded as on the Effects tab.
function strongestCoefficient(r) {
  const rows = (r?.coefficients || []).filter((c) => c.ratio != null && c.ratio > 0);
  if (!rows.length) return null;
  const top = rows.reduce((a, b) => (Math.abs(Math.log(b.ratio)) > Math.abs(Math.log(a.ratio)) ? b : a));
  return `${top.name.replace(": ", " ")}: failures ${withCi(ratioText(top.ratio), top.ratio_ci, ciLevelOf(r))}`;
}

// One system's failures in each half of its record: whether they come closer together, as two counts to compare
// ("8 failures in the first half of the record, 15 in the second"). Null for a fleet: its records are averaged.
export function halvesWords(r) {
  const halves = r?.n_systems === 1 ? (r.trend_tests || []).find((t) => t.halves)?.halves : null;
  return halves ? `${formatCount(halves[0])} failure${halves[0] === 1 ? "" : "s"} in the first half of the record, ${formatCount(halves[1])} in the second` : null;
}

// The answer line under the model's name: the model, the shape, the rate
// now and the data, as short phrases. ``saved`` ends it.
// ``afterFirst``: the times count from the first failure (recurrentMapping.js fromFirstFailure), so the count is of
// those after it, and agrees with a list that has the first one too.
export function recurrentAnswer(r, { saved = null, afterFirst = false } = {}) {
  const parts = [];
  const add = (p) => p && parts.push(p);
  const fam = familyOf(r);
  if (fam === "renewal") {
    add(r.model?.name);
    const rest = r.restoration;
    if (rest?.effectiveness != null) {
      const verb = r.model?.id === "ari" ? "remove" : "restore";
      const what = r.model?.id === "ari" ? "of the rise in failure rate" : r.model?.id === "grp_ii" ? "of the age" : "of the age gained";
      const range = restoresRange(rest);
      add(`repairs ${verb} ${withCi(`${pct(Math.max(rest.effectiveness, 0))} ${what}`, range ? [range.lo, range.hi] : null, ciLevelOf(r), pct)}${range?.reach ? `, ${range.reach}` : ""}`);
    } else if (rest?.ratio != null) {
      add(`gap ratio ${withCi(ratioText(rest.ratio), rest.ratio_ci, ciLevelOf(r))}`);
    }
    const ren = r.renewal;
    if (ren?.mean_gap != null) {
      add(`mean time between failures ${formatBound(withUnitR(ren.mean_gap, r), { lower: ren.mean_gap_lower },
        { side: "lower", level: ren.level ?? 0.9, form: "sentence", fmt: sig3 })}`);
    }
    const soon = r.next_failure?.units?.[0];
    if (soon?.median != null) add(`next failure: ${soon.system} in about ${withUnitR(soon.median, r)} (median)`);
  } else {
    add(r?.model?.id === "hpp" || r?.baseline?.id === "hpp" ? "Constant failure rate" : r?.model?.name);
    add(fam === "regression" ? strongestCoefficient(r) : namedShape(r));
    if (r?.faults?.finite && r.faults.remaining != null && !r.trials) {
      add(`about ${withCi(`${formatNumber(r.faults.remaining, { sig: 3 })} faults left${r.faults.per_system ? " per system" : ""}`,
        ciText(r.faults.remaining_ci) ? r.faults.remaining_ci : null, ciLevelOf(r))}`);
    }
    // Different things (five parts, twelve months): each one's rate first, then the one rate of them all.
    const each = apartWords(r);
    add(each);
    const now = mtbfWords(r);
    add(each && now ? `all together: ${now}` : now);
  }
  const ranked = r?.selection?.candidates?.length;
  if (ranked) add(`chosen by Fit best: lowest ${r.selection.criterion_label || "AIC"} of ${ranked} models`);
  const data = dataText(r);
  add(r?.from_params ? "made from parameters" : data && afterFirst ? `${data} after the first` : data);
  if (!r?.from_params) add(terminationText(r));
  add(halvesWords(r));
  add(saved);
  return parts.filter(Boolean);
}

// ---- Diagnostics -------------------------------------------------------------

const pText = (p) => (p < 0.001 ? "p < 0.001" : `p = ${formatNumber(p, { sig: 2 })}`);

// "Is the failure rate changing?" from the Laplace and MIL-HDBK-189C trend
// tests (null hypothesis: a constant rate): each test's statistic and p-value.
// No verdict, no tone: the failures in each half of the record show which way. { words } or null.
const TREND_STAT = { laplace: "U", mil_hdbk_189c: "χ²" };
export function trendCheck(r) {
  const tests = (r?.trend_tests || []).filter((t) => t.p_value != null);
  if (!tests.length) return null;
  const rows = tests.map((t) => {
    const stat = Number.isFinite(t.statistic) ? `${TREND_STAT[t.id] || "statistic"} = ${formatNumber(t.statistic, { sig: 3 }).replace(/^-/, "−")}, ` : "";
    return `${t.test} trend test: ${stat}${pText(t.p_value)}`;
  });
  const halves = tests.find((t) => t.halves)?.halves;
  const split = halves
    ? ` Failures in the first half of ${r.n_systems > 1 ? "each record" : "the record"}: ${formatCount(halves[0])}; in the second half: ${formatCount(halves[1])}.` : "";
  return {
    words: `${rows.join("; ")}. Null hypothesis: a constant failure rate.${split}`,
  };
}

// Why there's no trend test: both tests read when each failure came.
export function trendMissing(r) {
  if (r?.panel) {
    return `No trend test: the Laplace and MIL-HDBK-189C tests need the time of each failure, and these are counted ${
      r.trials ? "a block of trials at a time" : "between inspections"}.`;
  }
  return r?.from_params ? "No trend test: this model was made from parameters, so there are no failures to test." : "No trend test for this model.";
}

// What AIC compares, under a table of growth models.
export const AIC_NOTE = "AIC, the fit for the number of parameters: lower fits better, and models under 2 apart fit about "
  + "equally well, so the data can’t choose between them.";

// The data's step, carried on flat to the end of the record: hours with no failure are data too, and a line that
// stops at the last failure reads as if they weren't there. The added end has no marker. { x, y, sizes }.
export function observedSteps(r, size = 5) {
  const obs = r?.mcf?.observed || {};
  const x = [...(obs.x || [])];
  const y = [...(obs.mcf || [])];
  const sizes = x.map(() => size);
  if (x.length && Number(r.end_of_observation) > x[x.length - 1]) {
    x.push(Number(r.end_of_observation));
    y.push(y[y.length - 1]);
    sizes.push(0);
  }
  return { x, y, sizes };
}

// A constant-rate model's own check, for its side card: the Laplace trend test's p, or null.
export function constantRateCheck(r) {
  const t = r?.model?.id === "hpp" ? (r.trend_tests || []).find((x) => x.id === "laplace" && x.p_value != null) : null;
  return t ? pText(t.p_value) : null;
}

// The Duane plot's points: the cumulative MTBF (time ÷ failures per system so
// far) against time, observed and fitted, both for log-log axes (positive
// values only). { observed: { x, y }, fitted: { x, y } }.
export function duanePoints(r) {
  const pick = (xs, ys) => {
    const x = [];
    const y = [];
    (xs || []).forEach((t, i) => {
      const n = ys?.[i];
      if (t > 0 && n > 0 && Number.isFinite(t / n)) { x.push(t); y.push(t / n); }
    });
    return { x, y };
  };
  const observed = pick(r?.mcf?.observed?.x, r?.mcf?.observed?.mcf);
  // The fitted curve over the data's own span: before the first failure its
  // cumulative MTBF runs off to infinity.
  const from = observed.x.length ? observed.x[0] : 0;
  const fitted = pick(r?.mcf?.fitted?.x, r?.mcf?.fitted?.mcf);
  const keep = fitted.x.map((t) => t >= from);
  return { observed, fitted: { x: fitted.x.filter((_, i) => keep[i]), y: fitted.y.filter((_, i) => keep[i]) } };
}

// The least-squares slope of log y on log x: the Duane growth rate (a rising
// cumulative MTBF, a positive slope, is reliability growth).
export function logSlope({ x, y }) {
  const pts = (x || []).map((v, i) => [Math.log(v), Math.log(y[i])]).filter(([a, b]) => Number.isFinite(a) && Number.isFinite(b));
  if (pts.length < 3) return null;
  const mx = pts.reduce((s, [a]) => s + a, 0) / pts.length;
  const my = pts.reduce((s, [, b]) => s + b, 0) / pts.length;
  const sxx = pts.reduce((s, [a]) => s + (a - mx) ** 2, 0);
  if (!sxx) return null;
  return pts.reduce((s, [a, b]) => s + (a - mx) * (b - my), 0) / sxx;
}

// "Is reliability growing?" as evidence: the model's growth shape with its
// range where it has one, and the slope of the data's Duane plot. No verdict:
// the analyst decides.
export function growingCheck(r) {
  const d = duanePoints(r);
  const slope = logSlope(d.observed);
  const line = logSlope(d.fitted);
  const minus = (v) => formatNumber(Math.abs(v) < 1e-9 ? 0 : v, { sig: 2 }).replace(/^-/, "−"); // a flat line's rounding error
  // Both slopes, so the straight line through the points isn't taken for the model's (−0.24 beside β 1.4).
  const slopeWords = slope == null ? ""
    : `Slope of this plot: ${minus(slope)} through the data${line == null ? "" : `, ${minus(line)} on the model's line${[r?.model?.id, r?.baseline?.id].includes("crow_amsaa") ? " (1 − β)" : ""}`}.`;
  const shape = growthReading(r)?.text;
  const words = [shape && `${shape}.`, slopeWords].filter(Boolean).join(" ");
  return words ? { words } : null;
}

// "Do the event times follow the model?" (Cramér-von Mises).
export function cvmCheck(r) {
  const c = r?.gof_test;
  if (!c) return null;
  if (c.p_value == null) return { figure: null, words: c.reason || "Not computed for this fit." };
  // The test's statistic and p-value, for the card's head; the words are the numbers only.
  const boot = c.n_boot ? `, ${c.n_boot} bootstrap samples` : "";
  return { figure: checkFigure({ symbol: "W²", statistic: c.statistic, p: c.p_value, fmtP: pText }), words: `Cramér-von Mises ${pText(c.p_value)}${boot}.` };
}

// The chance of ``k`` or more events from a Poisson count with mean ``mu``.
export function poissonUpperTail(k, mu) {
  if (!(mu > 0) || !(k > 0)) return 1;
  // 1 − P(X ≤ k − 1), the terms summed in logs so a large mean doesn't overflow.
  let term = Math.exp(-mu);
  let below = 0;
  for (let j = 0; j < Math.ceil(k); j++) {
    below += term;
    term *= mu / (j + 1);
  }
  return Math.min(1, Math.max(0, 1 - below));
}

// "Does any system fail more than the model expects?" from each system's
// failures against the model's expectation over its own window: the counts,
// and the chance of that many or more from a Poisson count (a p-value, and the
// level it would take across this many systems). No verdict.
export function systemsCheck(r) {
  const rows = r?.system_residuals || [];
  if (rows.length < 2) return null;
  const top = rows[0];
  const n = Math.max(rows.length, Number(r?.n_systems) || 0);
  const p = poissonUpperTail(top.failures, top.expected);
  const what = `${formatNumber(top.failures)} failures where the model expects ${formatNumber(top.expected, { sig: 2 })}`;
  const pw = p < 0.001 ? "p < 0.001" : `p = ${formatNumber(p, { sig: 2 })}`;
  return {
    rows,
    words: `Largest excess: ${top.system}, ${what} (${pw}; Bonferroni 5% level for ${n} systems: `
      + `${formatNumber(0.05 / n, { sig: 2 })}).`,
    covers: systemsCovered(r),
  };
}

// Which systems a repairable fit counts: with every one of them failing, the data is a failure log and any system
// that never failed is missing from it, so each one's expected failures (and the rate a system) are too high.
// { text, missing } (missing: some may be left out), or null where the data names systems with no failures.
export function systemsCovered(r) {
  const rows = r?.system_rates || r?.system_residuals || [];
  const free = Number(r?.event_free?.n) || 0;
  if (free) {
    return { missing: false,
      text: `${formatCount(rows.length)} systems with a row in the data and ${formatCount(free)} more with no failures.` };
  }
  if (rows.length < 2 || r?.subset || rows.some((s) => !(Number(s.failures) > 0))) return null;
  return { missing: true,
    text: `It counts only the ${formatCount(rows.length)} systems that failed. Any that never did aren't in the data, and without them the model expects too many failures of each.` };
}

// Each system by itself (``system_rates``): its failures, how long it was watched, its own rate with the exact
// interval of a constant rate, and its Laplace trend test, all in one scale so they compare down the column. The
// systems added by number are one row. { rows, unit, per }, or null.
export function systemRates(r) {
  const list = r?.system_rates || [];
  if (!list.length) return null;
  const unit = String(r.unit || "").trim().toLowerCase();
  const top = Math.max(...list.map((s) => Number(s.rate) || 0));
  const { k, per } = rateWords(top, unit, 3);
  // Units of one kind: the highest rate first (a table in a report shows its first rows). Parts and months keep the
  // file's order.
  const shown = apart(r) ? list : [...list].sort((a, b) => b.rate - a.rate);
  const rows = shown.map((s) => ({
    system: s.system, failures: s.failures, time: s.time,
    rate: formatNumber(s.rate * k, { sig: 3 }),
    range: ciText([s.ci[0] * k, s.ci[1] * k], 3),
    p: s.p_value ?? null, halves: s.halves || null,
  }));
  return { rows, unit, per, free: Number(r.event_free?.n) || 0 };
}

// "failure rate by part 0.147 to 0.359 per 1,000 flight hours": the lowest and the highest, for the answer line.
export function apartWords(r) {
  if (!apart(r)) return null;
  const s = systemRates(r);
  const by = [...r.system_rates].map((x, i) => ({ v: Number(x.rate), shown: s.rows[i].rate })).sort((a, b) => a.v - b.v);
  return `failure rate by ${systemNoun(r)} ${by[0].shown} to ${by.at(-1).shown} ${s.per}`;
}

// The chart's points: each system's rate with its range, and the average of all of them together (their failures over
// their time), on the table's scale. Null with fewer than two systems, or more than a chart can name.
export function ratePoints(r) {
  const list = r?.system_rates || [];
  if (list.length < 2 || list.length > 24) return null;
  const unit = String(r.unit || "").trim().toLowerCase();
  const { k, per } = rateWords(Math.max(...list.map((s) => Number(s.rate) || 0)), unit, 3);
  const free = Number(r.event_free?.n) || 0;
  const time = list.reduce((sum, s) => sum + Number(s.time), 0) + free * Number(list[0].time);
  return {
    per, names: list.map((s) => String(s.system)),
    rate: list.map((s) => s.rate * k), lo: list.map((s) => s.ci[0] * k), hi: list.map((s) => s.ci[1] * k),
    words: list.map((s) => `${formatCount(s.failures)} in ${formatNumber(s.time, { sig: 6 })}, ${ciText([s.ci[0] * k, s.ci[1] * k], 3)}`),
    all: (list.reduce((sum, s) => sum + Number(s.failures), 0) / time) * k,
  };
}

// The software reliability growth models (faults found in testing): their
// result carries ``faults``. Goel-Okumoto and the S-shaped ones have a
// finite number of faults; Musa-Okumoto's failures go on, only slower.
export const SOFTWARE_GROWTH = ["goel_okumoto", "yamada_delayed_s", "inflection_s", "musa_okumoto",
  "jelinski_moranda", "littlewood_verrall"];
export const isSoftwareGrowth = (r) => familyOf(r) === "nhpp" && SOFTWARE_GROWTH.includes(r?.model?.id);

// A software growth model's faults, when the model has no total number of
// faults: that factual state (the figures themselves are in the Faults card).
// { title, text }, or null.
export function faultsReading(r) {
  const f = r?.faults;
  if (!f || f.finite) return null;
  return { title: "Faults left", text: f.reason || "This model has no total number of faults." };
}

// A software growth model's expected failures N(t) and failure rate λ(t) in
// closed form, from its parameters (SurPyval's forms), so the Calculator
// reads them past the end of the test too. null for any other model.
export function growthCurve(r) {
  // (Jelinski-Moranda and Littlewood-Verrall aren't Poisson processes: no Calculator curve.)
  if (!isSoftwareGrowth(r) || r.fault_count) return null;
  return growthForm(r.model.id, Object.fromEntries((r.params || []).map((q) => [q.name, Number(q.value)])));
}

// One model's N(t) and λ(t) from its parameters by name.
export function growthForm(id, p) {
  if (id === "goel_okumoto" && p.a > 0 && p.b > 0) {
    return { mcf: (t) => -p.a * Math.expm1(-p.b * t), rocof: (t) => p.a * p.b * Math.exp(-p.b * t) };
  }
  if (id === "yamada_delayed_s" && p.a > 0 && p.b > 0) {
    return { mcf: (t) => p.a * (1 - (1 + p.b * t) * Math.exp(-p.b * t)), rocof: (t) => p.a * p.b * p.b * t * Math.exp(-p.b * t) };
  }
  if (id === "inflection_s" && p.a > 0 && p.b > 0 && p.psi > -1) {
    return {
      mcf: (t) => (p.a * -Math.expm1(-p.b * t)) / (1 + p.psi * Math.exp(-p.b * t)),
      rocof: (t) => { const e = Math.exp(-p.b * t); return (p.a * p.b * (1 + p.psi) * e) / ((1 + p.psi * e) ** 2); },
    };
  }
  if (id === "musa_okumoto" && p.lambda0 > 0 && p.theta > 0) {
    return { mcf: (t) => Math.log1p(p.lambda0 * p.theta * t) / p.theta, rocof: (t) => p.lambda0 / (1 + p.lambda0 * p.theta * t) };
  }
  return null;
}

// The prediction check's rows, as the table shows them: [{ id, name,
// predicted, steps, delta, u, y }] (each distance with its 5% critical value
// and whether it is past it), highest prequential likelihood first. null
// without a result.
export function predictionRows(p) {
  if (!p?.rows?.length) return null;
  return p.rows.map((row) => ({
    id: row.id, name: row.name, predicted: row.predicted, steps: p.steps, failedReason: row.failed_reason,
    // A result kept before models were left out of the score has no "scored": its delta says.
    delta: row.delta, scored: row.scored ?? row.delta != null,
    u: row.u_distance == null ? null : { d: row.u_distance, crit: row.u_critical, beyond: row.u_beyond, side: row.u_side },
    y: row.y_distance == null ? null : { d: row.y_distance, crit: row.y_critical, beyond: row.y_beyond },
  }));
}

// What the check found, as labelled facts: { finding, steps }. ``finding`` names the highest likelihood only
// where models were scored: with no step they shared, the first row is only the first listed.
export function predictionWords(p) {
  const rows = predictionRows(p);
  if (!rows) return null;
  const top = rows.find((r) => r.scored && r.delta === 0);
  const out = rows.filter((r) => !r.scored).map((r) => r.name);
  const steps = `Predictions from failure ${p.start + 1} of ${p.failures}.`;
  return {
    finding: top ? `Highest prequential likelihood: ${top.name}` : "No likelihood to compare: too few predictions the models share",
    steps: top
      ? `${steps} Likelihoods compared over the ${formatNumber(p.common)} steps ${out.length ? "the models scored all" : "every model"} predicted.${out.length ? ` Not scored, too few predictions: ${out.join(", ")}.` : ""}`
      : steps,
  };
}

// Whether the prediction check applies: a saved fit to one stream of failure
// times (not counts at inspections) with a software growth model or Crow-AMSAA.
export function predictionCheckApplies(r) {
  if (!r || r.from_params || r.data_layout === "panel" || r.n_systems !== 1) return false;
  return familyOf(r) === "nhpp" && (SOFTWARE_GROWTH.includes(r.model?.id) || r.model?.id === "crow_amsaa")
    && (r.n_events ?? 0) >= 13;
}

// A covariate model's curve at the chosen covariate values against the fleet-average curve the
// results carry: a constant ratio (proportional intensity). The server's ``curve_ratio`` holds at
// any time; without it, its N(t) over the average curve's at t (``avgAtT``, null past the curve's
// last point). 1 when neither is known (ANA-RCE-10: the curve once fell back to the fleet average
// past the last failure).
export function covariateScale(server, avgAtT) {
  const r = Number(server?.curve_ratio);
  if (Number.isFinite(r) && r > 0) return r;
  const n = Number(server?.expected?.value);
  return n > 0 && avgAtT > 0 ? n / avgAtT : 1;
}

// The growth projection's three headline figures (TQE-J09). The demonstrated MTBF is the test
// time over the failures only without BC modes; with them it is Crow-AMSAA's at T with the
// bias-corrected shape, and is labelled so. Where the A and BC term came out negative and was
// taken as 0 (``limit``), the projected MTBF and growth potential are upper limits: "at most".
export function projectionStats(result, unit, fmt, fitted = null) {
  const u = unit ? ` (${unit})` : "";
  const crow = result?.demonstrated_basis === "crow_amsaa";
  const most = (part) => (result?.[part]?.at_most ? ", at most" : "");
  return [
    crow
      ? { label: `Demonstrated at T, shape corrected for bias${u}`, value: fmt(result?.demonstrated?.mtbf),
          hint: `Crow-AMSAA at T, as BC modes are fixed in the test.${fitted == null ? "" : ` The model’s MTBF now, ${fmt(fitted)}, uses the shape as fitted.`}` }
      : { label: `Average over the test${u}`, value: fmt(result?.demonstrated?.mtbf), hint: "Test time ÷ failures" },
    { label: `Projected MTBF${most("projected")}${u}`, value: fmt(result?.projected?.mtbf) },
    { label: `Growth potential${most("growth_potential")}${u}`, value: fmt(result?.growth_potential?.mtbf) },
  ];
}

// The time of the last step of a mean cumulative function (the last failure it counts), or null. The curve may run
// on flat to the end of the record.
// A band around a step is the spread between systems: one system has none (its bounds sit on the step).
export const hasSpreadBand = (r, mcf) => r?.n_systems !== 1 && !!mcf?.lower?.length && !!mcf?.upper?.length;

export function lastStep(mcf) {
  const x = mcf?.x || [];
  const y = mcf?.mcf || [];
  for (let i = y.length - 1; i >= 0; i -= 1) if (y[i] > (i ? y[i - 1] : 0)) return x[i];
  return null;
}
