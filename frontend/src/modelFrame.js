// The model pages' shared frame: which tabs each kind of model shows, the
// answer line under its name, and the plain words of its Effects and
// Diagnostics tabs. Pure functions, so `node --test` covers them; the
// components (components/model/) only lay them out.
//
// Every model page has the same frame: the header (breadcrumb, name, answer
// line, actions), one row of tabs and the tab's body filling the height left.
// The same tab name means the same thing on every kind of model, and a tab
// that doesn't apply is left out, never greyed.
import { formatNumber, formatPercent } from "./format.js";
import { hasMeanLife, meanLifeAnswer } from "./meanLife.js";
import { unitInText } from "./components/unitText.js";
import { anyAt } from "./competingRisks.js";
import { rankColumn, riskText, sortRiskRows } from "./joint.js";
import { LEVEL_TEXT, ciLevelOf, ciPct, levelPct } from "./levels.js";

export const TAB_LABELS = {
  plot: "Probability plot",
  survival: "Survival curve",
  chance: "Chance by count",
  modes: "Failure modes",
  rate: "Life at a rate",
  effects: "Effects",
  risk: "Risk now",
  calc: "Calculator",
  chars: "Model characteristics",
  diag: "Diagnostics",
  data: "Data",
};

// Tab ids from before the frame (and the old names in links), mapped to the
// tab that now holds that content: "Fit quality" and "Validation" are in
// Diagnostics, "Coefficients" in Effects.
const TAB_ALIASES = {
  gof: "diag", fit: "diag", check: "diag", validation: "diag", diagnostics: "diag",
  coef: "effects", coefficients: "effects",
  characteristics: "chars", calculator: "calc", probability: "plot",
  // A competing-risks page's old tab ("Cumulative incidence").
  cif: "modes", incidence: "modes", "cumulative incidence": "modes",
};

const MAX_TABS = 6;

// How a model's intervals were made and at what level, so every tab says the
// same: a Bayesian update's are credible intervals at its own level (90%), a
// library record's are its source's 5–95% range, anything else confidence
// at its ``ci_level`` (90%, the app's rule; 95% on a result saved before it
// that the server couldn't move). ``label`` goes before a range ("90% credible 2.3–3.9").
export function intervalLevel(result) {
  const r = result || {};
  if (r.method === "bayesian_update") {
    const pct = Math.round((Number(r.credible_level) || 0.9) * 100);
    return { pct, label: `${pct}% credible`, credible: true };
  }
  if (r.method === "library") return { pct: 90, label: "Source's 5–95%", credible: false };
  const level = ciLevelOf(r);
  return { pct: Math.round(level * 1000) / 10, label: levelPct(level), credible: false };
}
const tab = (id) => ({ id, label: TAB_LABELS[id] });

const isRegression = (r) => r?.kind === "regression";

// Whether a regression-style model can give B-lives (read off its curve at
// the calculator's covariates, or from its life path).
const regressionChars = (r) => !!(r.functions?.curves || r.functions?.life_path);

// The model list's n column: the observations a model was fitted to. A model
// made from parameters (a prediction, a handbook rate) has none, and a
// Bayesian update's data were added to a prior, so a bare 0 or 1 would mislead.
export function listN(m) {
  if (m?.params_only) return { text: "—", title: "Made from parameters, not fitted to data" };
  const n = Number(m?.n ?? 0).toLocaleString("en-US");
  if (m?.method === "bayesian_update") return { text: `${n} + prior`, title: "A Bayesian update: these observations moved a prior" };
  return { text: n, title: undefined };
}

