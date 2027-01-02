// Plain names for SurPyval's parameters (#299, #311): "Scale α (hours)",
// "Failure rate λ (per hour)", "Shape β" — never `alpha` or `failure_rate`.
// Shared by the non-repairable model page's side panel and the block dialog's inputs.
import { MORE_PARAMS } from "./moreModels.js";
import { unitInText } from "./components/unitText.js";

// ``time``: the value is in the model's time unit; ``rate``: per unit time.
export const PARAMS = {
  // A Weibull's scale is η to engineers; SurPyval stores it as alpha.
  weibull: { alpha: ["Scale η", "time"], beta: ["Shape β"] },
  exponential: { failure_rate: ["Failure rate λ", "rate"] },
  normal: { mu: ["Mean μ", "time"], sigma: ["Std dev σ", "time"] },
  lognormal: { mu: ["Log-mean μ"], sigma: ["Log-std σ"] },
  gamma: { alpha: ["Shape α"], beta: ["Rate β", "rate"] },
  loglogistic: { alpha: ["Scale α", "time"], beta: ["Shape β"] },
  expo_weibull: { alpha: ["Scale α", "time"], beta: ["Shape β"], mu: ["Exponent μ"] },
  gumbel: { mu: ["Location μ", "time"], sigma: ["Scale σ", "time"] },
  gumbel_lev: { mu: ["Location μ", "time"], sigma: ["Scale σ", "time"] },
  logistic: { mu: ["Location μ", "time"], sigma: ["Scale σ", "time"] },
  rayleigh: { sigma: ["Scale σ", "time"] },
  ...MORE_PARAMS, // #179 / #72 / #63
};

// "Hours" → "hour" for "per hour"; any other unit as written.
export function singular(unit) {
  const u = unitInText(unit);
  return /^(seconds|minutes|hours|days|weeks|months|years|cycles|kilometres|miles|operations|rounds)$/.test(u)
    ? u.slice(0, -1)
    : u;
}

// A parameter's plain label with its unit: paramLabel("weibull", "alpha",
// "Hours") is "Scale α (hours)"; an unknown parameter keeps its own name.
export function paramLabel(distId, name, unit = "") {
  const spec = PARAMS[distId]?.[name];
  if (!spec) return name;
  const u = unit ? unitInText(unit) : "";
  const kind = spec[1];
  const suffix = kind === "time" && u ? ` (${u})` : kind === "rate" && u ? ` (per ${singular(unit)})` : "";
  return spec[0] + suffix;
}

// A fit option's extra quantity (the payload's ``extra_params``, named
// "gamma (offset)", "p (max fraction failing)", "f0 (failed at t=0)") in
// plain words: { label, value }. A share near zero reads "about 0", not
// "3.83e-9".
const EXTRA = {
  gamma: ["Offset γ: no failures before", "time"],
  p: ["Share that can ever fail, p", "share"],
  f0: ["Share failed at time 0, f₀", "share"],
  // Adjusted for conditions (model_adjust.py): this many times the original's hazard at every age.
  hr: ["Hazard ratio (times the original's hazard)", "ratio"],
};
export function extraParamView(name, value, unit, fmt, ci_ = null) {
  const key = String(name).split(" ")[0];
  const spec = EXTRA[key];
  const v = Number(value);
  if (!spec) return { label: name, value: fmt(value) };
  if (spec[1] === "ratio") return { label: spec[0], value: `×${fmt(value)}` };
  const u = unit ? unitInText(unit) : "";
  if (spec[1] === "share") {
    const pct = (x) => (!Number.isFinite(Number(x)) ? fmt(x) : Math.abs(Number(x)) < 1e-4 ? "about 0%" : `${fmt(Number(x) * 100)}%`);
    // Its interval (``ci``, from the fit's covariance), in percent like the value.
    const ci = Array.isArray(ci_) && ci_.length === 2 && ci_.every((x) => Number.isFinite(Number(x)))
      ? `${pct(ci_[0])}–${pct(ci_[1])}` : null;
    return ci ? { label: spec[0], value: pct(v), ci } : { label: spec[0], value: pct(v) };
  }
  return { label: spec[0], value: `${fmt(value)}${u ? ` ${u}` : ""}` };
}

