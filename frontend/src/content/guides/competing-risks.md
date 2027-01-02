---
title: "Analyse failures by failure mode (competing risks)"
task: "My units fail in several different ways. Which mode matters most, and when?"
category: "Life data modelling"
prerequisites: "Life data with a column naming each failure's mode (blank for a unit still running)."
related_href: "/models/m/sample-model-pump-modes"
related_label: "Open the sample by-mode model"
order: 7
---

Most equipment can fail in more than one way. A pump can wear out its bearings,
leak at the seal or break its impeller. Lumping every failure into one
distribution hides which mode drives the losses, and when. The modes also
*compete*: a pump that fails from a seal leak at 2,000 hours never gets the
chance to wear out its bearings at 4,000.

A competing-risks fit handles that properly. For each mode, it gives the
**cumulative incidence**: the share of units that fail *from that mode* by each
time, while the other modes are still acting. The modes add up to the chance of
failing from any cause.

## Your data

One row per unit: its time, and the mode it failed from. Leave the mode blank
for a unit that is still running.

```
pump,hours,failure_mode,site
P-01,4810,bearing wear,A
P-03,920,impeller damage,A
P-05,4720,,A
P-08,1960,seal leak,B
```

The sample *Pump failures by mode* has 72 pumps like this: 50 failed from three
modes and 22 still running.

Each unit needs one time. Failures known only to lie between two inspections
can't be split by mode yet: give each one a single time in the file (the middle
of the range is the usual choice), or fit every failure as one, which reads the
ranges as they are.

## Fit by failure mode

Go to **Modelling → Models → Non-repairable**, start a new model and choose **Fit to data**.
Pick your file or dataset. Reliafy reads the dataset's columns and shows how in
one line on the **Model** step; a blank mode is a unit still running. If the
mode column isn't shown as **Failure mode**, press **Change** and choose it
under **More columns**.

When the file has no status column and some rows have no mode, the reading says
so: *Failed or still running (c) = none: a blank failure mode is still running*. To treat every row as a
failure instead, press **Change**, set the failure mode to none and use it for
this fit only.

You can still choose a column for **Failed or still running (c)** under **Change** if your file has a status column
as well. Otherwise the blank modes say which units are running.

The **Model** step reads *Failure modes from "failure_mode"
— they are fitted as competing risks*, and offers **Competing risks (by failure
mode)**. No distribution is assumed: the curves come straight from the data.

![The Model step with a failure-mode column mapped: competing risks, and an optional column to compare groups](/guides/img/crisk-01-model-step.png)

**Compare groups** (optional) takes a column such as site or supplier. Leave it
blank for now. Press **Fit by failure mode**, then **Save this model**.

## Read the result

The model page has tabs: **Failure modes**, **Life by mode**, **Calculator**,
**Diagnostics** and **Data** (and **Effects** when the fit has covariates). The line under the
model's name gives the answer: the number of modes, the leading mode's chance
by a round time near the last failure, the chance of failing from any mode, and
the data.

The **Failure modes** chart stacks the modes. Each band is one mode's share; the
top edge is the chance of failing from any mode, with its 90% band in grey.
Switch **Show** to **Each mode** to see each mode on its own, with its own band.

![Each mode's cumulative incidence, stacked, with the share of units failing from each by 5,000 hours](/guides/img/crisk-02-incidence.png)

The **Failure modes** panel beside it reads the curves at that round time: each
mode's share of the failures by then (its chance over the chance from any
mode, the same share on every tab), the share of units that failed from it
(with its 90% interval) and how many failed from it by then. For the sample at
5,000 hours:

| Mode | Units failed from it by 5,000 hours | 90% interval |
|---|---|---|
| Bearing wear | 40% | 30%–51% |
| Seal leak | 21% | 13%–29% |
| Impeller damage | 8.7% | 4.1%–15% |

When the mode with the highest chance changes over time, **Highest chance by
mode** under it says where: *Seal leak to 2,810 hours, then bearing wear*. In
this sample, early in life seal leaks are the larger share; later, bearing wear
takes over, which is the mode a replacement interval would target.

### Ask the model a question

The **Calculator** tab reads the same curves at any time you choose. **Chance
by a time** gives each mode's chance of failing by then, with its 90% band, and
the chance from any mode. **Time to a chance** turns it round: pick a mode (or
**Any mode**) and a share of units, and it gives the time by which that share
has failed, with its 90% one-sided lower bound (a life, so the bound is
one-sided, as for a B-life). If the curve never gets that high within the
data, it says how far it gets by the last time in the data instead.