// The tabs of a model's page, in order: [{ id, label }]. Empty for a model
// with one view (per demand); null for a kind the frame doesn't draw yet.
// A condition and life model always has Risk now: its own running units' risk.
// (The Explorer's class fleet scores positions on the asset tree as well; it is
// an extra, never the only place a dataset's units are scored.)
export function modelTabs(result) {
  const r = result || {};
  const fns = !!r.functions;
  let ids;
  switch (r.kind) {
    case "per_demand":
      return [];
    case "competing_risks":
      // Life data by failure mode: the curves, the regression by mode (with
      // covariates), the calculator on the stored curves, the checks, the data.
      ids = ["modes", r.regression?.coefficients?.length && "effects", r.curves?.x?.length && "calc", "diag", "data"];
      break;
    case "joint":
      ids = ["risk", "calc", "effects", "diag", "data"];
      break;
    case "two_clock":
      // Two clocks: the life at a usage rate (its own calculator), what one unit of the second clock costs.
      ids = ["rate", "chars", "data"];
      break;
    case "regression":
      ids = ["effects", fns && "calc", fns && regressionChars(r) && "chars", "diag", "data"];
      break;
    case "nonparametric":
      ids = ["survival", fns && "calc", hasMeanLife(r) && "chars", "data"];
      break;
    case "flexible":
      ids = ["survival", fns && "calc", (hasMeanLife(r) || r.life) && "chars", "diag", "data"];
      break;
    case "discrete":
      ids = [(r.counts || fns) && "chance", fns && "calc", (r.functions?.life_path || r.metrics) && "chars",
             "diag", "data"];
      break;
    default: {
      // A fitted distribution (or mixture); one made from parameters has no
      // data, so no plot and nothing to check it against.
      const data = !!r.plot && !r.params_only;
      // A Bayesian update has no goodness-of-fit checks (its prior is part of the answer), so no
      // Diagnostics; it always has Model characteristics (its parameters' credible intervals).
      const bayes = r.method === "bayesian_update";
      ids = [data && "plot", fns && "calc", (hasMeanLife(r) || !!r.life || bayes) && "chars", data && !bayes && "diag", "data"];
    }
  }
  return ids.filter(Boolean).slice(0, MAX_TABS).map(tab);
}

// The tab to open: the one asked for (by id, an old id, or its name in a
// link) when the page has it, else the first.
export function resolveTab(tabs, wanted) {
  if (!tabs?.length) return null;
  const w = String(wanted || "").trim().toLowerCase();
  if (w) {
    const id = TAB_ALIASES[w] || w;
    const hit = tabs.find((t) => t.id === id || t.label.toLowerCase() === w);
    if (hit) return hit.id;
  }
  return tabs[0].id;
}

// Move between tabs with the keyboard (the ARIA tab pattern): the arrow keys
// wrap round, Home and End go to the ends. Null for any other key.
export function nextTabIndex(key, index, count) {
  if (!count) return null;
  if (key === "ArrowRight" || key === "ArrowDown") return (index + 1) % count;
  if (key === "ArrowLeft" || key === "ArrowUp") return (index - 1 + count) % count;
  if (key === "Home") return 0;
  if (key === "End") return count - 1;
  return null;
}

// ---- The answer line -------------------------------------------------------

const withUnit = (v, unit) => `${formatNumber(v)}${unit ? ` ${unitInText(unit)}` : ""}`;
const range = (lo, hi) => `${formatNumber(lo)}–${formatNumber(hi)}`;

// "30 failed", "18 failed, 7 running".
export function dataWords(result, split = null) {
  const s = split || result?.split;
  if (s && Number.isFinite(s.failed)) {
    const parts = [`${s.failed.toLocaleString("en-US")} failed`];
    if (s.running) parts.push(`${s.running.toLocaleString("en-US")} running`);
    if (s.other) parts.push(`${s.other.toLocaleString("en-US")} other censored`);
    return parts.join(", ");
  }
  if (result?.n != null) return `${Number(result.n).toLocaleString("en-US")} observations`;
  return null;
}

const PATTERNS = {
  wear_out: "Wear-out",
  infant_mortality: "Early-life failures",
};

