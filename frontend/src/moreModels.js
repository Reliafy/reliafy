// The models of #179 / #72 / #63 in the fit wizard and on the result page:
// one-line descriptions, plain parameter names, the picker's grouping (rare
// models under "More models") and the Group by column of a shared-frailty fit.

// One plain line each, under the model picker.
export const MORE_DESCRIPTIONS = {
  beta: "Life as a fraction between 0 and 1 — a share of rated life, a proportion degraded.",
  beta4: "A Beta between a floor and a ceiling estimated from the data.",
  uniform: "Equally likely anywhere between a smallest and a largest value.",
  discretized_lognormal: "A lognormal on whole counts 1, 2, 3… — cycles or demands to failure.",
  discretized_gamma: "A gamma on whole counts 1, 2, 3… — cycles or demands to failure.",
  discretized_loglogistic: "A log-logistic on whole counts 1, 2, 3… — cycles or demands to failure.",
  royston_parmar: "A flexible spline curve for data no single distribution follows.",
  additive_hazards: "Covariates add to the failure rate, with no baseline shape assumed.",
  proportional_odds: "Covariates scale the odds of failure, with no baseline shape assumed.",
  buckley_james: "Covariates speed up or slow down time, with no distribution assumed.",
  weibull_frailty: "Weibull PH where units of one site or batch share a hidden risk.",
  exponential_frailty: "Exponential PH where units of one site or batch share a hidden risk.",
  lognormal_frailty: "Lognormal PH where units of one site or batch share a hidden risk.",
  gamma_frailty: "Gamma PH where units of one site or batch share a hidden risk.",
  cox_frailty: "Cox PH where units of one site or batch share a hidden risk.",
  weibull_cure: "Some units never fail: covariates on the share that can ever fail and on the Weibull life of the rest.",
  lognormal_cure: "Some units never fail: covariates on the share that can ever fail and on the lognormal life of the rest.",
  loglogistic_cure: "Some units never fail: covariates on the share that can ever fail and on the log-logistic life of the rest.",
  exponential_cure: "Some units never fail: covariates on the share that can ever fail and on the failure rate of the rest.",
  gamma_cure: "Some units never fail: covariates on the share that can ever fail and on the gamma life of the rest.",
  correlated_lives: "Two or more lives of one unit (left and right brake) from one dataset's columns, each with its own distribution, joined by a copula.",
};

// Plain names for the parameters (as LifeSummary's PARAMS: [label, "time"
// when the value is in the model's time unit, "rate" when per unit time]).
const RP = {
  gamma_0: ["Spline intercept γ₀"],
  gamma_1: ["Spline term γ₁"],
  gamma_2: ["Spline term γ₂"],
  gamma_3: ["Spline term γ₃"],
};
// A cure regression's baseline: its latency's parameters and the chance of ever failing at
// every covariate 0 (SurPyval's lfp_p).
const CURE_P = { lfp_p: ["Chance of ever failing p (covariates at 0)"] };
export const MORE_PARAMS = {
  weibull_cure: { alpha: ["Scale η", "time"], beta: ["Shape β"], ...CURE_P },
  lognormal_cure: { mu: ["Log-mean μ"], sigma: ["Log-std σ"], ...CURE_P },
  loglogistic_cure: { alpha: ["Scale α", "time"], beta: ["Shape β"], ...CURE_P },
  exponential_cure: { failure_rate: ["Failure rate λ", "rate"], ...CURE_P },
  gamma_cure: { alpha: ["Shape α"], beta: ["Rate β", "rate"], ...CURE_P },
  beta: { alpha: ["Shape α"], beta: ["Shape β"] },
  beta4: { alpha: ["Shape α"], beta: ["Shape β"], a: ["Lower end a", "time"], b: ["Upper end b", "time"] },
  uniform: { a: ["Lower end a", "time"], b: ["Upper end b", "time"] },
  discretized_lognormal: { mu: ["Log-mean μ"], sigma: ["Log-std σ"] },
  discretized_gamma: { alpha: ["Shape α"], beta: ["Rate β"] },
  discretized_loglogistic: { alpha: ["Scale α"], beta: ["Shape β"] },
  royston_parmar: RP,
};

