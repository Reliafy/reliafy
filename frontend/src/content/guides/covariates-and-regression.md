---
title: "Fit a model with covariates (regression)"
task: "How much do temperature, load or duty change how long my equipment lasts?"
category: "Life data modelling"
prerequisites: "Life data with one or more columns that might affect life: a temperature, a load, a duty, a site. For a load that changes during a unit's life, one row per stretch at each value."
related_href: "/models/new"
related_label: "Fit a model"
order: 9
---

A plain non-repairable model gives one answer for every unit. Real units don't all run
the same way. Seals on a hot line fail sooner than seals on a cool one, and a
pump at 90% duty wears faster than one at 60%. A regression model, also called
a covariate model, measures how much each of those factors changes life. You
can then ask the model about any operating condition, including ones you
haven't tested.

The factors are called **covariates**. Use one when you want to know *how much*
it matters. If you only want to know *whether* two groups differ, comparing
them is simpler: see [find out whether a change made a difference](/guides/compare-groups).

## Your data

One row per unit, with its time, whether it failed, and a column per covariate:

```
hours,censored,temp_C,load
1350,0,60,0.5
2200,1,60,0.5
950,0,60,0.9
```

The sample *Valve seal life vs. temperature & load* is 32 seals like this,
tested at 60, 80 and 100 °C and at two loads.

## Add the covariates

The covariates are part of the dataset's reading: when you upload it under
[Data](/data) → **New dataset**, every column that isn't the time, the status or another role
is one of its **Covariates (Z)**, apart from ids, dates and free text, which start as
*not used* (one tap includes one). See
[fit your first non-repairable model](/guides/fit-your-first-model).

Start a new model under **Modelling → Models → Non-repairable**, choose **Fit to
data** and pick the dataset. On the **Model** step choose **Regression on Z**:
every covariate starts ticked; untick any you don't want. Give each one a unit
if you like (°C, kN); it's shown with its input and its coefficient.

![The Model step with temp_C and load ticked as covariates](/guides/img/cov-01-covariates.png)

Text columns, such as a site or a supplier, need **Advanced formula**. Write a
formula over your columns, such as `temp_C + load + site`, and categories are
expanded for you. A formula can also hold interactions (`temp_C:load`) when
one factor's effect depends on another.

## Choose a regression

With covariates ticked, the **Model** step offers regressions instead of plain
distributions, in four families. They differ in *how* a covariate acts:

- **Proportional hazards (PH)**: a covariate multiplies the failure rate. Each
  +1 °C makes failure, say, 15% more likely at every age. This is the usual
  starting point. **Cox PH (semi-parametric)** does the same without assuming
  a distribution for the baseline. It needs each failure's exact age. For failures found
  at inspections (last seen working, found failed), use **Weibull PH** or another
  regression with a distribution; to test two or more groups without one, open
  the dataset and use **Compare groups**.
- **Accelerated failure time (AFT)**: a covariate speeds up or slows down
  time. Each +1 °C makes the seal age as if 2.5% more hours had passed. This is
  the natural reading for a stress that wears a part out faster.
- **Proportional odds (PO)**: a covariate multiplies the odds of having failed.
  Its effect fades with age.
- **Additive hazards (AH)**: a covariate adds a fixed amount to the failure
  rate rather than multiplying it.

Each family comes with several baselines to pick from: Weibull, exponential,
lognormal, gamma, **log-logistic** (a hazard that rises, then falls, with a
heavier tail than the lognormal), normal, logistic and Gumbel. If you don't
know which, fit two or three and compare them in the Diagnostics tab. For the
log-logistic, proportional odds and accelerated failure time are the same
model: they fit identically and only the coefficients are written differently.

Under **More models** there are semi-parametric versions (Lin-Ying additive
hazards, proportional odds, Buckley-James AFT) and **shared frailty** models.
A frailty model is for units grouped by site or batch that share a hidden risk:
choose its **Group by (site or batch)** column and the fit says how much the
groups differ. **Frailty distribution** sets how that hidden risk varies:
**Gamma** is the usual choice, **Log-normal** has a heavier tail, so a few very
frail sites stand out without dragging the rest (Cox PH with frailty takes the
gamma only).

### When some units never fail: cure regression

Sometimes a share of the units will never fail by the mode you're modelling:
they don't have the defect, or the failure mode doesn't apply to them. Their
reliability levels off instead of falling to zero, and many units are still
running long after the others failed. Under **More models**, the **cure
regression** models (**Weibull cure regression**, and the lognormal,
log-logistic, exponential and gamma ones) fit that, with the covariates acting
on two parts at once:

- **Chance of ever failing**: each covariate's **odds ratio of ever failing**.
  Above 1, units with more of it are likelier to be able to fail at all.
- **Life of the units that can fail**: each covariate's **time ratio**, what
  that life is multiplied by.