// The usual B-life of a fit, with its stored lower bound: "B10 582 hours (≥ 467 at 90%, one-sided)".
// Every B-life says its bound is one-sided (the house rule: life bounds are 90% one-sided).
function bLifeWords(result, label = "B10") {
  const life = result?.life;
  const b = (life?.b_lives || []).find((x) => x.label === label);
  // Inspection data: the interval it falls in, never one end as the value.
  if (b?.between) return `${label} ${formatNumber(b.between[0])}–${withUnit(b.between[1], result.unit)} (between inspections)`;
  if (!b || !Number.isFinite(Number(b.value))) return null;
  // No bound (a fit method without one): said, so its absence isn't read as certainty.
  if (b.lower == null && life.bounds_note) return `${label} ${withUnit(b.value, result.unit)} (no bound with this fit)`;
  const bound = b.lower != null && Number.isFinite(Number(b.lower)) && life.confidence
    ? ` (≥ ${formatNumber(b.lower)} at ${Math.round(life.confidence * 100)}%${intervalLevel(result).credible ? " credible" : ""}, one-sided)` : "";
  return `${label} ${withUnit(b.value, result.unit)}${bound}`;
}

function meanWords(result) {
  if (!hasMeanLife(result) && result?.kind !== "discrete") return null;
  const mttf = result.life?.mttf || (result.metrics?.mttf != null ? { value: result.metrics.mttf } : null);
  const answer = meanLifeAnswer(result, mttf);
  if (answer.kind !== "mean") return null;
  // From a handful of failures the mean is the curve's shape talking: say so beside it.
  if (answer.fewFailures) return `mean ${withUnit(answer.value, result.unit)} (from ${answer.fewFailures} failure${answer.fewFailures === 1 ? "" : "s"}: extrapolated)`;
  return `mean ${withUnit(answer.value, result.unit)}`;
}

// A Weibull shape keeps three figures ("2.50", not "2.5"): the verdict turns
// on which side of 1 it falls.
const SHAPE = new Intl.NumberFormat("en-US", { minimumSignificantDigits: 3, maximumSignificantDigits: 3 });
const shape3 = (v) => (Math.abs(v) >= 0.001 && Math.abs(v) < 1e7 ? SHAPE.format(v) : formatNumber(v));

function shapeWords(result) {
  const beta = (result.params || []).find((p) => p.name === "beta");
  if (String(result.distribution_id) !== "weibull" || !beta) return null;
  const ci = beta.ci ? ` (${intervalLevel(result).label} ${shape3(beta.ci[0])}–${shape3(beta.ci[1])})` : "";
  return `β ${shape3(beta.value)}${ci}`;
}

// The covariate with the largest effect, in a few words: "temp_C: ×1.15 per °C".
function strongestEffect(result) {
  const rows = forestRows(result).filter((r) => r.ratio != null);
  if (!rows.length) return null;
  const top = rows.reduce((a, b) => (Math.abs(Math.log(b.ratio)) > Math.abs(Math.log(a.ratio)) ? b : a));
  const per = top.unit ? ` per ${top.unit}` : "";
  const ci = top.lo != null && top.hi != null ? ` (${range(top.lo, top.hi)})` : "";
  return `${top.label || top.name}: ${result.ratio_label || "ratio"} ${formatNumber(top.ratio)}${per}${ci}`;
}

// A regression on one grouping column also carries the log-rank test of
// whether the groups differ: "groups differ: log-rank p = 0.018".
export function groupTestWords(g) {
  if (!g || g.p_value == null) return null;
  const p = g.p_value < 0.001 ? "p < 0.001" : `p = ${formatNumber(g.p_value, { sig: 2 })}`;
  return `${g.significant ? "groups differ" : "no clear difference between groups"}: log-rank ${p}`;
}