// The picker's sections: the everyday groups first, then everything flagged
// ``more`` in one "More models" section at the end.
export function pickerGroups(options, covariateList) {
  const everyday = options.filter((d) => !d.more);
  const groups = covariateList
    ? [
        ["Proportional hazards", everyday.filter((d) => !d.effect || d.effect === "hazard")],
        ["Accelerated failure time", everyday.filter((d) => d.effect === "aft")],
        ["Proportional odds", everyday.filter((d) => d.effect === "odds")],
        ["Additive hazards", everyday.filter((d) => d.effect === "additive")],
      ]
    : [
        ["Continuous", everyday.filter((d) => !d.nonparametric && !d.discrete)],
        ["Discrete", everyday.filter((d) => d.discrete)],
        ["Non-parametric", everyday.filter((d) => d.nonparametric)],
      ];
  return [...groups, ["More models", options.filter((d) => d.more)]].filter(([, list]) => list.length);
}

// The models that need each failure's exact age: offered greyed for data whose failures were found at
// inspections (a last-seen-working and a found-failed column), where the server refuses them.
export const exactAgesOnly = (d) => d?.id === "cox_ph" || Boolean(d?.semi || d?.frailty);
export const WINDOWS_BLOCK = "needs exact failure ages; for inspection windows, use Weibull PH, or Compare groups on the dataset";
export const inspectionWindows = (mapping) => !!mapping?.xl && !!mapping?.xr && !mapping?.i;
export const pickerOption = (d, mapping) => {
  return inspectionWindows(mapping) && exactAgesOnly(d) ? { value: d.id, label: d.name, disabled: true, hint: WINDOWS_BLOCK } : { value: d.id, label: d.name };
};

// The column mapping sent with a fit: the Group by column for a
// shared-frailty model, and never for any other (the server refuses it).
export function withGroup(mapping, selected, group) {
  const { group: _drop, ...rest } = mapping || {};
  return selected?.frailty && group ? { ...rest, group } : rest;
}

// What stops a fit before it's sent, in words (null when nothing does).
export function groupProblem(selected, group) {
  return selected?.frailty && !group ? "Choose the Group by column — the site, batch or unit each row belongs to." : null;
}

// Best fit's scores, for its picker (the first is the default).
export const CRITERION_CHOICES = [
  { value: "aic", label: "AIC (the usual choice)" },
  { value: "aic_c", label: "AICc (few failures)" },
  { value: "bic", label: "BIC (favours simpler)" },
  { value: "neg_ll", label: "Negative log-likelihood (no penalty)" },
];
export const CRITERION_HELP = {
  aic: "Rewards fit and charges a little for each parameter. The usual choice.",
  aic_c: "AIC with a larger charge when there are few failures. Use it under about 40 failures.",
  bic: "Charges more for parameters, so it prefers simpler distributions as the data grows.",
  neg_ll: "How well each fits, with no charge for parameters. It always favours the most flexible distribution, so use it only to compare equal-sized models.",
};

// A shared frailty's own distribution (a Cox frailty has the gamma only).
export const FRAILTY_FAMILIES = [
  { value: "gamma", label: "Gamma (the usual choice)" },
  { value: "lognormal", label: "Log-normal (heavier tail)" },
];
export const familyApplies = (selected) => Boolean(selected?.frailty) && selected.id !== "cox_frailty";

// The fit options a regression sends besides Cox's: the frailty family, only
// when it is not the default and applies to the model.
export function frailtyFitOptions(selected, fitOpts) {
  return familyApplies(selected) && fitOpts?.frailty_family && fitOpts.frailty_family !== "gamma"
    ? { frailty_family: fitOpts.frailty_family } : null;
}
