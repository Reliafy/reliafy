---
title: "Find out whether a change made a difference"
task: "Is the new supplier, design or site really better, or is the difference just luck?"
category: "Life data modelling"
prerequisites: "A dataset with a time column and a column that says which group each unit is in (supplier, site, design revision). A status column if some units are still running."
related_href: "/data"
related_label: "Open your datasets"
order: 8
---

You changed something: a new seal supplier, a redesigned impeller, a different
maintenance procedure at one site. Now you want to know whether it worked. Two
groups of failure times almost never look identical, so the real question is
whether the gap is bigger than chance would give you.

Reliafy answers that three ways:

- **Compare groups** splits one dataset by a column and compares the groups
  directly, without fitting a distribution.
- [Compare two models](/strategy/compare) puts two items head to head, each as
  a saved model or as raw data.
- [Test planning → Comparison](/strategy/test-planning/comparison) tells you, before you start, how much running
  time or how many units it takes to see a change of a given size.

## Compare the groups in a dataset

Open the dataset under [Data](/data) and press **Compare groups** at the
top of the page. When you fit a model to data with a column such as *supplier*,
the fit page has a link to the comparison too. The panel on the right (above the
answer on a phone) asks for the columns below; the optional ones are under
**More columns**, open when your data has one:

- **Time column**: the time to failure or removal. It starts at the dataset's own x (the column its reading uses for time), else a column named like a time (hours, cycles); check it before you compare.
- **Found failed by (optional)**: for failures found at inspections, the age each
  unit was found failed. The time column is then the age it was *last seen
  working*. A dataset read with those two columns has both picked for you (see
  [Failures found at inspections](#failures-found-at-inspections)).
- **Group by**: the column that names each unit's group.
- **Failed or still running?**: the column that says which units failed and
  which are still running. A status column the data has (say *Status*, with
  *Failed* and *Removed, OK*) is picked for you, and each of its values gets
  **Failed** or **Still running**, as when you fit a model; the line under it
  says how the rows were read (*35 failed, 25 still running*). Choose
  **none: every row failed** only when every unit really failed.
- **Failure mode (optional)**: to test each mode separately as well (see
  below). With no censor column, a row with a blank mode is a unit still
  running, just as when you fit a competing-risks model.
- **Observed from (optional)**: the age each unit was first watched at, for units
  already in service when your records began. The dataset's own column for it is
  picked for you. Each unit then counts from that age on, in the curves, the tests
  and the Weibulls: read as new, 900 days nobody saw would count as 900 days
  survived.
- **Units per row (optional)**: how many units a row stands for, when identical
  rows have been added up.
- **Unit**, and an optional **Compare up to**, an age (more on that shortly).

Press **Compare**. Your settings are kept while the browser tab is open, so the
comparison is there again when you come back to it. The sample *Valve seal life vs. temperature & load* grouped by
`load` gives:

> **Failed by 1,560 hours, 0.5:** 68.8% · **Failed by 1,560 hours, 0.9:** 100% ·
> **Difference:** +31.3 points (4.96 to 50.3, 90% two-sided) · **Log-rank p-value:** 0.016

![Compare groups: the tiles, each group's reliability curve and the start of the table of groups](/guides/img/cmp-01-groups.png)

No model is fitted to compare them. Each group gets its own **Kaplan–Meier curve**, the
step curve of the fraction still running at each time, worked out straight from
the data, with its 90% two-sided band when there are two or three groups. Units
still running count up to the time they were last seen. That
makes the comparison safe even when no distribution fits the data well. With up to
four groups, a Weibull fitted to each group alone is drawn over its steps as
dashes, so you can see how well that shape follows the data.

### Read the answer

With two groups, the tiles at the top give the share of each that had failed by
the age they're compared up to, the difference between them, for by how much, and the
log-rank p-value, for whether the groups really differ. The table under the
chart adds the median and the average life. Two or three groups stand side by
side in it, a figure on each row; more take a row each.

**Is the difference real?** That's the **log-rank test**. It asks: if both
groups had the same life, how often would chance alone give a gap this big?
That chance is the p-value. Below 0.05, the difference is unlikely to be
luck. Here p = 0.016, so the seals at the lower load really do last longer.

**By how much, in life?** That's the **average life within 1,560 hours**, also called the
restricted mean survival time (RMST). It is the area under each group's curve
up to that age, the dotted line on the chart. In plain words: over the first
1,560 hours, a seal at load 0.5 runs 1,171 hours on average and one at load 0.9
runs 865 hours. The difference is 306 hours, with a 90% interval of 94 to 517
hours. An interval that doesn't cross zero agrees with the test.

An age to stop at is needed because a curve that never reaches zero has no finite
area. By default it is the latest time every group was still being watched:
the last time seen in the group whose data ends first. The line above the
table says which group set it, because the other groups' longer lives past it
don't count towards their averages. Type an age in **Compare up to** to ask about a
period that matters to you, such as a warranty or an overhaul interval.

When the groups were watched until nearly all had failed, nearly all have failed
by the last age too, and the shares there say little. The button above the chart,
**Compare at 950 hours, where half had failed**, compares at that age instead (the
age is worked out from all the groups together). **As far as every group has data**
goes back.

**What fraction failed by then?** The tiles **Failed by 1,560 hours** give each
group's fraction failed by then (Kaplan–Meier, 1 − R at that
age) with its 90% one-sided upper bound, and **Difference, 0.9 − 0.5** the
gap in percentage points, with its 90% two-sided interval. The table has the same
for three or more groups, each against the reference. For a warranty
question, set **Compare up to** to the warranty term: the fraction failed by 24
months is the share of units returned inside a 24-month warranty.

The table lists each group's units, failures, median life, average life with
its interval and the fraction failed by the same age. With three or more groups,
the **Average life vs** chooser picks the group every other group is measured
against. Each of those intervals is that pair on its own, not adjusted for
multiple comparisons, and the table says so. Groups that are all numbers (30,
32, 34 kV) are listed in numeric order; otherwise in the order they first
appear in your data, so put the rows in the order you want them shown.

### Failures found at inspections

A smoke alarm that passed its test at 24 months and failed it at 36 months failed somewhere
between the two. Set **Time column** to the age each unit was last seen working and
**Found failed by** to the age it was found failed, blank for a unit still running.
A dataset read with those two columns has them picked already.

The comparison then uses each unit's whole window:

- The curve is Turnbull's, the Kaplan–Meier for windows. It drops at the
  inspection a failure was found at, so a figure at 36 months is the share *found*
  failed by then.
- The log-rank test is the one made for windows (Sun's scores), and each Weibull is
  fitted to the windows.
- The median is the pair of inspections it lies between. There is no average
  life up to an age and no failure rate: both need exact ages.

Don't use the found-failed age alone as the time. Units still running have none, so
they would drop out and the better group would look worse than it is. When rows are
left out of a comparison, the count is shown above the chart.

### Fit each group on its own

Under the table, **Failure rate and Weibull for each group** starts with the failures
over the time the group's units were watched, with its exact 90% interval: **failures a
year** as a share of the units when the times are calendar time (the annualised failure
rate a fleet is tracked by), or per million hours for running hours. It's an average
over the ages seen, so it moves as a fleet gets older unless the shape is near 1.

With it are each group's own shape, scale and B10 life with their bounds, fitted to
that group's rows alone, and the fraction failed by the age compared up to that the
Weibull gives. It won't match the Kaplan–Meier figure exactly: one is read off a smooth
curve, the other off the steps of the data. The rest are the figures you would get by splitting the file and fitting
each part. Read the shapes side by
side. If they differ, the groups don't just last a different time, they fail in a
different way, and a [regression](/guides/covariates-and-regression) with one
shape for every unit would hide it.

To save one as a model, or to try another distribution, press **make a dataset for
each group**. Each group becomes a dataset of its own, named after yours
(*Controllers – A*, *Controllers – B*) and read the same way, and the links go
straight to its fit.

**Download CSV** saves the whole comparison: a row for each group with everything
above, in the units on the page, then the tests, each pair's own, and where a
pair's rates swap.

### When the curves cross

Two groups can have the same number of failures and very different lives: one
fails early, the other wears out. The log-rank test adds the two halves up and
gives a large p-value. When that happens, a line under the chart says so and at
what age: *Failure rates swap with age … Halo vs Lumen: Halo fails faster up to
334 days, Lumen after.* The age is where the running count of failures, less those
the log-rank test expected, turns back, and it's given only when each side of it
is beyond chance by itself. If you keep the units longer than that age, the one
that fails faster after it is the one to look at.

Open **Tests of the difference** for the full set of tests:

- **Log-rank** ★ weights every failure equally. It's the standard test.
- **Gehan–Wilcoxon** weights early failures more.
- **Tarone–Ware** sits in between.
- **Log-rank for trend** (when every group is a number, such as a voltage or a
  duty level coded 1, 2, 3): one test, on 1 degree of freedom, of a trend
  across the groups in the order of their values, with the values as scores.

With three or more groups, **Each pair (log-rank)** lists every pair's own
log-rank test, with its p-value and the p-value adjusted by Holm's method for
the number of pairs. Read the adjusted one when you look at several pairs at
once. **Rates swap** gives the age for a pair whose failure rates change places.

If the tests disagree, look at the chart. Curves that cross mean one group is
better early and the other later: a new design that cures infant mortality but
wears out sooner, for example. Trust the plot, the swap's age and the average-life
difference over the p-value then.

### By failure mode

Choose a **Failure mode** column and the details add **Gray's test** for each
mode: does the groups' chance of failing *from that mode* differ, with the other
modes still acting? A new supplier might cure seal leaks without touching
bearing wear, and the all-cause test can hide that. The
[competing risks](/guides/competing-risks) guide covers failure modes in full.

A blank mode means the unit is still running, so it counts as censored in the
curves and tests too, as it does in a competing-risks fit. With a censor column
as well, a unit marked still running has no mode, whatever the column says,
and a failure with no mode is an error to fix in the data.

### Make it a fair comparison

The test assumes the groups are alike apart from the split. If the new supplier's
parts all went to the hottest site, the comparison measures the site as much as
the supplier. When something else differs between the groups, fit a model with
both as covariates instead: see
[fit a model with covariates](/guides/covariates-and-regression).

Each row must be one unit. A dataset with several rows per unit (a repair
history, or repeated measurements) isn't offered for comparison, because it
would count one unit many times. Fit a
[repairable model](/guides/recurrent-events) to a repair history instead.

## Compare two items

**Decisions → Strategy → Compare two models** puts **Item A** against **Item B**. Each side
is either a **Model** (a saved non-repairable model, or one you enter) or **Data
(non-parametric)**, a CSV of times with an optional censor column. Name each
side, set the **Unit**, and press **Calculate**.

The answer gives each item's median life and, when the curves cross, the time
they cross at; which item to prefer is your call. It shows both medians, both reliability curves, and under **Details** the B10 life, median and
MTTF of each. When both sides are data, the log-rank test says whether the
difference is significant. Press **Save** to keep the comparison under
**Strategy**.

Use it when the two groups live in different files, or when one side is a
vendor's published model and the other is your own field data.

## Plan a comparison before you start

The worst time to find out a trial was too small is at the end of it. **Strategy
→ Test planning → Comparison** works out how much evidence you need before
judging a change. Choose the kind of comparison:

**Before and after a change (one fleet).** The same fleet's failure rate before
the change against after it. Enter **Failures before the change**, **Operating
time before**, and the **Drop in failure rate to detect** (a percentage). Then choose what
to solve for:

- **Operating time needed**: how long to run after the change. With 60 failures
  in 45,000 hours before, seeing a 40% drop with 80% power at 90% confidence
  (the default) takes about **55,200 hours** of operation after it.
- **Smallest detectable change**: the smallest drop a given running time would
  reliably show.
- **Chance of detecting**: the power of a plan you already have.

Operating time is the fleet's total: ten units for 100 hours is 1,000 hours.

**Old and new side by side (two groups).** Old and new units running over the
same period, judged by the log-rank test. Enter the **Drop in failure rate to
detect** and the **Share of units failing during the study**, both as percentages. To see a
failure rate 40% lower with 80% power at 90% confidence, you need about **95
failures**: 95 new and 95 old units if half of them fail during the study.

When new units are cheaper to add, set **New units per old unit** (1, equal
groups, is the default): at 2 the study has two new units for each old one.
Unequal groups need more failures for the same power, but fewer old units. With
**Chance of detecting**, the units you give are then the **Old units**. Over the
API and the CLI it's `allocation_ratio` on `analyse plan_comparison`.

![Planning a side-by-side comparison: failures and units needed, and power against test size](/guides/img/cmp-02-plan.png)

### Look at the failures as they come in

With **Units needed** chosen, **Looks at the failures** sets the number of
analyses, including the final one: 1 (the default) is a single analysis at the
end, two looks part-way and the final one is 3. 2 to 10 make
it a group-sequential plan, which looks at equal shares of the failures and can
stop early. Each look is held to a stricter level than the whole test, so that
looking more often doesn't raise the chance of a false finding.

Choose the **Stopping boundary**:

- **O'Brien-Fleming type (strict early)**: early looks need a large difference
  to stop; the last look is close to a single analysis's level. The usual
  choice.
- **Pocock type (even)**: the same level at every look, so it stops early more
  easily but needs more failures at most.

With **Only looking for an improvement** ticked you can also tick **Also stop
early for futility**: the plan then stops when the change is clearly not
coming. The futility boundary is non-binding: carrying on past it keeps the
stated confidence.

The tiles give the **Most failures** (and the units for them), and the
**Expected failures when the test stops**, with the change and without it.
With a futility stop the test without the change often ends early, so that
figure can be the lower of the two. With the
same 40% drop, three looks and O'Brien-Fleming type boundaries, the plan needs
at most **97 failures** (95 for a single analysis), looking at 33, 65 and 97,
and about **81** on average if the change is real. The **Stopping boundaries**
table gives, for each look, the failures, the hazard ratio (3 decimals) and
z (the **Efficacy boundary** and **Futility boundary**, 2 decimals) it takes to
stop, the nominal p-value each look is held to (4 decimals), then the **Chance
of crossing the boundary** there with the change (a finding for it), the
**Chance of a false finding** there without the change, and the **Chance the
test ends here** with and without it. On a two-sided test the false-finding
column counts a false drop and a false rise, so down the looks it adds up to
the whole 5% at 95% confidence; with **Only looking for an improvement** ticked
it counts crossings towards the change only. At the last look the test ends
either way, so its "ends here" chance includes ending without a finding.

**Power** is the chance the test detects the change if it is real; 80% is the
usual choice. Tick **Only looking for an improvement** when a change for the
worse wouldn't alter what you do. A one-sided test needs a little less data.

The chart shows how the power (or the detectable change) grows with the size of
the test, so you can see what doubling the trial would buy.
**Details** lists what the plan takes for granted, such as a steady failure rate
before and after the change.

## Where to go next

- To model failure modes on their own, see
  [competing risks](/guides/competing-risks).
- To measure how much a factor such as load or temperature changes life, rather
  than just whether two groups differ, see
  [fit a model with covariates](/guides/covariates-and-regression).
- To show a requirement is met, rather than compare two designs, see
  [check a requirement and plan a test](/guides/check-a-requirement-and-plan-a-test).

The non-parametric estimators and tests come from
[SurPyval](https://github.com/derrynknife/SurPyval), an open-source Python
library.