// The three or four numbers that answer "what does this model say?", as
// short phrases for the line under the model's name. ``saved`` (a phrase,
// e.g. "saved 3 min ago") ends it.
export function answerParts(result, { split = null, saved = null } = {}) {
  const r = result || {};
  const parts = [];
  const add = (p) => p && parts.push(p);
  switch (r.kind) {
    case "per_demand": {
      const d = r.per_demand || {};
      add(d.p != null && `failure probability ${formatPercent(d.p, { sig: 3 })} per demand`
        + (d.ci ? ` (${d.method === "exact" ? Math.round((d.confidence ?? 0.95) * 100) : 95}% two-sided `
          + `${formatPercent(d.ci[0], { sig: 2 })}–${formatPercent(d.ci[1], { sig: 2 })})` : ""));
      // Near 100%, four figures: "99.25%", not "99%".
      add(d.reliability != null && `reliability ${formatNumber(d.reliability * 100, { sig: 4 })}%`);
      add(d.demands != null && `${d.failures} failed in ${Number(d.demands).toLocaleString("en-US")} demands`);
      break;
    }
    case "two_clock": {
      const k = (r.params || []).find((p) => p.name === "k");
      add(k && `one ${r.clocks?.second_one || "start"} = ${formatNumber(k.value)} ${unitInText(r.unit) || "hours"}`);
      const at = r.at_rate;
      const b10 = (at?.life?.b_lives || []).find((b) => b.label === "B10");
      add(b10?.value != null && `B10 ${formatNumber(b10.value)} ${unitInText(r.unit) || "hours"} at ${at.rate_words}`);
      add(r.split && `${r.split.failed} failed, ${r.split.running} running`);
      break;
    }
    case "joint": {
      add(r.n_items != null && `${r.n_items} units (${r.n_events} failed, ${r.n_running} running)`);
      add(r.n_readings != null && `${Number(r.n_readings).toLocaleString("en-US")} readings of ${r.marker || "the reading"}`);
      add(r.link && r.link !== "value" && `risk follows its ${String(r.link_label || "rate of change").toLowerCase()}`);
      // The horizon and order the Risk now table ranks by (rankColumn), in its words: "> 99.9%", never "100%".
      const labels = r.horizons?.labels || [];
      const scored = (r.risk || []).filter((x) => x.risk);
      const col = rankColumn(scored, labels);
      const top = sortRiskRows(scored, col)[0];
      if (top && labels[col]) add(`highest risk: unit ${top.id}, ${riskText(top.risk?.[col])} in the next ${labels[col]}`);
      add(r.fit_ok === false && "fit not verified");
      break;
    }
    case "competing_risks": {
      const causes = r.causes || [];
      add(causes.length && `${causes.length} failure mode${causes.length === 1 ? "" : "s"}`);
      add(r.regression && `${r.regression.model === "Cox" ? "cause-specific Cox" : "Fine-Gray"} by mode`);
      const top = causes.reduce((a, b) => ((b.at?.cif || 0) > (a?.at?.cif || 0) ? b : a), null);
      const when = r.horizon != null ? withUnit(r.horizon, r.unit) : null;
      if (top?.at?.cif != null && when) {
        const ci = top.at.lower != null && top.at.upper != null
          ? ` (${ciPct(r)} two-sided ${formatPercent(top.at.lower)}–${formatPercent(top.at.upper)})` : "";
        add(`${top.name} ${formatPercent(top.at.cif)} of units by ${when}${ci}`);
        const any = anyAt(r, r.horizon);
        if (causes.length > 1 && any.cif != null) {
          const anyCi = any.lower != null && any.upper != null
            ? ` (${ciPct(r)} two-sided ${formatPercent(any.lower)}–${formatPercent(any.upper)})` : "";
          add(`any mode ${formatPercent(any.cif)}${anyCi}`);
        }
      }
      if (r.failed != null) {
        add(`${Number(r.failed).toLocaleString("en-US")} failed${r.running ? `, ${Number(r.running).toLocaleString("en-US")} running` : ""}`);
      }
      break;
    }
    case "regression": {
      // One kind, covariate models (Derryn, 22 Nov 2026): fitted from readings that change over time is a note on the data.
      add(r.tvc ? `${r.distribution} covariate model, fitted from readings that change over time` : r.distribution);
      add(strongestEffect(r));
      add(groupTestWords(r.group_test));
      const c = r.validation?.available ? r.validation.concordance : null;
      add(c && `ranking ${formatNumber(c.value, { sig: 2 })} (Harrell's C)`);
      add(r.tvc ? `${r.tvc.items ?? "?"} items, ${r.tvc.failures ?? "?"} failures` : dataWords(r, split));
      break;
    }
    default: {
      // A distribution, mixture, flexible spline, discrete fit or estimate.
      const pattern = PATTERNS[r.randomness?.verdict];
      if (r.mixture > 1) add(`${r.mixture} sub-populations`);
      else if (r.kind === "nonparametric") add(r.distribution);
      else if (r.kind === "flexible") add(`flexible spline, ${r.spline?.n_terms ?? 3} terms`);
      else add(pattern || r.distribution);
      add(shapeWords(r));
      add(bLifeWords(r) || (r.metrics?.b10 != null && `B10 ${withUnit(r.metrics.b10, r.unit)}`));
      add(meanWords(r));
      add(r.params_only ? "made from parameters" : dataWords(r, split));
    }
  }
  add(saved);
  return parts.filter(Boolean);
}