// A wear-process block (a gamma or Wiener wear model as an RBD block: backend/wear_process.py
// wear_block, { kind, process, alpha, beta | mu, sigma, threshold, y0?, unit, level_unit? }) as
// labelled rows: [{ key, label, value }]. Every key by meaning with its symbol, units where there
// are some; never a raw key. ``fmt`` formats a number.
const humanKey = (k) => {
  const t = String(k).replace(/([a-z])([A-Z])/g, "$1 $2").replace(/_+/g, " ").trim().toLowerCase();
  return t.charAt(0).toUpperCase() + t.slice(1);
};
export function wearBlockRows(block, fmt = String) {
  const b = block || {};
  const time = b.unit ? singular(b.unit) : "unit of time";
  const wear = b.level_unit ? String(b.level_unit).trim() : "";
  const withWear = (v) => `${fmt(v)}${wear ? ` ${wear}` : ""}`;
  const spec = {
    process: ["How it wears", (v) => (v === "wiener" ? "Can dip (Wiener)" : v === "gamma" ? "Only grows (gamma)" : String(v))],
    alpha: [`Shape α (per ${time})`, fmt],
    beta: [`Rate β (per ${wear || "unit of wear"})`, fmt],
    mu: [`Drift μ (${wear ? `${wear} ` : ""}per ${time})`, fmt],
    sigma: [`Spread σ (${wear ? `${wear} ` : ""}per √${time})`, fmt],
    threshold: ["Wear limit", withWear],
    y0: ["A new part’s wear", withWear],
    unit: ["Time unit", (v) => unitInText(v)],
    level_unit: ["Wear unit", String],
  };
  const order = ["process", "alpha", "beta", "mu", "sigma", "threshold", "y0", "unit", "level_unit"];
  const keys = Object.keys(b).filter((k) => k !== "kind" && b[k] != null && b[k] !== "");
  keys.sort((x, y) => (order.indexOf(x) + 1 || 99) - (order.indexOf(y) + 1 || 99));
  return keys.map((k) => {
    const [label, show] = spec[k] || [humanKey(k), (v) => (typeof v === "number" ? fmt(v) : String(v))];
    return { key: k, label, value: show(b[k]) };
  });
}

// A condition and life (joint) model's parameter by meaning, never its SurPyval name
// (backend/joint.py parameter_rows: { part, name }). The reading's path parameters keep their
// letter, as the path's formula uses it ("Starting level a"); the Weibull ones read as on a
// non-repairable model ("Scale η (days)"). A competing cause's own ("Bearing: alpha") keeps its
// cause in front. ``unit``: the model's time unit.
const PATH_WORDS = { a: "Starting level", b: "Rate", c: "Curvature" };
const pathWords = (n) => (PATH_WORDS[n] ? `${PATH_WORDS[n]} ${n}` : `Path parameter ${n}`);
const lowerFirst = (t) => t.charAt(0).toLowerCase() + t.slice(1);
const LINK_WORDS = {
  marker_effect: "Effect of the reading’s level",
  slope_effect: "Effect of the reading’s rate of change",
  cumulative_effect: "Effect of the reading’s accumulated exposure",
};
export function jointParamLabel(p, { unit = "" } = {}) {
  const name = String(p?.name ?? "");
  const part = p?.part || "path";
  const cause = /^(.+?): (.+)$/.exec(name);
  if (cause) return `${cause[1]}: ${lowerFirst(jointParamLabel({ ...p, name: cause[2] }, { unit }))}`;
  if (part === "path") {
    if (PATH_WORDS[name]) return pathWords(name);
    const i = name.indexOf("_");
    const base = i > 0 ? name.slice(0, i) : "";
    if (PATH_WORDS[base]) return `Shift in ${lowerFirst(pathWords(base))} per unit of ${name.slice(i + 1)}`;
    return `Path parameter ${name}`;
  }
  if (part === "spread") {
    const corr = /^corr_([^_]+)_([^_]+)$/.exec(name);
    if (corr) return `Correlation of ${lowerFirst(pathWords(corr[1]))} and ${lowerFirst(pathWords(corr[2]))}`;
    if (name.startsWith("sd_")) return `Spread in ${lowerFirst(pathWords(name.slice(3)))}`;
    return humanKey(name);
  }
  if (part === "noise") return "Reading scatter about its own path";
  if (name === "alpha" || name === "beta") return paramLabel("weibull", name, unit);
  if (LINK_WORDS[name]) return LINK_WORDS[name];
  return `Effect of ${name}`;
}
