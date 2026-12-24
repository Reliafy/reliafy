---
title: "Fit an accelerated life model and extrapolate to use conditions"
task: "How do I use high-stress test data to predict life at normal operating conditions?"
category: "Life data modelling"
prerequisites: "Failure times gathered at two or more stress levels (three is better), with the stress recorded per unit."
related_href: "/models/alt/new"
related_label: "Open accelerated life"
order: 15
---

You can't wait ten years to find out whether something lasts ten years. So you
run it hot, or at elevated voltage, or under heavier load, until it fails on a
timescale you can actually observe — and then work backwards to what it would
have done at normal conditions.

That's accelerated life testing, and it lives in its own section of Reliafy
because the workflow genuinely differs from an ordinary life fit. A normal fit
describes failures at *one* condition. ALT fits failures across *several* stress
levels plus a relationship tying life to stress, which is what lets it
extrapolate to a condition you never tested.

## What your data needs

One row per unit, with the failure time and the stress that unit was running at:

```
hours,temp_K,censored
1350,333,0
950,353,0
620,373,0
```

Two stress levels is the bare minimum; **three or more is much better**, because
with only two you're fitting a line through two points and have no way of
noticing it's the wrong line. Censored units are fine and common — tests get
stopped before everything fails.

**Only one temperature tested?** Then the data can't say how life changes with
temperature, and you assume it instead: fit the lives as an ordinary life model and
adjust it, as in [Shelf life from an accelerated ageing
test](/guides/shelf-life-from-accelerated-ageing).

You can also model **two stresses at once** (temperature and voltage, temperature
and humidity), which needs a crossed design so the two aren't confounded.

The assumption underneath all of this: raising the stress must **accelerate the
same failure mechanism**, not introduce a new one. Bake a component past the
point where a different mode kicks in and you're no longer learning anything
about field failures. Keep the stresses within the range where the physics is
the same.

## Choosing the model

Go to **Modelling → Models → Accelerated life → New model** and pick your data: a saved
dataset under **Saved data** (those with times to failure and a stress column come first), or a
file under **Upload a file** (saved as a dataset first, where you say how its columns are read).

The fit reads the life columns from the dataset's reading, shown in one line at
the top of the **Model** step with **Change**: **Time to failure (x)** with its unit or, for
failures found at an inspection, a range (**Last seen working** to **Found failed**);
**Failed or still running (c)**; and, if your data has them, **How many units (n)**,
**Observed from (tl)** and **Observed up to (tr)**. This fit reads the status as codes (0 =
failed, 1 = still running): when the reading's status is words ("Failed",
"Suspended") and the dataset has a 0/1 column saying the same row for row, that
column is used and the line says so; otherwise change the reading.

On the **Model** step you pick:

- **A life distribution** — Weibull, lognormal, normal, exponential or gamma.
  This describes the scatter in failure times at any fixed stress.
- **A life-stress relationship** — how the characteristic life shifts as stress
  changes.

Match the relationship to the physics:

- **Arrhenius** for thermal ageing. The model needs **absolute temperature
  (kelvin)**, so the Model step asks which unit the temperature column is in:
  **°C**, **K** or **°F**. Reliafy converts °C and °F to kelvin before fitting,
  and you enter the use temperature in the same unit you chose.
- **Inverse power law** for voltage, load, or pressure.
- **Eyring** as a physically-derived thermal alternative to Arrhenius.
- **Linear** for a simple straight-line trend of life with stress.
- **Dual exponential (temp–humidity)**, **Temperature–nonthermal** or **Dual
  power** for two stresses together.

Then its fixed inputs: **Stress 1** (and **Stress 2** for a two-stress model),
each picked from the reading's **Covariates (Z)**, with its **unit** (°C, K, °F, V, kV,
MPa, or type your own) and, if you know it, the **use stress** in that unit:
the saved model opens at it. Reliafy picks the stress columns from their names
to start with. Then fit.

A temperature given in °C or °F is fitted in kelvin for **every** relationship
(an inverse power law on a temperature too), so a fit on its own and its row
in Best fit give the same answer. If a stress column's name reads like a
temperature (`oven_C`, `temp`) and its unit is blank, the fit asks for the unit
rather than guessing: 45 °C and 45 K give very different lives.

![Choosing a life distribution and a life-stress relationship](/guides/img/alt-01-new.png)

### Not sure which? Let Best fit choose