// ---- The answer in one sentence (share pages) ---------------------------------

// What the failure pattern means, in words a manager reads.
const PATTERN_WORDS = {
  wear_out: "failures become more likely with age",
  infant_mortality: "failures are most likely early in life",
  random: "failures are about as likely at any age",
};

// A share page leads with this, before any parameter: the usual B-life as
// "one in ten", its bound in words, and the failure pattern. Null when the
// model has no such answer (a regression, competing risks, condition and
// life): the answer line above the tabs then stands alone.
export function plainAnswer(result) {
  const r = result || {};
  if (r.kind === "per_demand") {
    const p = r.per_demand?.p;
    if (!Number.isFinite(Number(p)) || p <= 0) return null;
    const oneIn = Math.round(1 / p);
    return `About ${formatPercent(p, { sig: 2 })} of demands fail${oneIn >= 2 ? ` (about one in ${oneIn.toLocaleString("en-US")})` : ""}.`;
  }
  if (["regression", "competing_risks", "joint"].includes(r.kind)) return null;
  const b = (r.life?.b_lives || []).find((x) => x.label === "B10");
  const pattern = PATTERN_WORDS[r.randomness?.verdict];
  let lead = null;
  if (b?.between) {
    lead = `One in ten is expected to have failed between ${formatNumber(b.between[0])} and ${withUnit(b.between[1], r.unit)}`;
  } else if (b && Number.isFinite(Number(b.value))) {
    const lower = Number(b.lower);
    const bound = b.lower != null && Number.isFinite(lower) && r.life?.confidence
      ? ` (at least ${withUnit(lower, r.unit)} with ${Math.round(r.life.confidence * 100)}% ${intervalLevel(r).credible ? "credibility" : "confidence"})`
      : "";
    lead = `One in ten is expected to have failed by about ${withUnit(b.value, r.unit)}${bound}`;
  }
  if (!lead) return pattern ? `${pattern.charAt(0).toUpperCase()}${pattern.slice(1)}.` : null;
  return `${lead}${pattern ? `; ${pattern}` : ""}.`;
}

// ---- Effects ---------------------------------------------------------------

const RATIO_VERB = {
  "hazard ratio": "the failure rate",
  "time ratio": "the life",
  "odds ratio": "the odds of having failed",
};

// SurPyval's coefficient β accelerates the clock in an AFT model (the item
// ages exp(β) times as fast, so its life is multiplied by exp(-β)) and
// multiplies the odds of surviving in a PO model. The ratio shown reads the
// way its words do: a time ratio is what the life is multiplied by, an odds
// ratio what the odds of having failed are multiplied by. Both are exp(-β);
// a hazard ratio is exp(β). Worked out from the coefficient, so a model saved
// before this read the same way.
export function ratioSign(result) {
  const r = result || {};
  if (r.effect === "aft" || r.effect === "odds") return -1;
  if (!r.effect && (r.ratio_label === "time ratio" || r.ratio_label === "odds ratio")) return -1;
  return 1;
}

