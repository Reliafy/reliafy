---
title: "Rank running units by risk from their condition readings"
task: "Which of my running units is most likely to fail next, given its vibration (or wear, or oil) readings?"
category: "Life data modelling"
prerequisites: "A Pro plan to fit a model. One dataset holding failure and running ages for a set of units, with the condition readings taken on them over time as its measurements."
related_href: "/models/joint/new"
related_label: "Open condition and life"
order: 18
---

A non-repairable model treats every unit of a type alike: two pumps of the same age carry
the same risk. But you know they don't. One pump's vibration has crept up for
months; the other's is as steady as the day it went in. **Condition
monitoring** in Reliafy uses those readings. It learns from your fleet how the reading drifts and
how much a higher reading raises the chance of failing, then gives every unit
still running its own risk, from its own readings.

It answers the questions a maintenance planner asks on Monday morning: *which
units are most likely to fail in the next month, and how long has each one got?*

It differs from [degradation modelling](/guides/degradation-modelling), which
needs a threshold that counts as failure ("replace at 3 mm of pad"). Here the
failures are real failures, and the model works out how the reading relates to
them. No threshold is needed.

## Your dataset: life data and measurements

A model is fitted to **one dataset** that holds both parts.

**Life data: one row per unit.** Its id, its age when it failed (or its age now,
if it is still running), whether it failed, and any facts about it that might
matter, as numbers:

```
pump,age,running,load
P0,69.5,0,0
P1,63.3,0,1
P6,120,1,0
```

**Measurements: one row per reading.** The unit's id, its age when it was read,
and the value read:

```
pump,age,vibration
P0,0,1.96
P0,10,2.10
P0,20,2.36
```

Three rules keep the two parts in step:

- **Ages are since new**, in the same time unit in both parts. A reading at age
  20 and a failure at age 69.5 are on one clock.
- **The censoring flag is 0 = failed, 1 = still running.** If your sheet uses 1
  for failed, tick **My flag is 1 = failed, 0 = still running** rather than
  editing the data.
- **The ids match.** Every reading belongs to a unit in the life data.

To make the dataset, go to [Data](/data) → **New dataset**, give it the life
data, and open **Add measurements for these units** to give it the readings in
the same step (a file, or pasted). A dataset you already have takes readings
later: open it and choose **Add measurements** from its ⋯ menu. Its page then
shows the two parts as tabs, **Life data** and **Measurements**. If your
readings came first, the dataset's page offers **Add life data** instead.

If everything is in one long table — a reading per row, with each unit's flag
on its last row — upload it as it is: its page notices and offers to **split**
it into the two parts.

If failures were found at inspections, so you only know a unit failed between
two ages, leave **Time to failure (x)** empty and give the range under it instead: **Last seen
working (xl)** and **Found failed (xr)**. Units that
were already in service when your records began can take an **Observed from (tl)** (late entry).

## Fit the model

Go to **Modelling → Models →** [Condition and life](/models/joint) and press **New
model**. Under **1. Your dataset**, pick the dataset from the list (those holding life data
with its measurements come first; a dataset with life data alone says to add its measurements on
its page). Its two parts show beside the list. Or press **Upload or paste a new dataset…** to
add one with its measurements. Under **2. How the data is read**, each part's
reading shows in one line, with **Change** (the same selectors as the other
fits); a reading Reliafy guessed says *guessed —
check it*:

- **Life data**: **Item (i)**, **Time to failure (x)** (or the time so far, if it's still
  running) with its unit, or a range, **Failed or still running (c)**
  (0 = failed, 1 = still running; tick **my column uses 1 = failed** if yours is
  the other way round; a status in words, such as failed and running, is read
  the way the dataset's reading maps it) and **Observed from (tl)**.
- **Measurements**: **Item (i)**, **When it was read (x)**, in the same unit, and
  **Reading (m)**, the measured value, with its
  unit. These are readings, not covariates.

![A new condition and life model: the dataset's two parts and their columns, with load ticked as a covariate](/guides/img/cbr-01-new.png)

### Covariates: risk or reading?

Any other numeric columns in the life data appear under **Covariates**,
each with two boxes, because a fact about a unit can matter in two different
ways:

- **Changes the risk**: at the *same* reading, the unit fails sooner. A harsher
  site, say, where a vibration of 4 mm/s is more dangerous than it is
  elsewhere.
- **Changes the path**: the reading itself moves differently. A heavier load
  makes the vibration climb faster.

The boxes read *load changes the risk* and *load changes the path*. Tick either
or both. Leave a box empty when you have no reason to think the
column matters that way: every extra effect needs more data to pin down. Use
numbers only, 0 and 1 for yes and no.

### The reading's path

Under **3. Model**, the **Reading's path** describes how the reading drifts with
age on a typical unit. **Linear** (a steady rise) is the default and the right
start for most readings. **Exponential** suits a reading that grows by a fixed
proportion, **Power** one that grows as a power of age, **Logarithmic** one
that rises quickly then levels off, and **Quadratic** one whose rate of change
itself changes with age (slower to fit). Each unit
gets its own version of the path: its own starting level and its own rate.

### What the risk follows

Open **Advanced** under **3. Model** to choose **What the risk follows**:

- **Level** (the default): the risk follows where the reading is now. Two
  pumps both at 4 mm/s today are at the same risk today.
- **Rate of change**: the risk follows how fast the reading is moving, whatever
  its level. At the same 4 mm/s, a pump that climbed 2 mm/s over the last year
  is at higher risk than one that has sat at 4 all year. It suits bearings that
  settle at different levels because of how they were mounted, where only a
  climbing reading is a sign of trouble.
- **Level and rate of change**: both, each with its own effect.
- **Accumulated exposure**: the risk follows the reading's total so far, the
  area under its path since new. Every day at a high reading adds to it, and
  it stays when the reading falls. Of two pumps both at 4 mm/s today, the one
  that has sat at 4 all year has had more exposure than one that climbed from
  2, so it is at higher risk. It suits wear that builds with the dose: hours
  hot for insulation, particle counts for a hydraulic pump.

Rate of change needs a **Linear**, **Exponential** or **Quadratic** path, and
units whose rates differ: its effect is learnt from how lives differ between
units that rise at different rates. The **Effects** tab then says, for example,
*each 1 mm/s per day faster rise in vibration multiplies the failure rate by …*,
in the model's time unit; for days, weeks or months it adds the same per year.

With **Accumulated exposure**, the effect is per 1 reading unit × time unit:
*each extra 1 mm/s·day of accumulated vibration (one day at 1 mm/s higher)
multiplies the failure rate by …*. To count only the reading above a limit
(hours above a rated temperature, say), fill in **Count exposure above**: that
level is taken off every reading, at the fit and in every prediction, and the
result says so. The charts still show the readings as entered.

To see which choice suits your data, fit it each way and compare their AIC on
the **Diagnostics** tab: lower is better.

Name what is read (vibration, say), and press
**Check data**. It counts the units, failures, running units and readings, and
says if anything doesn't line up. A reading taken after its unit's own age stops
the fit, as one of the two is wrong: put it right in the dataset, or press
**Leave those readings out** to fit without them (the dataset keeps them). Several
readings of a unit at one age are averaged, and the check names the unit; where all
its ages are rounder than the other units' (all in whole hundreds, say), it says
that too. Then press **Fit model**. A small fleet takes
a few seconds and one with 500 readings can take minutes: the page says how long
one of your size usually takes, and how long this one has been going.

## Read the risk table

The model opens on its answer, in the line under its name: how many units it
learnt from, and the running unit at the highest risk now. Its tabs are **Risk
now**, **Calculator**, **Effects**, **Diagnostics** and **Data**. **Risk now**
is always there: it scores the running units in the data the model was fitted
to.

On **Risk now**, **Running units' risk** lists every unit still in service, highest risk first,
with its chance of failing in the next **30, 90 and 365 days** (for a model in
hours, days, weeks, months or years; a model in hours says them in hours first,
such as *720 hours (30 days)*; other units get horizons in their own terms) and its **Median life left**: the time by which it has an even chance of
having failed. The table ranks by the horizon that tells the units apart best
(the line above it names it). Pick another above the table, or type your own
under **or in the next**: *1,000 hours* until the next service, say. The
**Calculator** takes your own too, as **Look ahead**. **CSV**, beside the table's
heading, downloads it with every bound.

![The risk table: each running unit's chance of failing, from its own readings](/guides/img/cbr-02-risk.png)

The colours are a quick read: red at 50% or more, amber from 10%. The demo
fleet of 40 pumps in this guide has four still running, and pump P6, whose
vibration has climbed fastest, has a 92% chance of failing in the next 30 days.
That's the one to look at first.

The **Effects** tab charts each hazard ratio with its interval and puts the
fitted effects as labelled figures: *vibration, per +1 mm/s: hazard ratio
2.79*, with its interval. A hazard ratio of 2 doubles the failure rate at any
moment; 0.5 halves it. When the interval includes 1, the data can't rule out no
effect. The **Data** tab has every fitted value with its 90% interval, in
four groups:

- **Path**: the reading's starting level (at age 0, for a linear path), its
  rate (how fast the reading changes with age), its curvature, and how each
  covariate shifts them.
- **Spread**: how much each path parameter differs from unit to unit (a
  standard deviation), and how they move together (a correlation, −1 to 1).
- **Reading scatter**: how far single readings fall from a unit's own path.
- **Life**: the Weibull scale (the characteristic life with the reading held
  steady and covariates at 0) and shape, and each effect as the change in the
  log failure rate per unit of the reading or covariate; exp of it is the
  hazard ratio.

**Diagnostics** draws the units' readings against the
fitted path, says whether the fit settled, and gives its fit statistics.

## One unit's view

Beside the table is the chosen unit's updating prediction (the riskiest unit
first): press **View** on a row, or the row itself, for another. There are two
charts, and a switch between them where only one fits:

- **Survival from now**: the chance it is still running at each age ahead. It
  starts at 1 at its age now, because it has survived that far.
- **Its vibration**: its readings, its own path through them, and where that
  path is heading, with a 90% band.

![One unit's view: its readings, its own path through them and where it is heading](/guides/img/cbr-03-unit.png)

Each new reading moves the answer. To try one before it is in your data, use
**copy its readings**: the **Calculator** tab opens with them under **Enter a
unit**; add the new reading and press **Predict**. **Enter a unit** also works
for a unit that wasn't in the fit at all: give its age now, its covariates and
its readings so far. Until you predict, the Calculator shows a new unit's
survival with typical covariates.

A unit entered at an age before the last one in the data says **Fitted to data
up to** that last age. For a younger unit that is what you want: the model has
seen where such units go. Looking back, to check what you would have said at
the time, it isn't: the model already knows what happened next. Make a copy
of the data that stops at that age (units that ran past it are still running
at it, and later readings go), and fit that.

## Use a unit in an RBD

A unit's risk can drive a block in a reliability block diagram, so the system's
reliability reflects the condition of the actual units in it. In a
non-repairable diagram, open a block, choose **Condition and life** as its life
model, pick the model, and then **A running unit** (or **Enter a unit**). It
works in a phased mission on the diagram too.

In a repairable diagram the block keeps an ordinary life model, because a
replacement unit has none of the old unit's readings. Judge the unit in service
now by its condition instead: in the Calculator tick **As of now**, set the
block's **State now** to **By condition**, then pick the model and the unit
below it. The unit in service now then runs on from its readings, and each unit
that replaces it follows the block's own life model. For example, a fan
replaced at once on failure: today's unit judged on its bearing temperatures, the next
ones by the fans' age alone. The result lists the readings it was judged on.

![A block that is one unit of a condition and life model](/guides/img/cbr-04-rbd.png)

The block's reliability runs from the unit's age now, given its readings, and
the results say so: *Pump P8 (runs from age 120 days)*. They also say what it
was judged on: its readings up to its age now, or, when the latest reading is
older than the unit (readings stopped at 9 months on a fan now 14 months
old), how old that reading is. Its condition since then is projected from the
readings' trend by the model, not measured, so take a new reading to judge it
on today's condition. Two worn pumps in
parallel are a weaker pair than two new ones, and the diagram now shows it. The
Calculator's **Age now** (the whole system's age) doesn't age this block again:
it is already as of now, so it is taken as working now and runs on from its
readings, while the other blocks are aged, and the result says so. See
[build an RBD](/guides/build-an-rbd) for the rest of the diagram.

## Limits

- **Fitting a model is part of Pro.** Opening a saved one, reading its risk
  table and the unit view are free.
- **In a repairable diagram, only the unit in service now** is judged by its
  condition (As of now › By condition): the units that replace it have none of its
  readings, so they follow the block's own life model. A block that runs part of
  the time, or follows a load schedule, can't take it yet.
- **One reading per model.** Vibration or oil debris, not both at once.
- A fit takes up to 2,000 units and 20,000 readings (600 units for the
  quadratic path).
- **Download as Python**, in the page's **⋯** menu, gives a script that refits the model with
  [SurPyval](https://github.com/derrynknife/SurPyval) from the same data.
- **Over the API**, `change dataset_add_measurements` puts the readings on a dataset
  and `change model_fit_joint` takes its `dataset_id`; see [the API](/api-docs).
