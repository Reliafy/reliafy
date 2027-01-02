---
family: regression
title: "Regression models"
description: "Life as a function of covariates — proportional hazards, accelerated failure time, proportional odds and additive hazards, across seven baseline distributions plus Cox."
---

These answer a different question from a plain distribution: not *how long does
this last?* but **what changes it?** Temperature, load, supplier, operating mode
— a covariate is anything you recorded alongside the failure time that might
matter.

Every model here pairs a **baseline distribution** with an **effect type**, and
it's the effect type that determines how you read the coefficients. Reliafy
reports each coefficient with a 90% interval; an interval spanning zero means
the data can't distinguish that covariate from no effect.

**In Python:** these are [SurPyval](https://github.com/derrynknife/SurPyval)'s
regression models. Its [regression modelling docs](https://surpyval.readthedocs.io/en/latest/Regression%20Modelling%20with%20SurPyval.html)
fit them in code.

### Proportional hazards (`*_ph`)

Covariates multiply the hazard by a constant factor at every age.

```
h(t | z) = h₀(t) · exp(β·z)
```

`exp(β)` is the **hazard ratio**: 1.5 means 50% more failure rate per unit of
that covariate, at any age. The key assumption is *proportionality* — the ratio
doesn't change over time. If a covariate matters more to old units than new
ones, that assumption is violated and the fit will average the two.

### Accelerated failure time (`*_aft`)

Covariates stretch or compress the time axis, as though the clock runs faster.

```
t(z) = t₀ · exp(−β·z)
```

`exp(−β)` is the **time ratio**: what the life is multiplied by (below 1, a
shorter life); the item ages `exp(β)` times as fast. This is the natural frame for stress: doubling the
load doesn't just raise the instantaneous risk, it makes everything happen
sooner. It's also the model underneath accelerated life testing and
load-sharing.

### Proportional odds (`*_po`)

Covariates multiply the *odds* of failure rather than the hazard.

```
F(t|z)/R(t|z) = exp(−β·z) · F₀(t)/R₀(t)
```

`exp(−β)` is the **odds ratio**: what the odds of having failed by any age are
multiplied by (above 1, more failures). Useful when effects appear to converge over time
— proportional odds allows hazard ratios that shrink toward 1 with age, which
proportional hazards cannot.

### Additive hazards (`*_ah`)

Covariates add to the hazard instead of scaling it.

```
h(t | z) = h₀(t) + β·z
```

Coefficients are read on the hazard's own scale (excess failures per unit time),
not as a ratio — which is often the more natural quantity for risk attribution.
**Watch out:** nothing constrains the total hazard to stay positive, so a large
negative coefficient can drive the cumulative hazard below zero and push
reliability above 1. Reliafy warns you when that happens; the fix is to choose a
different effect type rather than to trust the numbers.

### Choosing between them

Start with proportional hazards — it's the convention, and the hazard ratio is
the most widely understood output. Move to AFT when the covariate is a stress
and you think in terms of accelerated clocks, to proportional odds when effects
fade with age, and to additive hazards when you want excess risk rather than a
ratio. If you only care about *whether* a covariate matters and not about
absolute lives, `cox_ph` makes the fewest assumptions of all.


## weibull_ph

A Weibull baseline — the usual choice, since its shape parameter already spans infant mortality, random and wear-out behaviour. Covariates act by multiplying the hazard — see **proportional hazards** above for how to read the coefficients (hazard ratio).

## exponential_ph

A constant-hazard baseline. The simplest option: all age-dependence is assumed away, so the covariates carry the entire story. Covariates act by multiplying the hazard — see **proportional hazards** above for how to read the coefficients (hazard ratio).

## lognormal_ph

A lognormal baseline — right-skewed, with a hazard that rises then falls. Suits fatigue and degradation-driven failure. Covariates act by multiplying the hazard — see **proportional hazards** above for how to read the coefficients (hazard ratio).

## normal_ph

A Normal baseline — symmetric with a steadily rising hazard. Fits tight wear-out, but admits negative times. Covariates act by multiplying the hazard — see **proportional hazards** above for how to read the coefficients (hazard ratio).

## gamma_ph

A Gamma baseline, appropriate when failure follows an accumulation of shocks or stages. Covariates act by multiplying the hazard — see **proportional hazards** above for how to read the coefficients (hazard ratio).

## logistic_ph

A logistic baseline — symmetric like Normal but heavier in the tails. Covariates act by multiplying the hazard — see **proportional hazards** above for how to read the coefficients (hazard ratio).

## gumbel_ph

A smallest-extreme-value baseline — the weakest-link case, and the log-scale relative of the Weibull. Covariates act by multiplying the hazard — see **proportional hazards** above for how to read the coefficients (hazard ratio).

## loglogistic_ph

A log-logistic baseline — like the lognormal, the hazard rises then falls, but with a heavier tail, and its survival has a closed form. Covariates act by multiplying the hazard — see **proportional hazards** above for how to read the coefficients (hazard ratio).

## cox_ph

**Semi-parametric.** Estimates covariate effects *without* assuming any baseline shape — the baseline hazard is left completely unspecified and only the ratios are estimated.

Use it when you care about **how much a covariate matters** rather than about absolute lives: it makes the weakest assumption of anything here. The cost is that it can't give you an absolute reliability curve or an MTTF, because there's no baseline to integrate. Reach for a parametric PH model when you need those.

## weibull_aft

A Weibull baseline — the usual choice, since its shape parameter already spans infant mortality, random and wear-out behaviour. Covariates act by scaling time to failure — see **accelerated failure time** above for how to read the coefficients (time ratio).

## exponential_aft

A constant-hazard baseline. The simplest option: all age-dependence is assumed away, so the covariates carry the entire story. Covariates act by scaling time to failure — see **accelerated failure time** above for how to read the coefficients (time ratio).

## lognormal_aft

A lognormal baseline — right-skewed, with a hazard that rises then falls. Suits fatigue and degradation-driven failure. Covariates act by scaling time to failure — see **accelerated failure time** above for how to read the coefficients (time ratio).

## normal_aft

A Normal baseline — symmetric with a steadily rising hazard. Fits tight wear-out, but admits negative times. Covariates act by scaling time to failure — see **accelerated failure time** above for how to read the coefficients (time ratio).

## gamma_aft

A Gamma baseline, appropriate when failure follows an accumulation of shocks or stages. Covariates act by scaling time to failure — see **accelerated failure time** above for how to read the coefficients (time ratio).

## logistic_aft

A logistic baseline — symmetric like Normal but heavier in the tails. Covariates act by scaling time to failure — see **accelerated failure time** above for how to read the coefficients (time ratio).

## gumbel_aft

A smallest-extreme-value baseline — the weakest-link case, and the log-scale relative of the Weibull. Covariates act by scaling time to failure — see **accelerated failure time** above for how to read the coefficients (time ratio).

## loglogistic_aft

A log-logistic baseline — like the lognormal, the hazard rises then falls, but with a heavier tail, and its survival has a closed form. Covariates act by scaling time to failure — see **accelerated failure time** above for how to read the coefficients (time ratio).

## weibull_po

A Weibull baseline — the usual choice, since its shape parameter already spans infant mortality, random and wear-out behaviour. Covariates act by multiplying the odds of failure — see **proportional odds** above for how to read the coefficients (odds ratio).

## exponential_po

A constant-hazard baseline. The simplest option: all age-dependence is assumed away, so the covariates carry the entire story. Covariates act by multiplying the odds of failure — see **proportional odds** above for how to read the coefficients (odds ratio).

## lognormal_po

A lognormal baseline — right-skewed, with a hazard that rises then falls. Suits fatigue and degradation-driven failure. Covariates act by multiplying the odds of failure — see **proportional odds** above for how to read the coefficients (odds ratio).

## normal_po

A Normal baseline — symmetric with a steadily rising hazard. Fits tight wear-out, but admits negative times. Covariates act by multiplying the odds of failure — see **proportional odds** above for how to read the coefficients (odds ratio).

## gamma_po

A Gamma baseline, appropriate when failure follows an accumulation of shocks or stages. Covariates act by multiplying the odds of failure — see **proportional odds** above for how to read the coefficients (odds ratio).

## logistic_po

A logistic baseline — symmetric like Normal but heavier in the tails. Covariates act by multiplying the odds of failure — see **proportional odds** above for how to read the coefficients (odds ratio).

## gumbel_po

A smallest-extreme-value baseline — the weakest-link case, and the log-scale relative of the Weibull. Covariates act by multiplying the odds of failure — see **proportional odds** above for how to read the coefficients (odds ratio).

## loglogistic_po

A log-logistic baseline — like the lognormal, the hazard rises then falls, but with a heavier tail, and its survival has a closed form. Covariates act by multiplying the odds of failure — see **proportional odds** above for how to read the coefficients (odds ratio). For the log-logistic baseline, proportional odds and accelerated failure time are the same model: the odds coefficient is minus the shape times the time coefficient, and the fit is identical.

## weibull_ah

A Weibull baseline — the usual choice, since its shape parameter already spans infant mortality, random and wear-out behaviour. Covariates act by adding to the hazard — see **additive hazards** above for how to read the coefficients (additive effect).

## exponential_ah

A constant-hazard baseline. The simplest option: all age-dependence is assumed away, so the covariates carry the entire story. Covariates act by adding to the hazard — see **additive hazards** above for how to read the coefficients (additive effect).

## lognormal_ah

A lognormal baseline — right-skewed, with a hazard that rises then falls. Suits fatigue and degradation-driven failure. Covariates act by adding to the hazard — see **additive hazards** above for how to read the coefficients (additive effect).

## normal_ah

A Normal baseline — symmetric with a steadily rising hazard. Fits tight wear-out, but admits negative times. Covariates act by adding to the hazard — see **additive hazards** above for how to read the coefficients (additive effect).

## gamma_ah

A Gamma baseline, appropriate when failure follows an accumulation of shocks or stages. Covariates act by adding to the hazard — see **additive hazards** above for how to read the coefficients (additive effect).

## logistic_ah

A logistic baseline — symmetric like Normal but heavier in the tails. Covariates act by adding to the hazard — see **additive hazards** above for how to read the coefficients (additive effect).

## gumbel_ah

A smallest-extreme-value baseline — the weakest-link case, and the log-scale relative of the Weibull. Covariates act by adding to the hazard — see **additive hazards** above for how to read the coefficients (additive effect).

## loglogistic_ah

A log-logistic baseline — like the lognormal, the hazard rises then falls, but with a heavier tail, and its survival has a closed form. Covariates act by adding to the hazard — see **additive hazards** above for how to read the coefficients (additive effect).

## additive_hazards

**Semi-parametric additive hazards** (Lin and Ying): covariates add to an
unspecified baseline hazard, `h(t | z) = h₀(t) + β·z`, the additive analogue of
`cox_ph`.

Each coefficient is the excess failure rate per unit of its covariate, with a
90% interval and p-value. There is no likelihood, so no AIC — judge it by how
well it ranks the units (Validation). Right-censored data only. **Watch out:**
nothing keeps the total hazard positive; Reliafy warns when the reliability
would rise above 1.

## proportional_odds

**Semi-parametric proportional odds:** covariates multiply the odds of failure
over an unspecified baseline, the odds analogue of `cox_ph`. `exp(β)` is an
**odds ratio**, with intervals from the profile likelihood.

Use it when a covariate's effect fades with age. Right-censored data, with
delayed entry allowed.

## buckley_james

**Semi-parametric AFT** (Buckley and James): covariates scale log time, with
the error distribution left unspecified — the time-scale analogue of `cox_ph`.
`exp(−β)` is the **time ratio**, what the life is multiplied by.

It has no standard errors in closed form, so the 90% intervals come from 200
bootstrap resamples (with a fixed seed, so they never change). No likelihood, so
no AIC; no hazard or density either, only the survival curve. Right-censored
data only.

## weibull_frailty

**Weibull PH with a shared frailty:** every unit of a group — a site, a batch, a
customer — shares a random multiplier on its hazard, for what makes some groups
fail sooner that the covariates don't record. Choose the group column as
**Group by**.

Alongside the coefficients (hazard ratios, conditional on the frailty) you get
`θ`, the spread between groups, with a 90% profile-likelihood interval: one
that reaches 0 means the groups may not differ at all. Each group's frailty is
listed too — above 1 fails sooner than average. Right-censored data only.

## exponential_frailty

An exponential baseline with a shared frailty over the Group by column — see
`weibull_frailty` for how to read `θ` and each group's frailty.

## lognormal_frailty

A lognormal baseline with a shared frailty over the Group by column — see
`weibull_frailty` for how to read `θ` and each group's frailty.

## gamma_frailty

A gamma baseline (shape and rate) with a shared gamma frailty over the Group by
column — see `weibull_frailty` for how to read `θ` and each group's frailty.

## cox_frailty

**Cox PH with a shared frailty:** the semi-parametric version, with no baseline
shape assumed. `θ`'s 90% interval here is a Wald interval. As for `cox_ph`, it
gives covariate effects and the spread between groups rather than absolute
lives.

## weibull_cure

**Weibull cure regression** (a mixture-cure model, or a limited failure
population with covariates): some units never fail — they don't have the
defect, or the failure mode doesn't apply to them — and the covariates act on
two things at once:

- **the chance a unit can ever fail**, `p`, through a logistic link. Each
  covariate's `exp(β)` is an **odds ratio of ever failing**: above 1, units
  with more of it are likelier to be able to fail at all.
- **the life of the units that can fail**, a Weibull with the covariates on
  its scale `α`. Each covariate's ratio is a **time ratio**, what that life is
  multiplied by.

The reliability levels off at the share that never fails rather than falling
to 0: `R(t | z) = 1 − p(z) + p(z)·R_W(t | z)`. The baseline row `p` is the
chance of ever failing with every covariate at 0, and the result also gives the
share that never fails at the covariate means. Both parts are fitted together
by maximum likelihood (SurPyval's `MixtureCure`), with every censoring and
truncation the other parametric regressions take, and 90% Wald intervals. The
reliability's confidence band and the B-lives' bounds are SurPyval's
Fisher-matrix ones for the whole population (`cb`, `quantile_cb`); a B-life
past the share that can ever fail has no value, and there's no MTTF. When the
share that can ever fail is at its limit (within 0.01% of 0% or 100%) or the
fit's covariance isn't positive definite, or the B-lives' lower bounds don't
rise with the B-level, the app gives no bounds and says why. Use
it when many units are still running long after the others failed and a
plain Weibull would predict they all fail eventually. Without covariates, the
same model is a plain distribution with **Limited failure population** ticked.

## lognormal_cure

A cure regression with a lognormal life for the units that can fail, the
covariates on its log-mean `μ` — see `weibull_cure` for the two parts and
their ratios.

## loglogistic_cure

A cure regression with a log-logistic life, the covariates on its scale `α` —
see `weibull_cure`.

## exponential_cure

A cure regression with a constant failure rate for the units that can fail,
the covariates on the rate; the time ratio is the inverse of the rate's ratio
— see `weibull_cure`.

## gamma_cure

A cure regression with a gamma life, the covariates on its rate `β` — see
`weibull_cure`.