// "C(site)[T.B]" → { label: "site = B", variable: "site", level: "B" };
// anything else as given.
export function termName(name) {
  const m = /^(?:C\(\s*)?`?([^()[\],`]+?)`?\s*(?:,[^)]*)?\)?\[T\.([^\]]+)\]$/.exec(String(name));
  return m ? { label: `${m[1]} = ${m[2]}`, categorical: true, variable: m[1], level: m[2] } : { label: String(name) };
}

// The base level each categorical covariate is compared with: the payload's
// ``base_levels``, else the one level of the calculator's field with no term
// of its own (a model saved before the payload named it).
export function baseLevels(result) {
  const r = result || {};
  if (r.base_levels && Object.keys(r.base_levels).length) return r.base_levels;
  const seen = {};
  (r.coefficients || []).forEach((c) => {
    const t = termName(c.name);
    if (t.categorical) (seen[t.variable] ||= new Set()).add(t.level);
  });
  const out = {};
  const fields = r.tvc?.covariates || r.functions?.covariates || [];
  fields.forEach((f) => {
    if (f.type !== "category" || !seen[f.name]) return;
    const rest = (f.options || []).map(String).filter((o) => !seen[f.name].has(o));
    if (rest.length === 1) out[f.name] = rest[0];
  });
  return out;
}

// Every covariate's effect as a ratio with its interval (90%; ``level`` says
// it): [{ name, label, ratio, lo, hi, unit, p, level, base }]; for an additive
// model (no ratio) the coefficient itself, with ``additive``.
export function forestRows(result) {
  const r = result || {};
  const level = ciPct(r);
  if (r.kind === "joint") {
    return (r.hazard_ratios || []).map((h) => ({
      // A rate-of-change effect carries its own label and unit ("mm/s per day").
      name: h.label || (h.kind === "marker" ? r.marker || h.name : h.name), ratio: h.hr, lo: h.lower, hi: h.upper,
      unit: h.unit ?? (h.kind === "marker" ? r.marker_unit || "" : ""), text: h.text, level,
    }));
  }
  const table = Object.fromEntries((r.coef_table || []).filter((t) => t.part === "coefficients").map((t) => [t.name, t]));
  const bases = baseLevels(r);
  const sign = ratioSign(r);
  const fields = Object.fromEntries((r.functions?.covariates || []).map((f) => [f.name, f]));
  return (r.coefficients || []).map((c) => {
    const ci = c.ci || table[c.name]?.ci || null;
    const p = table[c.name]?.p ?? c.p ?? null;
    const unit = c.covariate_unit || r.covariate_units?.[c.name] || "";
    const term = termName(c.name);
    const base = term.categorical ? bases[term.variable] ?? null : null;
    const label = term.categorical ? `${term.label}${base != null ? ` vs ${base}` : ""}` : c.name;
    if (!r.ratio_label) {
      return { name: c.name, label, value: c.value, lo: ci?.[0] ?? null, hi: ci?.[1] ?? null, unit, p, additive: true, level, base };
    }
    const exp = (v) => (v == null ? null : Math.exp(sign * v));
    const ends = ci && ci[0] != null && ci[1] != null ? [exp(ci[0]), exp(ci[1])].sort((a, b) => a - b) : [null, null];
    const ratio = c.value != null ? exp(c.value) : c.ratio;
    const f = fields[c.name];
    const range = f && f.type === "number" && !f.flag && f.min != null && f.max != null && f.max > f.min
      ? [f.min, f.max] : null;
    return { name: c.name, label, ratio, lo: ends[0], hi: ends[1], unit, p, level, base, range };
  });
}

// A parametric regression (Weibull PH, Lognormal AFT…) shares one shape across
// every unit; said wherever its life figures are, because a B10 at one group
// then differs from a fit to that group alone.
export const SHARED_SHAPE_NOTE = "One shape for every unit: the covariates stretch or shrink the life, but the way "
  + "failures spread out with age is the same for every group. So a B-life here can differ from a fit to one group "
  + "on its own. If groups may wear out differently, fit each group on its own and compare them.";
export const sharesShape = (result) => (result?.params || []).length > 1 && !result?.tvc && result?.kind === "regression";

// A forest row as the chart draws it. A number with a data range is drawn
// across that range (lowest to highest value), not per +1, so every covariate
// sits on one scale: per +1 °C (×1.15) beside per +1 of a 0.5-to-0.9 ratio
// (×205) put the first on the line at 1, as if it did nothing. Categories and
// rows without a range are drawn as they are. The per-unit figures stay in words.
export function chartRow(row) {
  if (!row || row.additive || !row.range || !(row.ratio > 0)) return { ...row, across: false };
  const span = row.range[1] - row.range[0];
  if (!(span > 0)) return { ...row, across: false };
  const pow = (v) => (v != null && v > 0 ? v ** span : null);
  const ends = [pow(row.lo), pow(row.hi)];
  return {
    ...row, ratio: row.ratio ** span, lo: ends[0], hi: ends[1], across: true,
    label: `${row.label || row.name} (${formatNumber(row.range[0])} to ${formatNumber(row.range[1])}${row.unit ? ` ${row.unit}` : ""})`,
  };
}

// One effect in words: "Each +1 °C in temp_C multiplies the failure rate by
// 1.15 (90% 1.10 to 1.20)." For a small effect per unit it also gives a step
// of 10 ("+10: ×4.0"), so it reads at a size people think in. A time ratio
// also says how much faster the item ages; a category names its base level.
export function effectText(row, ratioLabel = "hazard ratio") {
  if (row.text) return row.text;
  const name = termName(row.name);
  const unit = row.unit ? ` ${row.unit}` : "";
  const against = row.base != null ? `against ${row.base}, the base level` : "against the base level";
  const subject = name.categorical ? `${name.label} (${against})` : `Each +1${unit} in ${name.label}`;
  const lv = row.level || LEVEL_TEXT;
  if (row.additive) {
    const ci = row.lo != null ? ` (${lv} ${formatNumber(row.lo)} to ${formatNumber(row.hi)})` : "";
    return `${subject} adds ${formatNumber(row.value)} to the failure rate${ci}.`;
  }
  const verb = RATIO_VERB[ratioLabel] || "the rate";
  const r = row.ratio;
  let text = `${subject} multiplies ${verb} by ${formatNumber(r)}`;
  if (row.lo != null && row.hi != null) {
    text += ` (${lv} ${formatNumber(row.lo)} to ${formatNumber(row.hi)})`;
  }
  if (ratioLabel === "time ratio" && r > 0 && r !== 1) {
    text += r < 1 ? `: it ages ${formatNumber(1 / r)}× as fast` : `: it ages ${formatNumber(r)}× more slowly`;
  }
  const span = !name.categorical && row.range ? row.range[1] - row.range[0] : null;
  if (span != null && (span < 1 || span > 20) && r > 0) {
    // Per +1 misleads when the data spans 0.5 to 0.9 (or 0 to 5,000):
    // say what the whole range of the data does.
    const ends = row.lo != null && row.hi != null && row.lo > 0
      ? ` (${lv} ${formatNumber(row.lo ** span)} to ${formatNumber(row.hi ** span)})` : "";
    text += `; across the data's range, ${formatNumber(row.range[0])} to ${formatNumber(row.range[1])}${unit}, `
      + `it multiplies it by ${formatNumber(r ** span)}${ends}`;
  } else if (!name.categorical && r > 0.95 && r < 1.05 && r !== 1) {
    text += `; +10${unit} multiplies it by ${formatNumber(r ** 10)}`;
  }
  if (row.lo != null && row.hi != null && row.lo <= 1 && row.hi >= 1) {
    text += ". The interval includes 1, so the data can't rule out no effect";
  }
  return `${text}.`;
}

