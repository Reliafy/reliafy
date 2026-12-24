// The model pages' shared frame: which tabs each kind of model shows, the
// answer line under its name, and the plain words of its Effects and
// Diagnostics tabs. Pure functions, so `node --test` covers them; the
// components (components/model/) only lay them out.
//
// Every model page has the same frame: the header (breadcrumb, name, answer
// line, actions), one row of tabs and the tab's body filling the height left.
// The same tab name means the same thing on every kind of model, and a tab
// that doesn't apply is left out, never greyed.
import { formatBound, formatChanceSig, formatCount, formatNumber, formatPercent } from "./format.js";
import { oneFailureFit } from "./fewFailures.js";
import { hasMeanLife, meanLifeAnswer } from "./meanLife.js";
import { unitInText } from "./components/unitText.js";
import { anyAt } from "./competingRisks.js";
import { extraParamView } from "./paramLabels.js";
import { evidenceWords, modelRateReadings } from "./constantRate.js";
import { rankColumn, riskText, sortRiskRows } from "./joint.js";
import { LEVEL_TEXT, ciLevelOf, ciPct, levelPct } from "./levels.js";

export const TAB_LABELS = {
  plot: "Probability plot",
  survival: "Survival curve",
  chance: "Chance by count",
  modes: "Failure modes",
  lives: "Life by mode",
  rate: "Life at a rate",
  together: "Joint reliability",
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

// Whether a regression-style model can give B-lives (read off its curve at
// the calculator's covariates, or from its life path).
const regressionChars = (r) => !!(r.functions?.curves || r.functions?.life_path);

// The model list's n column: the observations a model was fitted to. A model
// made from parameters (a prediction, a handbook rate) has none, and a
// Bayesian update's data were added to a prior, so a bare 0 or 1 would mislead.
export function listN(m) {
  if (m?.params_only) return { text: "—", title: "Made from parameters, not fitted to data" };
  const n = formatCount(Number(m?.n ?? 0));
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
      // covariates), each mode's own life, the calculator on the stored curves, the checks, the data.
      ids = ["modes", r.regression?.coefficients?.length && "effects", r.eliminated?.length && r.own_lives?.length && "lives",
        r.curves?.x?.length && "calc", "diag", "data"];
      break;
    case "joint":
      ids = ["risk", "calc", "effects", "diag", "data"];
      break;
    case "two_clock":
      // Two clocks: the life at a usage rate (its own calculator), what one unit of the second clock costs.
      ids = ["rate", "chars", "data"];
      break;
    case "correlated_lives":
      // Correlated lives: the joint reliability (its own calculator), each life and the copula, the data.
      ids = ["together", "chars", "data"];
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

// "30 failed", "18 failed, 7 running".
export function dataWords(result, split = null) {
  const s = split || result?.split;
  if (s && Number.isFinite(s.failed)) {
    // Found failed at a check, or between two: a failure, whose time is only known to be before it.
    const parts = s.failed || !s.other ? [`${formatCount(s.failed)} failed`] : [];
    if (s.other) parts.push(`${formatCount(s.other)} found failed`);
    if (s.running) parts.push(`${formatCount(s.running)} running`);
    return parts.join(", ");
  }
  if (result?.n != null) return `${formatCount(Number(result.n))} observations`;
  return null;
}

// The usual B-life of a fit, with its stored lower bound: "B10 582 hours (at least 467, 90% one-sided)".
// Every B-life says its bound is one-sided (the house rule: life bounds are 90% one-sided).
function bLifeWords(result, label = "B10") {
  const life = result?.life;
  const b = (life?.b_lives || []).find((x) => x.label === label);
  // Inspection data: the interval it falls in, never one end as the value.
  if (b?.between) return `${label} ${formatNumber(b.between[0])}–${withUnit(b.between[1], result.unit)} (between inspections)`;
  // A curve that never gets there (only a share of the units can ever fail): said, not a dash.
  if (b && b.value == null) return `${label} never reached`;
  if (!b || !Number.isFinite(Number(b.value))) return null;
  // No bound (a fit method without one): said, so its absence isn't read as certainty.
  if (b.lower == null && life.bounds_note) return `${label} ${withUnit(b.value, result.unit)} (no bound with this fit)`;
  if (!(b.lower != null && Number.isFinite(Number(b.lower)) && life.confidence)) return `${label} ${withUnit(b.value, result.unit)}`;
  // A credible interval says so after its level: "(at least 467, 90% one-sided credible)".
  const credible = intervalLevel(result).credible;
  const text = formatBound(b.value, { lower: b.lower }, { side: "lower", level: life.confidence, unit: unitInText(result.unit), form: "sentence", credible });
  // Which figure of a posterior it is: the Calculator's curve, the average over it, reaches 90% a little earlier.
  return `${credible ? "posterior median " : ""}${label} ${text}`;
}

function meanWords(result) {
  if (!hasMeanLife(result) && result?.kind !== "discrete") return null;
  const mttf = result.life?.mttf || (result.metrics?.mttf != null ? { value: result.metrics.mttf } : null);
  const answer = meanLifeAnswer(result, mttf);
  if (answer.kind !== "mean") return null;
  // From a handful of failures the mean is the curve's shape talking: say so beside it.
  if (answer.fewFailures) return `mean ${withUnit(answer.value, result.unit)} (from ${answer.fewFailures} failure${answer.fewFailures === 1 ? "" : "s"}: extrapolated)`;
  const level = result.life?.confidence;
  // Most units still running: a mean of 24,200 days from data that stop at 2,592 is the curve's shape past them.
  const past = answer.pastData ? `, past the data's oldest age of ${answer.pastData}` : "";
  if (answer.lower == null || !level) return `mean ${withUnit(answer.value, result.unit)}${past}`;
  // Its bound, as the B10 before it has (a mean of 33,600 h quoted bare, from six failures).
  return `mean ${formatBound(answer.value, { lower: answer.lower }, { side: "lower", level, unit: unitInText(result.unit), form: "sentence", credible: intervalLevel(result).credible })}${past}`;
}

// A Weibull shape keeps three figures ("2.50", not "2.5"): which side of 1 it
// falls matters to the analyst.
const shape3 = (v) => formatNumber(v, { sig: 3, keepZeros: true });

// "3% can ever fail": without it a limited failure population reads as every unit having its life.
function shareWords(result) {
  const p = (result.extra_params || []).find((x) => String(x.name).split(" ")[0] === "p");
  return p && p.value != null ? `${extraParamView(p.name, p.value, result.unit, formatNumber).value} can ever fail` : null;
}

function shapeWords(result) {
  const beta = (result.params || []).find((p) => p.name === "beta");
  if (String(result.distribution_id) !== "weibull" || !beta) return null;
  const lv = intervalLevel(result);
  return `shape β ${formatBound(beta.value, { lower: beta.ci?.[0], upper: beta.ci?.[1] }, { level: lv.pct, form: "sentence", fmt: shape3, credible: lv.credible })}`;
}

// A constant rate as the trade quotes it, with its interval: "1,209 FIT (677.9 to 2,001, 90% two-sided)", or per
// million hours where FIT would be a huge number. Only for a unit of time.
function rateWords(result) {
  const r = modelRateReadings(result).at(-1);
  if (!r) return null;
  const lv = intervalLevel(result);
  return formatBound(r.short, { lower: r.lower, upper: r.upper }, { level: lv.pct, form: "sentence", credible: lv.credible });
}

// The covariate with the largest effect, in a few words: "temp_C: ×1.15 per °C".
function strongestEffect(result) {
  const rows = forestRows(result).filter((r) => r.ratio != null);
  if (!rows.length) return null;
  const top = rows.reduce((a, b) => (Math.abs(Math.log(b.ratio)) > Math.abs(Math.log(a.ratio)) ? b : a));
  // Two groups: from each side, so the way round the reader wants is in the line.
  if (top.twoWay) return effectText(top, top.ratioLabel || result.ratio_label);
  const per = top.unit ? ` per ${top.unit}` : "";
  const value = formatBound(`${formatNumber(top.ratio)}${per}`, { lower: top.lo, upper: top.hi }, { level: ciLevelOf(result), form: "sentence" });
  return `${top.label || top.name}: ${top.ratioLabel || result.ratio_label || "ratio"} ${value}`;
}

// A regression on one grouping column also carries the log-rank test of
// whether the groups differ, as the test result only: "log-rank test p = 0.018".
export function groupTestWords(g) {
  if (!g || g.p_value == null) return null;
  const p = g.p_value < 0.001 ? "p < 0.001" : `p = ${formatNumber(g.p_value, { sig: 2 })}`;
  return `log-rank test ${p}`;
}

// A phrase of the answer line as its figure and what goes with it, so the figure can lead:
// "B10 582 hours (at least 467, 90% one-sided)" is ["B10 582 hours", "at least 467, 90% one-sided", ""].
// null for a phrase with no figure before a bracket, or with several brackets.
export function answerFigure(part) {
  const m = /^([^()]*\d[^()]*) \(([^()]+)\)([^()]*)$/.exec(String(part ?? ""));
  return m ? [m[1], m[2], m[3]] : null;
}

// The same phrases for a page someone was sent: the lives as tiles named in words, for a reader who doesn't know
// "B10", and what's left for the line under them. { stats: [{ label, value, hint }], rest: [phrase] }.
const IN_WORDS = [
  { start: /^B10 (?=\d)/, label: "1 in 10 failed by (B10 life)" },
  { start: /^mean (?=\d)/, label: "Average life (mean)" },
];
export function sharedFigures(parts) {
  const stats = [], rest = [];
  for (const p of (parts || []).filter(Boolean)) {
    const [figure, hint, after] = answerFigure(p) || [String(p), null, ""];
    const words = IN_WORDS.find((w) => w.start.test(figure));
    if (words) stats.push({ label: words.label, value: figure.replace(words.start, ""), hint: hint ? `${hint}${after}` : null });
    else rest.push(p);
  }
  return { stats, rest };
}

// The three or four numbers that answer "what does this model say?", as
// short phrases for the line under the model's name. ``saved`` (a phrase,
// e.g. "saved 3 min ago") ends it. ``ranked`` ({ rows, labels, col }): what a condition and life model's
// table ranks by now, where that isn't the stretch it opens on.
export function answerParts(result, { split = null, saved = null, ranked = null } = {}) {
  const r = result || {};
  const parts = [];
  const add = (p) => p && parts.push(p);
  // No finite maximum (ANA-DAT-01): the parameters aren't estimates, so no
  // shape, B-life or mean is quoted as if they were.
  if (r.no_finite_maximum && r.kind !== "alt") {
    add(r.distribution);
    add("no finite estimate");
    add(r.params_only ? null : dataWords(r, split));
    add(saved);
    return parts.filter(Boolean);
  }
  switch (r.kind) {
    case "per_demand": {
      const d = r.per_demand || {};
      // Rounded as the page's own cards are (ResultView.jsx): one figure, said one way.
      add(d.p != null && `chance of a failure or finding per check or demand ${formatBound(formatChanceSig(d.p), { lower: d.ci?.[0], upper: d.ci?.[1] },
        { level: d.method === "exact" ? (d.confidence ?? 0.95) : 0.95, form: "sentence", fmt: (v) => formatChanceSig(v) })}`);
      add(d.reliability != null && `reliability ${formatChanceSig(d.reliability)}`);
      add(d.demands != null && `${formatCount(Number(d.failures))} ${Number(d.failures) === 1 ? "failure or finding" : "failures or findings"} in ${formatCount(Number(d.demands))} checks or demands`);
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
    case "correlated_lives": {
      const cop = r.copula || {};
      add(r.distribution);
      const dep = (cop.params || [])[0];
      add(dep && dep.value != null && `${dep.name} ${formatBound(formatNumber(dep.value), { lower: dep.ci?.[0], upper: dep.ci?.[1] }, { level: ciLevelOf(r), form: "sentence" })}`);
      add(cop.kendall_tau != null && `Kendall's τ ${formatNumber(cop.kendall_tau, { sig: 2 })}`);
      add((r.lives || []).length && `${r.lives.length} lives of ${formatCount(Number(r.n || 0))} units`);
      add(r.fit_ok === false && "fit not verified");
      break;
    }
    case "joint": {
      add(r.n_items != null && `${r.n_items} units (${r.n_events} failed, ${r.n_running} running)`);
      add(r.n_readings != null && `${formatCount(Number(r.n_readings))} readings of ${r.marker || "the reading"}`);
      add(r.link && r.link !== "value" && `risk follows its ${String(r.link_label || "rate of change").toLowerCase()}`);
      // The horizon and order the Risk now table ranks by (rankColumn), in its words: "> 99.9%", never "100%".
      const labels = ranked?.labels || r.horizons?.labels || [];
      const scored = ((ranked ? ranked.rows : r.risk) || []).filter((x) => x.risk);
      const col = ranked ? ranked.col : rankColumn(scored, labels);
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
        const pctBound = (text, at) => formatBound(text, { lower: at.lower, upper: at.upper }, { level: ciLevelOf(r), form: "sentence", fmt: formatPercent });
        add(`${top.name} ${pctBound(`${formatPercent(top.at.cif)} of units by ${when}`, top.at)}`);
        const any = anyAt(r, r.horizon);
        if (causes.length > 1 && any.cif != null) {
          add(`any mode ${pctBound(formatPercent(any.cif), any)}`);
        }
      }
      if (r.failed != null) {
        add(`${formatCount(Number(r.failed))} failed${r.running ? `, ${formatCount(Number(r.running))} running` : ""}`);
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
      if (r.mixture > 1) add(`${r.mixture} sub-populations`);
      else if (r.kind === "nonparametric") add(r.distribution);
      else if (r.kind === "flexible") add(`flexible spline, ${r.spline?.n_terms ?? 3} terms`);
      else add(r.distribution);
      // One failure: the shape, the B10 and the mean aren't the answer (OneFailureFit says why above the numbers).
      if (oneFailureFit(r, split)) {
        add(dataWords(r, split));
        break;
      }
      add(shareWords(r));
      add(shapeWords(r));
      add(rateWords(r));
      add(bLifeWords(r) || (r.metrics?.b10 != null && `B10 ${withUnit(r.metrics.b10, r.unit)}`));
      add(meanWords(r));
      add(r.params_only ? evidenceWords(r) || "made from parameters" : dataWords(r, split));
    }
  }
  add(saved);
  return parts.filter(Boolean);
}

// ---- Effects ---------------------------------------------------------------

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
  // A category of two groups has one row: which of them it is measured from is only their order.
  const groups = (r.coefficients || []).map((c) => termName(c.name)).filter((t) => t.categorical).map((t) => t.variable);
  const twoWay = (variable) => groups.filter((g) => g === variable).length === 1;
  return (r.coefficients || []).map((c) => {
    const ci = c.ci || table[c.name]?.ci || null;
    const p = table[c.name]?.p ?? c.p ?? null;
    const unit = c.covariate_unit || r.covariate_units?.[c.name] || "";
    const term = termName(c.name);
    const base = term.categorical ? bases[term.variable] ?? null : null;
    const label = term.categorical ? `${term.label}${base != null ? ` vs ${base}` : ""}` : c.name;
    if (c.ratio_label) {
      // A coefficient with a ratio of its own (a cure regression: an odds ratio of ever failing, or a
      // time ratio on the life of the units that can fail), computed by the server.
      const ends = c.ratio_ci || [null, null];
      return { name: c.name, label, ratio: c.ratio, lo: ends[0] ?? null, hi: ends[1] ?? null, unit, p: c.p ?? p,
               level, base, part: c.part, ratioLabel: c.ratio_label };
    }
    if (!r.ratio_label) {
      return { name: c.name, label, value: c.value, lo: ci?.[0] ?? null, hi: ci?.[1] ?? null, unit, p, additive: true, level, base };
    }
    const exp = (v) => (v == null ? null : Math.exp(sign * v));
    const both = ci && ci[0] != null && ci[1] != null ? [exp(ci[0]), exp(ci[1])].sort((a, b) => a - b) : [null, null];
    // Data that can't pin an effect down can give an interval with no finite ratio: no range to show.
    const ends = both[1] != null && Number.isFinite(both[1]) ? both : [null, null];
    const ratio = c.value != null ? exp(c.value) : c.ratio;
    const f = fields[c.name];
    const range = f && f.type === "number" && !f.flag && f.min != null && f.max != null && f.max > f.min
      ? [f.min, f.max] : null;
    return { name: c.name, label, ratio, lo: ends[0], hi: ends[1], unit, p, level, base, range,
             ...(base != null && twoWay(term.variable) ? { twoWay: true } : {}) };
  });
}

// The rows with a category of two groups given from each side, so the way round the reader wants is there at the
// same size: "inland vs coastal 0.575" and "coastal vs inland 1.74" (which one the fit starts from is A–Z order).
export function bothWaysRows(rows) {
  return (rows || []).flatMap((row) => {
    if (!row.twoWay || !(row.ratio > 0)) return [row];
    const { twoWay: _both, ...one } = row;
    const term = termName(row.name);
    const ends = row.lo > 0 && row.hi > 0 ? [1 / row.hi, 1 / row.lo] : [null, null];
    return [one, { ...one, name: `${term.variable}[T.${row.base}]`, label: `${termName(`${term.variable}[T.${row.base}]`).label} vs ${term.level}`,
                   base: term.level, ratio: 1 / row.ratio, lo: ends[0], hi: ends[1] }];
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

// One effect as a labelled figure: "temp_C, per +1 °C: hazard ratio 1.15 (1.10 to 1.20, 90% two-sided)".
// For a small effect per unit it also gives the ratio per +10 (a size people think in); where
// per +1 misleads (the data spans 0.5 to 0.9, or 0 to 5,000), the ratio across the data's range.
// A category names its base level; one of two groups is given from each side, so nobody divides 1 by it.
// Numbers only: what a ratio means is in the guide.
export function effectText(row, ratioLabel = "hazard ratio") {
  const name = termName(row.name);
  const unit = row.unit ? ` ${row.unit}` : "";
  const subject = name.categorical
    ? `${name.label} vs ${row.base != null ? row.base : "the base level"}`
    : `${row.label && row.label !== row.name && !row.range ? row.label : name.label}, per +1${unit}`;
  // The row's level is text ("95%"): formatBound takes the fraction.
  const level = parseFloat(row.level || LEVEL_TEXT) / 100;
  const bound = (v, lo, hi) => formatBound(v, { lower: lo, upper: hi }, { level, form: "sentence" });
  if (row.additive) return `${subject}: added failure rate ${bound(row.value, row.lo, row.hi)}`;
  const r = row.ratio;
  let text = `${subject}: ${ratioLabel || "ratio"} ${bound(r, row.lo, row.hi)}`;
  const span = !name.categorical && row.range ? row.range[1] - row.range[0] : null;
  if (span != null && (span < 1 || span > 20) && r > 0) {
    const ok = row.lo != null && row.hi != null && row.lo > 0;
    text += `; across ${formatNumber(row.range[0])} to ${formatNumber(row.range[1])}${unit}: `
      + bound(r ** span, ok ? row.lo ** span : null, ok ? row.hi ** span : null);
  } else if (row.twoWay && r > 0) {
    const turned = row.lo > 0 && row.hi > 0 ? [1 / row.hi, 1 / row.lo] : [null, null];
    text += `; ${row.base} vs ${name.level}: ${bound(1 / r, ...turned)}`;
  } else if (!name.categorical && r > 0.95 && r < 1.05 && r !== 1) {
    text += `; per +10${unit}: ${formatNumber(r ** 10)}`;
  }
  return text;
}

// ---- Diagnostics -----------------------------------------------------------

// The P-P plot's largest gap between the data's fraction failed and the
// model's, in percentage points, and where: a labelled figure, no reading.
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
  return {
    gap,
    words: `Largest gap: ${formatNumber(pts, { sig: 2 })} percentage points, at ${when} (data ${formatPercent(e.F[at])}, model ${formatPercent(e.model_F[at])} failed).`,
  };
}

// The fitted curve against the data's own estimate: the same largest gap.
export function curveSummary(empirical, unit = "") {
  return ppSummary(empirical, unit);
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
    words: `Largest difference: at ${worst.k}${u}, ${formatNumber(c.failed[worst.i])} failed, model `
      + `${formatNumber(c.expected[worst.i], { sig: 2 })}.`,
  };
}

// The shape of a fitted hazard rate, as a label: rising, falling, falls then
// rises, rises then falls, or about level (within 20%). No reading of it.
export function hazardShape(x, h) {
  const pts = (x || []).map((v, i) => [v, h?.[i]]).filter(([, y]) => y != null && Number.isFinite(y) && y > 0);
  if (pts.length < 5) return null;
  const ys = pts.slice(Math.floor(pts.length * 0.05)).map(([, y]) => y);
  const first = ys[0];
  const last = ys[ys.length - 1];
  const lo = Math.min(...ys);
  const hi = Math.max(...ys);
  if (hi / lo < 1.2) return { shape: "level", words: "Hazard rate: about level (within 20%)" };
  const iLo = ys.indexOf(lo);
  const iHi = ys.indexOf(hi);
  if (iLo > 0 && iLo < ys.length - 1 && first > lo * 1.2 && last > lo * 1.2)
    return { shape: "bathtub", words: "Hazard rate: falls then rises" };
  if (iHi > 0 && iHi < ys.length - 1 && first < hi / 1.2 && last < hi / 1.2)
    return { shape: "hump", words: "Hazard rate: rises then falls" };
  return last > first
    ? { shape: "rising", words: "Hazard rate: rising" }
    : { shape: "falling", words: "Hazard rate: falling" };
}

// How many units' deviance residuals are beyond ±2.5 (poorly predicted).
export function oddUnits(deviance, limit = 2.5) {
  const ys = deviance?.y || [];
  const odd = ys.filter((v) => Math.abs(v) > limit).length;
  return {
    odd,
    words: `Units beyond ±${limit}: ${odd} of ${ys.length}`,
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

// The Parameters card's row for a model whose life was scaled for its conditions (modelAdjust.js): "Life
// factor ×8, assumed", and where the factor comes from. On a shared page and in a report too.
export function lifeFactorFact(results) {
  const a = results?.adjusted;
  if (a?.total_life_scale == null) return null;
  return { key: "life-factor", label: "Life factor", value: `×${formatNumber(a.total_life_scale, { sig: 4 })}, assumed`, bound: a.reason || null };
}