The **Effects** tab draws one chart per part, each with its 90% two-sided
intervals, and the side panel gives the baseline (every covariate at 0, with
**Chance of ever failing p**) and the **Share that never fails** at the
calculator's covariate values, with the **Share that can ever fail** there and
its 90% two-sided interval (the delta method on its logit, from the fit's
covariance). The **Calculator** gives the reliability at any
covariates, with its bound as for the other parametric regressions; both
settle at the share that never fails. The **Model characteristics** tab gives the B-lives with
their 90% one-sided lower bounds; a B-life past the share that can ever fail
shows none, and so does the MTTF. When almost every unit (or almost none) can
fail, the fit can't work out its uncertainty: the Calculator and the B-lives
then show no bound and say why. Without covariates, the
same model is a plain distribution with **Limited failure population** ticked
under **Advanced fit options**; its **Share that can ever fail, p** has a 90%
two-sided interval too (on the logit scale), and so do its other parameters.
The model reference has the formula.

For **Cox PH**, **Advanced Cox options** set how **Tied failure times** are
handled (Efron by default), a column to **Stratify by** (each level gets its
own baseline, with shared covariate effects), and a column to **Cluster robust
errors by** when several rows come from one unit.

For a stress you want to extrapolate to use conditions, an
[accelerated life model](/guides/accelerated-life-testing) is the purpose-built
tool. Choose a regression here when the covariates describe how units are run
in service.

## Read the effects

Fit the seal data with **Weibull PH** (the sample model *Valve seal life —
Weibull PH on temp & load* is this fit). It opens on the **Effects** tab: a
chart of each covariate's hazard ratio with its 90% interval (1 means no
effect), each effect as a labelled figure (*temp_C, per +1 °C: hazard ratio
1.15 (1.11 to 1.19, 90% two-sided)*), and the baseline beside them. The chart draws
each number across its data's range (temp_C from 60 to 100 °C, load from 0.5
to 0.9), so the effects share one scale; the list gives the ratio per +1. The **Data** tab
has every coefficient:

| Covariate | β | 90% interval | Hazard ratio e^β |
|---|---|---|---|
| temp_C | 0.138 | 0.101 to 0.176 | 1.148 |
| load | 5.32 | 3.39 to 7.26 | 205 |

![The Effects tab: each covariate's hazard ratio with its interval, and each effect listed](/guides/img/cov-02-coefficients.png)

Read the **hazard ratio** as "per +1 of the covariate, the failure rate is
multiplied by this". So each extra degree multiplies it by 1.148, and 10 °C
hotter multiplies it by 1.148¹⁰ ≈ 4. The load's ratio looks huge only because
load runs from 0.5 to 0.9: going from 0.5 to 0.9 multiplies the failure rate by
e^(5.32 × 0.4) ≈ 8.4.

An interval for β that doesn't include 0 (a ratio that doesn't include 1) means
the covariate clearly matters. Both do here. The **Data** tab also gives each
coefficient's standard error and its p-value (the Wald test that it is 0).

When the only covariate is a grouping (a text column such as a design or a
supplier, or a 0/1 flag), the **Effects** tab adds **Log-rank test by
group**: the test's χ² and p-value on the data (p = 0.018 here), and each
group's median life from its own data. A small p-value means a difference this
big would rarely arise by chance if the groups had the same life. The line under the model's name gives the same p-value.

A proportional-odds model reports an **odds ratio**: per +1 of the covariate,
the odds that a unit has already failed are multiplied by this number, and the
effect fades as units age. An additive-hazards model reports an **added failure
rate**: per +1 of the covariate, the failure rate rises by this amount per unit
of time, whatever the age. It is not a ratio, so a negative number means the
covariate lowers the failure rate.

An AFT model reports a **time ratio** instead: what the life is multiplied by.
For the same data, **Weibull AFT** gives temp_C a time ratio of 0.976: each
extra degree makes the seal age 2.5% faster, so its life is 2.4% shorter. The
two views agree. For a Weibull, the hazard ratio is how much faster it ages
raised to the shape β: 1.025^5.58 ≈ 1.148.

## Ask about one operating condition

The **Calculator** tab answers for the covariate values you type in the row
above its chart: reliability at a time, or a time at a reliability, each with
its bound. It starts with each number at its data mean and each text covariate
at its base level, the one the Effects tab compares against, and says so under
the row. With **Age now** set, the answer is the model's value with no bound,
and the Calculator says why: clear it for the value from new with its bound.
The answer card lists the covariate values it used ("At hours_aged 1,635"),
and a number typed outside the range the data covered gets an extrapolation
note naming that range ("past the data's range (0 to 1,000)"). The age is
counted at the values typed for the whole time: a unit that ran at other
conditions before is not the same age at these. **+ Compare another** draws another set of values on the same chart,
such as the same seal at 60 °C and at 100 °C. With a text covariate, the new set
starts at the next value not yet shown (design B beside design A), so comparing
groups takes one click. The **Model characteristics** tab
gives the B-lives and the MTTF at those values, with their bounds. A Weibull PH
model shares one shape across every group, so its B10 for one group can differ
from a Weibull fitted to that group alone; fit each group on its own when they
may wear out differently.

## Check the model holds

The **Diagnostics** tab asks whether you can trust the model, in three groups.