// ---- Diagnostics -----------------------------------------------------------

// The verdict chips: tone, its word and an icon, so colour is never the only
// signal.
export const VERDICT = {
  good: { label: "OK", icon: "✓" },
  caveat: { label: "Check", icon: "!" },
  bad: { label: "Problem", icon: "✕" },
};

// The P-P plot's reading: the largest gap between the data's fraction failed
// and the model's, in percentage points, and where. A check to look at, not a
// test: no verdict, just the words.
export function ppSummary(empirical, unit = "") {
  const e = empirical;
  if (!e?.x?.length) return null;
  let gap = -1;
  let at = 0;
  e.x.forEach((x, i) => {
    const g = Math.abs(e.F[i] - e.model_F[i]);
    if (g > gap) { gap = g; at = i; }
  });
  const pts = gap * 100;
  const when = withUnit(e.x[at], unit);
  const side = e.F[at] > e.model_F[at] ? "more" : "fewer";
  return {
    gap,
    words: pts < 0.5
      ? "The points sit on the diagonal: the model puts the failures where they happened."
      : `The largest gap is ${formatNumber(pts, { sig: 2 })} percentage points, at ${when}: ${side} had failed by then than the model says.`,
  };
}

// The fitted curve against the data's own estimate: the same largest gap,
// read as reliability.
export function curveSummary(empirical, unit = "") {
  const s = ppSummary(empirical, unit);
  if (!s) return null;
  return {
    ...s,
    words: s.gap * 100 < 0.5
      ? "The fitted curve runs through the data's own steps."
      : `The fitted curve stays within ${formatNumber(Math.ceil(s.gap * 1000) / 10, { sig: 2 })} percentage points of the data's own estimate.`,
  };
}