### Life if a mode were eliminated

The **Life by mode** tab charts the B10 now and with each mode gone, the longest
first, with a dotted line at the life now. It answers "what does fixing one
mode buy?". **If a mode were eliminated** lists the figures: for each mode it fits a Weibull to the other modes' failures, with
the eliminated mode's failures counted as still running when they failed, and
gives that life's B10 with its 90% one-sided lower bound. **As now** is a
Weibull fitted to every mode's failures, the same method, so each "+N on now"
compares like with like (the curves' own B10 is shown beside it). It assumes the
modes act independently: fixing one doesn't change how the others wear.

**Each mode on its own** gives each mode's own Weibull: its scale, its shape
and its B10, fitted to that mode's failures with the others counted as still
running. A shape above 1 means the mode comes with age, below 1 that it comes
early. It's the life if that were the only mode. The **Data** tab lists the same scales and shapes with their
90% two-sided intervals, and **⋯ › Download as Python** writes a script that
fits them all again from your data.

### Can you trust it?

The **Diagnostics** tab asks whether there's enough data behind each mode (a
mode with fewer than five failures is flagged: read its curve as rough) and how
sure each mode's chance is (each mode's 90% band side by side). No
distribution is assumed, so there is no fit to test: the curves are the data's
own. The **Data** tab has the counts, the chance of failing from each mode at
every failure time, and how the model was fitted.

### Why not fit each mode separately?

A common shortcut fits a distribution to one mode and treats every other
failure as "still running". That answers a different question: how long a unit
would last if no other mode existed (the one **Each mode on its own** answers). Add those up and you over-count, because a
unit can only fail once. Cumulative incidence counts each unit once, by the
mode that actually ended its life.

## Do the modes differ between groups?

Fit again with a column in **Compare groups** (optional), such as `site`. The
panel gains a **By site** row; click it to open **Diagnostics**, where **Do the
modes differ by site?** has **Gray's test** on each mode. The sample model
already has this. A table gives the share of each site's units that failed from
each mode by 5,000 hours, and the test's p-value, with any mode below 0.05
picked out. Seal leaks do differ by site (p < 0.001): 35% of site B's units
failed from one, against 6.2% of site A's.

![Gray's test by site: seal leaks differ, bearing wear and impeller damage don't clearly](/guides/img/crisk-03-by-site.png)

Bearing wear (p = 0.53) and impeller damage (p = 0.092) don't clearly differ.
So the extra failures at site B are seal leaks: look at what is different about
how site B installs or runs its seals.

## What drives each mode

To measure how a factor changes each mode, choose **Regression on Z** on the
**Model** step, and tick the covariates to use. If your factor isn't there,
press **Change** and add it to the dataset's **Covariates (Z)**. **Model** then
offers two regressions by mode:

- **Cause-specific Cox**: how each covariate changes the failure rate from each
  mode, among units still running. Use it to understand *why* a mode happens.
- **Fine-Gray**: how each covariate changes the chance of failing from each mode
  with the other modes acting. Use it to predict *how many* units a mode will
  take.

The result gains an **Effects** tab: each mode's ratio on a chart with its 90%
interval, and each effect listed with its interval and p-value. The **Data** tab lists every coefficient with
its p-value. With `duty_pct` as the only covariate, the sample's cause-specific Cox fit gives,
per +1 of duty:

| Failure mode | Hazard ratio | 90% interval | p-value |
|---|---|---|---|
| Bearing wear | 1.14 | 1.09–1.20 | < 0.001 |
| Impeller damage | 1 | 0.949–1.06 | 0.9 |
| Seal leak | 0.973 | 0.939–1.01 | 0.22 |

A ratio above 1 makes the mode come sooner; below 1, later. Here duty drives
bearing wear only: each extra 10% of duty multiplies the bearing wear rate by
about 1.14¹⁰ ≈ 3.7, while seals and impellers don't care.

## Where to go next

- To compare groups without splitting by mode, or to plan a trial of a fix, see
  [find out whether a change made a difference](/guides/compare-groups).
- To fit a single distribution to all failures together, see
  [fit your first non-repairable model](/guides/fit-your-first-model).
- For covariates without failure modes, see
  [fit a model with covariates](/guides/covariates-and-regression).

The cumulative incidence (Aalen–Johansen, with Aalen's 90% bounds) and Gray's
test come from [SurPyval](https://github.com/derrynknife/SurPyval), an
open-source Python library.
