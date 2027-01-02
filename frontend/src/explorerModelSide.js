// The Explorer's life-model panel (ModelTable.jsx ModelSide): its answer in one sentence, its key
// facts as Panel rows (Shape β, Scale η with its unit, each over its bound in the Panel's one form)
// and its parameter table's labels by meaning (paramLabels.js), as the model page's LifeAside has
// them. Never SurPyval's raw names (alpha, beta).
import { formatBound, formatNumber } from "./format.js";
import { PARAMS, paramLabel } from "./paramLabels.js";
import { boundText } from "./components/panel.js";
import { unitWord } from "./explorerModels.js";

const byId = (model, id) => (model?.numbers || []).find((n) => n.id === id) || null;
const fmt = (v) => formatNumber(v);

// The distribution behind a saved model: a typed-in one says it; else its kind in words
// ("Weibull", "Log-logistic", "Weibull (Bayesian)") read against the parameter labels' names.
export function modelDistId(model) {
  if (!model) return null;
  if (model.entered?.distribution) return model.entered.distribution;
  const name = String(model.kind || "").replace(/\(.*\)/, "").trim().toLowerCase().replace(/[^a-z]/g, "");
  return Object.keys(PARAMS).find((k) => k === name || k.replace(/_/g, "") === name) || null;
}

// A number's bound, the Panel's way: "1,260–1,630 hours · 90% two-sided"; a Bayesian update's
// "… · 90% two-sided credible"; a one-sided lower bound "≥ 1,260 hours · 90% one-sided".
export function factBound(n, model) {
  if (!n || n.lower == null) return null;
  const unit = n.unit ? unitWord(n.unit) : "";
  const lo = fmt(n.lower);
  const hi = n.upper != null ? fmt(n.upper) : null;
  if (n.bound === "credible" || model?.credible) {
    if (hi == null) return null;
    return formatBound(null, { lower: n.lower, upper: n.upper }, { level: model?.credible_level || 0.9, unit, credible: true }) || null;
  }
  if (hi == null || n.bound === "lower") return boundText({ lo, unit, level: n.level || 0.9, side: "lower" });
  return boundText({ lo, hi, unit, level: model?.ci_level ?? 0.9 }) || null;
}

const valueText = (n) => `${fmt(n.value)}${n.unit ? ` ${unitWord(n.unit)}` : ""}`;

// The key facts: a Weibull's Shape β and Scale η (an accelerated-life model's characteristic life
// at its reference), an exponential's MTBF, a repairable model's rate, an adjusted model's hazard
// ratio. Each with its unit and its bound.
export function modelFacts(model) {
  if (!model) return [];
  const facts = [];
  const shape = byId(model, "shape");
  const life = byId(model, "char_life");
  const alt = !!byId(model, "reference");
  if (shape) facts.push({ key: "shape", label: "Shape β", value: fmt(shape.value), bound: factBound(shape, model) });
  if (life) facts.push({ key: "char_life", label: alt ? "Characteristic life" : "Scale η", value: valueText(life), bound: factBound(life, model) });
  const mtbf = byId(model, "mtbf");
  if (mtbf) facts.push({ key: "mtbf", label: "MTBF", value: valueText(mtbf), bound: factBound(mtbf, model) });
  const rate = byId(model, "rate");
  if (rate) facts.push({ key: "rate", label: "Rate", value: rate.text || valueText(rate), bound: factBound(rate, model) });
  const hr = byId(model, "hr");
  if (hr) facts.push({ key: "hr", label: "Hazard ratio", value: `×${fmt(hr.value)}` });
  return facts;
}

// The answer in one sentence. A Weibull: when 63% have failed (its scale) and what the shape says
// about the failure rate, only as far as its interval does; anything else: its headline, as before.
export function modelAnswer(model, fallback = "") {
  const shape = byId(model, "shape");
  const life = byId(model, "char_life");
  if (shape && life && !byId(model, "reference")) {
    const lo = shape.lower;
    const hi = shape.upper;
    const pattern = lo != null && lo > 1 ? "the failure rate rises with age (β above 1)"
      : hi != null && hi < 1 ? "the failure rate falls with age (β below 1)"
      : lo != null && hi != null ? "β's interval includes 1, so a constant failure rate fits too"
      : shape.value > 1.05 ? "the failure rate rises with age (β above 1)"
      : shape.value < 0.95 ? "the failure rate falls with age (β below 1)" : "the failure rate is about constant (β near 1)";
    return `About 63% have failed by ${valueText(life)}; ${pattern}.`;
  }
  return fallback;
}

// A parameter table row's label by its meaning ("Scale η (hours)", "Shape β"); a part of a model
// with parts first ("Wear: Shape β").
export function paramRowLabel(distId, p, unit = "") {
  const label = paramLabel(distId, p.name, unit);
  return p.label ? `${p.label}: ${label}` : label;
}