// A discrete fit's counts: the largest difference between the failures seen
// at a count and the failures the model expects there.
export function countsSummary(counts, unit = "") {
  const c = counts;
  if (!c?.k?.length) return null;
  let worst = null;
  c.k.forEach((k, i) => {
    const d = Math.abs((c.failed[i] ?? 0) - (c.expected[i] ?? 0));
    if (c.expected[i] != null && (!worst || d > worst.d)) worst = { k, d, i };
  });
  if (!worst) return null;
  const u = unit ? ` ${unitInText(unit)}` : "";
  return {
    words: `The biggest difference is at ${worst.k}${u}: ${formatNumber(c.failed[worst.i])} failed where the model `
      + `expects ${formatNumber(c.expected[worst.i], { sig: 2 })}.`,
  };
}

// The shape of a fitted hazard rate in words: rising, falling, a bathtub
// (falls then rises), a hump, or about level.
export function hazardShape(x, h) {
  const pts = (x || []).map((v, i) => [v, h?.[i]]).filter(([, y]) => y != null && Number.isFinite(y) && y > 0);
  if (pts.length < 5) return null;
  const ys = pts.slice(Math.floor(pts.length * 0.05)).map(([, y]) => y);
  const first = ys[0];
  const last = ys[ys.length - 1];
  const lo = Math.min(...ys);
  const hi = Math.max(...ys);
  if (hi / lo < 1.2) return { shape: "level", words: "About level: failures come at a steady rate, whatever the age." };
  const iLo = ys.indexOf(lo);
  const iHi = ys.indexOf(hi);
  if (iLo > 0 && iLo < ys.length - 1 && first > lo * 1.2 && last > lo * 1.2)
    return { shape: "bathtub", words: "Falls then rises (a bathtub): early failures, a steady stretch, then wear-out." };
  if (iHi > 0 && iHi < ys.length - 1 && first < hi / 1.2 && last < hi / 1.2)
    return { shape: "hump", words: "Rises then falls: the risk peaks at middle age. Check there's data at both ends." };
  return last > first
    ? { shape: "rising", words: "Rising: the older a unit, the likelier it is to fail next (wear-out)." }
    : { shape: "falling", words: "Falling: units that survive early on fail less often later (early-life failures)." };
}

// How many units' deviance residuals are beyond ±2.5 (poorly predicted).
export function oddUnits(deviance, limit = 2.5) {
  const ys = deviance?.y || [];
  const odd = ys.filter((v) => Math.abs(v) > limit).length;
  return {
    odd,
    tone: odd === 0 ? "good" : odd / Math.max(ys.length, 1) > 0.05 ? "caveat" : "neutral",
    words: odd === 0
      ? `No unit is beyond ±${limit}: the model predicts every unit reasonably well.`
      : `${odd} unit${odd === 1 ? " is" : "s are"} beyond ±${limit}: worth checking in the data.`,
  };
}

// A discrete model's chance of failing at each whole count, read off its
// failure-probability curve (a step function on a fine grid): for a model
// saved before its fit carried the counts. [{ k, p }].
export function pmfFromCurves(curves) {
  const x = curves?.x || [];
  const F = curves?.ff || [];
  const at = new Map();
  x.forEach((v, i) => {
    const k = Math.floor(v + 1e-9);
    if (k >= 1 && !at.has(k) && F[i] != null) at.set(k, F[i]);
  });
  const out = [];
  let prev = 0;
  for (let k = 1; at.has(k); k++) {
    out.push({ k, p: Math.max(0, at.get(k) - prev) });
    prev = at.get(k);
  }
  return out;
}