Pick **The best fit of these** as the distribution, the relationship
(**· 1 stress** or **· 2 stresses**), or both. Reliafy then fits every
candidate to the same data, ranks them by AIC and keeps the lowest, exactly as
Best fit does for non-repairable data. The result says **Chosen by Best fit**,
and its **Diagnostics** tab opens with the ranking: each candidate's number of
parameters, AIC, its difference from the best (ΔAIC) and what that difference
means. Under 2 apart, the data can't tell two models apart; above 10, the
worse one has essentially no support.

- **Give the temperature's unit** (°C, K or °F). The thermal relationships
  (Arrhenius, Eyring and the dual models' temperature) need it; a temperature
  in °C or °F is then fitted in kelvin for every candidate, so they all see
  the same stresses. A stress that isn't a temperature leaves the thermal
  relationships out, and the ranking lists them with the reason.
- **Type a use stress before fitting** to add a **B10 at use** column: the
  time by which 10% have failed at that stress for each candidate. Models
  the data can't separate often disagree a lot once extrapolated, and the
  result says by how much. When they do, choose on what you know about the
  failure mechanism, not on the score.
- Before saving, pick any row's name to fit that one instead. A saved model
  keeps the winner and its ranking, and **Download as Python** reproduces the
  ranking too.

## Reading the fit

A saved model opens on five tabs: **Life-stress**, **Probability plot**,
**Calculator**, **Diagnostics** and **Data**. The line under the model's name
gives the answer in short: the life-stress model, the shape with its interval,
how far the life moves across the tested levels and the failures it was fitted
to.

The **Life-stress** tab is the ALT signature: life against stress, with each
tested level marked and the fitted relationship drawn through them. Under the
chart, **Life shown** picks the life drawn: the **Median** (the default) or the
**B10**, each with its 90% one-sided lower bound shaded below the line, or the
**Characteristic** life with its 90% two-sided band. A temperature typed in °C
or °F reads in that unit on the axis. Enter your **use stress** beside the chart: the line runs on to it, a star
marks the life there, and the table gives the **acceleration factor** against
each tested level. The life updates as you type, and the use stress is kept with
the model, so it opens there next time. The **life at use stress** is shown with
its 90% two-sided range: the further your use stress is from the tested levels,
the wider it gets. Under it, the **mean life (MTTF)** at the use stress has its
90% two-sided range too. This is where you see whether the extrapolation is a short
reach or a heroic one: a use stress outside the tested stresses gets a warning
that the life there rests on the life-stress relationship alone. For an
Arrhenius or Eyring fit, the **activation energy** (Ea, in eV, with its 90%
two-sided range) is shown under the shape. A
model with two stresses shows two charts side by side, one along each stress,
with a line for each tested level of the other (on a phone, a switch picks one).

![The Life-stress tab with each tested level and the fitted relationship](/guides/img/alt-02-lifestress.png)

The **Probability plot** is the honesty check. Each stress level's failures are
drawn on the distribution's probability paper. A trustworthy fit shows the levels
as **parallel straight lines** — parallel because the shape parameter is shared
across stresses, straight because the distribution is right. If they fan out or
curve, the shape isn't really constant across stress, and the extrapolation is
resting on an assumption your data doesn't support. Better to find that out here
than in the field.

![The probability plot: parallel straight lines mean a trustworthy fit](/guides/img/alt-03-probplot.png)

**Diagnostics** puts the same questions as tests, each with its result (the test's p-value, or the figures):
is the failure mechanism the same at every stress, do the levels follow the life
model, would another life model fit better, and how far is your use stress from
the stresses you tested.

The first is what extrapolating rests on. An accelerated life model assumes one
shape at every stress, so that stress moves only the life. The **common-shape
test** fits each level on its own and compares that with one shape for all (a
likelihood-ratio test, chi-squared on one degree of freedom fewer than the
levels tested), shown as "Common-shape test (one β at every tested stress):
p = 0.43". A p-value above 0.05 shows no sign of a different mechanism, and
extrapolating to the use stress rests on that. Below 0.05 (the card is marked to
check) the shapes differ, which can mean a different failure mode at some
stresses, so extrapolation is unreliable: look at the failures at the levels
whose shape stands apart. The statistic, the degrees of freedom and each level's own shape
are given under it. A level with fewer than two failures has no shape of its own,
so it is left out of the test and named with its count. **Data** lists each tested level (its units, failures and
fitted life), how the model was fitted and every parameter with its interval.

## Extrapolating to use level

Save the model and open the **Calculator** tab. Enter the stress your
equipment actually runs at — below your tested range, which is the whole point —
and press **Calculate at use level**: you get the extrapolated reliability curve,
the characteristic life, mean life (MTTF, with its 90% two-sided range), and
B-lives at that condition, with their bounds (Wald, likelihood ratio or, on Pro, bootstrap): the life's range is 90%
two-sided, and the B-life and mission bounds are 90% one-sided lower bounds. The use stress is one for
the whole page: the Life-stress tab and Diagnostics use the one you enter here.

Give it a reference stress as well and you get the **acceleration factor**: the
ratio of use life to test life. That's the number that makes test planning
concrete. At AF = 100, one hour on the bench stands for a hundred hours in
service, so demonstrating a 10,000-hour field life means surviving about 100
hours on test.

![The Calculator: extrapolated life and the acceleration factor](/guides/img/alt-04-uselevel.png)

Treat the acceleration factor as a sanity check too. If it comes out
implausibly large, you're either extrapolating much further than the data
supports or you've fitted the wrong relationship. Diagnostics' last check says
how far beyond the tested range your use stress lies.

## Plan the next accelerated test

A fit also tells you how to run the next test better. On a saved one-stress
model, **Plan the next test** (in the **⋯** menu, and under Diagnostics' last
check) opens
**Decisions → Strategy → Test planning** on the
[Accelerated test](/strategy/test-planning/accelerated) tab, with the fit's
life-stress model, its coefficients, its shape and units already filled in, and
the highest stress you tested as the **Highest test stress**.

The trade-off it settles is simple. A higher stress gives failures quickly, but
the further the test stress is from normal use, the further the answer is
extrapolated, and the less precise it is. The plan picks the lowest test stress
and splits the units between the stresses so the life at use comes out as
precisely as the test allows.

Give the **Use stress** and press **Calculate**. For the sample insulating-fluid
model (failures against voltage, in minutes), a use stress of **20 kV**, 40
units and a 1,000-minute test give:

> **Lowest stress:** 23.63 kV · **Units:** 40 · **Expected failures:** 16.9 ·
> **Within a factor of (90% two-sided):** 2.79

The table splits the units: **34 at 23.63 kV** and **6 at 36 kV**, each tested for
1,000 minutes. The factor is how closely the test pins down B10 at the use stress:
within 2.79 times either way, at 90% confidence.

![The accelerated test plan, started from a fitted model](/guides/img/alt-05-plan.png)

Most units go to the lower stress: it is closer to use, but fewer of its units
fail, so it needs more of them. The highest stress needs only a few, because
they fail quickly. **Stress levels** offers 3 or 4
levels instead of 2: a little less precise, but the middle level shows whether
the life-stress model really holds. **Check a test of my own** works out what a
test you have already designed would give. When the factor is past 10, a
warning says the range is too wide to quote and what would narrow it.

For an Arrhenius or Eyring plan, choose **Temperature in** K or °C: temperatures
typed in °C are worked in kelvin (the note under the model says so, "40 °C is
313.15 K") and the answer reads back in °C. An Arrhenius plan takes the
**Activation energy Ea (eV)** in place of a: a = Ea / k, with Boltzmann's
constant k = 8.617×10⁻⁵ eV/K. The table's **Acceleration factor (vs use)** is
the life at the use stress over the life at each test stress, on the planning
values: for Ea 0.7 eV, 40 °C use and an 85 °C test it is 26.0, so 87,600 hours
at use is about 3,364 hours in the oven. A **Check a test of my own** test needs
at least as many different stresses as the model has parameters (two).

Plans take one stress, a Weibull or lognormal distribution, and the Arrhenius,
Eyring or inverse power law model. Without a fit, open the tab directly and type
planning values from a similar part.

## Run it yourself in Python

**Download as Python**, first in the model page's **⋯** menu, gives a script that refits an accelerated-life model with
SurPyval from its data and prints the numbers on the page. It's free for everyone who can open the model.

## Where to go next

The relationships, the activation-energy interpretation, and a worked
temperature example are in the Learn article on
[accelerated life testing](/learn/accelerated-life-testing).

The models come from [SurPyval](https://github.com/derrynknife/SurPyval), an
open-source Python library; its
[accelerated life documentation](https://surpyval.readthedocs.io/en/latest/Regression%20Modelling%20with%20SurPyval.html#accelerated-life-al)
fits them in code.

If your interest is the opposite direction — what happens as surviving units get
*more* stressed — see [load-sharing](/guides/load-sharing), which uses the same
kind of stress-life model in reverse.