**Assumptions.** *Does each effect stay constant over time?* For PH models, the
**Grambsch-Therneau test** on the Schoenfeld residuals checks the core
assumption: that each covariate's effect stays the same over time. A p-value
above 0.05 (0.69 here) means one hazard ratio per covariate describes the data.
Beside it, *Is each effect a straight line?* (the martingale residuals) and
*Any odd units?* (the deviance residuals: units beyond ±2.5 are poorly
predicted). **Test details and residuals** opens the per-covariate tests. If
the assumption fails, try an AFT or PO model, or stratify a Cox model on the
offending column.

With one covariate that is a category (a supplier, a material) of two to six groups,
*Does each group's curve follow its data?* draws the model's curve for each group
over that group's own estimate, with no distribution assumed, and gives the largest
gap between them. The same picture opens the **Effects** tab. It needs no exact
failure ages, so failures found at inspections have it. They have no residual
plots, which do need them, and the page says so.

For the other families the card is **Do the model's own assumptions hold?**:
a table of tests, each with its statistic and p-value. A proportional-odds or additive-hazards model is tested for an
effect that changes with age. An AFT or PO model is also checked for its
baseline (does another distribution fit more than 2 AIC points better?), for
each covariate acting in a straight line, and for predicted survival matching
what happened. A frailty model is tested for whether the groups differ at all.
SurPyval tests at the 5% level: a p-value under 0.05 says the data don't fit
that assumption, and is a reason to try another family or baseline. Buckley-James has no such checks; judge it by its ranking score.

**Predictive accuracy.** **Harrell's C** is how often the model ranks the unit
that failed first as the riskier one (0.87 for the seals: strong). The
**integrated Brier score** is the prediction error, against one survival curve
for every unit. Here the covariates cut it by 63%.

**Fit statistics.** The log-likelihood, AIC, AICc and BIC, to compare with
another model fitted to the same data.

## Covariates that change over time

Sometimes a covariate changes during a unit's life. A pump runs at 60% load for
1,500 hours, then 90% until it fails. Give each unit one row per stretch at one
set of values:

```
pump,start_h,stop_h,censored,load_pct
P-01,0,1500,1,90
P-01,1500,3700,1,75
P-01,3700,4289,0,90
```

Under **Advanced (regression): covariates**, tick **Covariates change over
time** and choose how the rows are laid out:

- **Start and stop rows**: each row is one stretch, from **Start of the row**
  to **End of the row**, and **Did the row end in a failure?** says whether the
  unit failed at its end.
- **Timeline rows**: each row is a change, with its values holding until the
  unit's next row. The last row is the failure or removal.

Then choose the **Item** column that says which unit each row belongs to.
Reliafy recognises start and stop columns and turns this on for you when it
can. A saved dataset laid out like this is tagged **Time-varying covariates**,
and its page offers **Fit a non-repairable model with covariates (readings
that change over time)**, which opens the fit with these columns already mapped. The Model step then offers the regressions that can follow a changing
covariate (the PH, AFT, PO and AH families and Cox PH). What you get is a
covariate model like any other, fitted from readings that change over time: it
can drive an RBD block and fly missions as any covariate model does.

The result's **Calculator** takes a **Covariate schedule**: the value from time
0, then **+ Add a change** for each step. The sample *Pump bearings — Weibull
PH on changing load* opens on 60% load, stepping to 90% at 4,800 hours. The
curve bends down at the step, and the answer is for that schedule: R(6,000
hours) = 36%, at least 26% at 90% confidence.

![A changing-load model's calculator: 60% load, then 90% from 4,800 hours](/guides/img/cov-03-schedule.png)

Its **Effects** tab lists each covariate's hazard ratio with its 90% interval,
and **Model characteristics**
gives the B-lives and the mean life along the Calculator's schedule.

## Use it elsewhere

Save the model and it can drive a block in a
[reliability block diagram](/guides/build-an-rbd). The block takes the covariate
values to run at, or a schedule of them over time instead: set them with **Set
covariates** on the diagram's Calculator. Until you do, a number runs at the
data's mean and a category at its most common level. The result names the value
each block used under **Covariates used**, and marks any you didn't set as
"not set". In a non-repairable
diagram the schedule is worked out exactly. In a repairable diagram it follows
the plant's clock: a repaired or replaced unit carries on under the load in
force at that time. Each unit's life then depends on when it starts, so those
figures are simulated (Pro). A mission phase can give a covariate a schedule of
its own too (see [model a mission in phases](/guides/phased-missions)).

## Run it yourself in Python

**Download as Python**, first in the model page's **⋯** menu, gives a script that refits a covariate model (however it was fitted, readings that change over time included) with
SurPyval from its data and prints the numbers on the page. It's free for everyone who can open the model.

## Where to go next

- For failure modes as well as covariates, see
  [competing risks](/guides/competing-risks): Cause-specific Cox and Fine-Gray
  give the effects mode by mode.
- To predict life at a use stress from a high-stress test, see
  [accelerated life testing](/guides/accelerated-life-testing).
- For a condition reading that drifts with age (vibration, wear, oil), see
  [rank running units by risk](/guides/condition-based-risk).

The regressions come from [SurPyval](https://github.com/derrynknife/SurPyval),
an open-source Python library.
