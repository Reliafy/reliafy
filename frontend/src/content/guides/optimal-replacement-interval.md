---
title: "Find the optimal replacement interval"
task: "How often should I replace this component to minimise cost?"
category: "Maintenance strategy"
prerequisites: "A fitted non-repairable model, and the cost of a planned replacement versus an unplanned failure."
related_href: "/strategy/replacement"
related_label: "Open optimal replacement"
order: 20
---

This is the calculation that turns a reliability model into a maintenance
decision, and it answers a question every maintenance planner has argued about:
*how often should we change this thing out?*

Replace too often and you're throwing away good life and paying for outages you
didn't need. Replace too rarely and you're paying for failures — which cost more,
because they happen at the worst possible moment and take other things with them.
Somewhere between those is a minimum, and if you know the life distribution and
the two costs, you can find it rather than argue about it.

## What you need

Go to **Decisions → Strategy → Optimal replacement**, or, on a saved model's page, press
**Use this model** and choose **Find the best replacement interval**. It opens on **Saved
model** with that model (or the one you used last) chosen and its time unit
filled in; pick another (a class's model fitted from maintenance records is
listed too, in days; so is a saved degradation model, used as its life to the
wear limit: the distribution of the units' crossing times), or choose **Type parameters** to type a distribution's
parameters together with the **Unit of the model's times** (days, hours, …).
That unit has no default: the answer is in it, so a model fitted in days must
say days. Then supply two numbers:

- **Planned replacement cost** — what it costs to change the component out on
  your terms, during a planned window.
- **Unplanned (failure) cost** — what it costs when it fails in service.

The absolute values matter less than the **ratio** between them. A 10:1 ratio
pushes toward frequent preventive replacement; a 1.5:1 ratio means failures
barely cost more than planned changes, so there's little to gain by pre-empting
them.

Be honest about the unplanned figure. It isn't just the part and the labour — it's
the lost production, the collateral damage, the callout at 3am, the expedited
freight, and the safety exposure. Most people undercount it dramatically, and
that single number moves the answer more than anything else on the page.

## The result, and when there isn't one

Reliafy computes the **long-run cost rate** across candidate intervals and finds
the minimum — the interval at which the cost per unit time is lowest — and
compares it against the cost of simply running the component to failure.

For the sample bearing model (Weibull, β = 2.5), a planned replacement at 1,000
and a failure at 8,000 give an **Optimal replacement age** of about **563 hours**
and a **Cost rate vs run to failure** of **−52%**: the long-run cost rate at that
age is 52% below the cost rate of running to failure. The chart shows the cost
rate at every replacement age, with the run-to-failure cost rate as a line.

![The answer for the bearing model: replace at about 563 hours, saving 52%](/guides/img/replacement-01-result.png)

## What your interval costs now

If you already change it on a schedule, type that interval under **Interval now**
(optional, in the model's unit). The result adds **Cost rate now vs the optimum**:
how far the long-run cost rate at your interval is above the lowest one, with the
rate itself under it. The curve marks it **Now**, beside the **Optimum**, so you
can see how flat the cost is between the two. **Details** gives both cost rates,
and the cost a year now (for a model in hours or cycles, when you give a **Use a
year, per unit**).

For example, a treadmill belt with a Weibull life of β = 2.4 and η = 950 hours, $160
for a planned change and $900 for a failure: the best age is about **440
hours**, at $0.64 an hour. Changed at 700 hours it costs $0.72 an hour, **13%**
more. Left to fail it costs $1.07 an hour.

**Optimise** on a task in the asset tree shows the same figure from the task's own
interval, read in the model's unit.

## What else sits with the answer

- **How sure the age is.** For a saved model fitted to data by maximum likelihood,
  the **Optimal replacement age** tile shows the best age's **90% two-sided
  interval**. It comes from the fit's parameter uncertainty: 200 sets of
  parameters drawn from the fit, the best age found for each, and the middle 90%
  of those ages kept. Where some sets have no age that beats running to failure,
  an end of the interval reads **run to failure**. **Details** says how it was
  worked out. A wide interval means the data only loosely pin the age down; a
  cost curve with a flat bottom means it matters little.
- **No interval?** A model typed in, or a fit with an offset, a limited failure
  population, zero inflation or a hazard ratio, has no interval. If its
  parameters carry bounds, **Details** shows the **Optimum with each parameter at
  its 90% bounds, one at a time**: a sensitivity check, not a confidence interval.
- **A friendlier unit.** When the model's unit is calendar time (hours to
  years), the best age and its interval also show in another
  unit ("580 hours, ≈ 3.45 weeks"). Pick it under **Also in**; the app
  remembers your choice in this browser.
- **The saving a year.** A model in calendar time (days, weeks, months or years)
  has the **Saving a year vs run to failure** at once: a year's use is a year. For
  one in hours, cycles or km, fill in **Use a year, per unit** (how much one unit
  runs in a year, in the model's unit). It's the run-to-failure cost a year less
  the cost a year at the optimal age, per unit. Add **Units in the fleet** for the
  fleet's too. With an **Interval now** typed, the saving against that is given too.

A saved analysis lists its inputs (the model and the costs) above the answer,
with **Open in Optimal replacement** to rerun it with a new price. Its answer is
as it was saved: when the model has changed since (refitted, or its parameters
edited), it says "Model changed since …" with the parameters then and now. The
model's page lists the saved analyses that use it under **Used in**.

To take the answer elsewhere, the chart's **CSV** button (beside **PNG** and
**SVG**) downloads the cost-rate curve, and **Download as Python** downloads a
script that works the answer out with SurPyval and RePyability from the same
inputs, the interval now included, and prints the numbers on the page.

Sometimes the cost rate has no minimum below running to failure: the result then
shows **Lowest-cost plan: Run to failure**, with the run-to-failure cost rate.
That happens whenever the component isn't wearing out. If
your Weibull β is around 1, the failure rate is constant: a new unit is exactly
as likely to fail as an old one, so swapping a working component for a fresh one
buys you nothing and costs you a replacement. If β is *below* 1, scheduled
replacement is actively harmful — you'd be removing survivors and installing the
riskiest units you have.

This is why the fitted model matters so much here. Preventive replacement only
pays when there's wear-out to pre-empt, and the shape parameter is what tells
you whether there is. A schedule set by habit or by a vendor's default interval
has no way of knowing.

## When replacing is cheaper at a shutdown

Plain age replacement assumes a planned change costs the same on any day. Often
it doesn't. On a plant with a shutdown every six months, changing a part while
the plant is down anyway costs little; stopping the plant between shuts to do it
costs more. So the real question becomes: *at each shut, is this part old enough
to change now, or will it last to the next one?*

That's the **Shutdown calendar** mode. On **Decisions → Strategy → Optimal replacement**,
switch the **Replacement mode** from **Age replacement** to
[Shutdown calendar](/strategy/replacement?mode=calendar), then give it:

- **Life model (non-repairable or degradation)** — a saved model, or **Type parameters** to type a distribution, and
  the **Model time unit** (days, weeks, months, …), so the shut dates can be
  turned into model time.
- **Shuts** — each with what **Replacing at it costs** and when it comes: every
  so often (**Repeats**) or **On dates** you list. **Add a shut** for a second
  kind, such as a weekly stop as well as an annual turnaround.
- **Failure (unplanned) cost** — what a failure costs.
- **Replacing between shuts costs** — what a planned change on an ordinary day
  costs. Leave it blank if you'd never do that.

Today is time 0, and the dates follow from it. A model in hours is taken to run 24
hours a day here. For a unit that runs fewer (an aircraft flying 1,393 hours a
year), give its life in years instead: **Type parameters**, with the life in hours
divided by its hours a year (9,790 ÷ 1,393 = 7.03; the shape stays as it is), and
**Years** as the **Model time unit**.

### A worked example

A part whose life follows a Weibull distribution with **η = 365 days** and
**β = 2** (it wears out). The plant shuts every **180 days**, and changing the
part at a shut costs **100**. A failure costs **400**, and a planned change
between shuts costs **150**. Press **Calculate**:

> **Cost a year:** 362 · **vs run to failure:** −20% · **vs age replacement:** −11%

and, under **The rule**: *At the Shutdown: replace the part if it is older than
138 days.*

![The Shutdown calendar answer: at each shut, replace the part if it is older than 138 days](/guides/img/replacement-02-calendar.png)

So the rule is simple to run on the floor: at each shut, change the part if it
has been in for more than 138 days, and leave it otherwise. It never pays to
stop the plant just to change it. **Against simpler rules** shows what the
alternatives cost: changing it at every shut whatever its age costs about 7%
more, and age replacement at 298 days, ignoring the shuts, about 13% more.
**Where the cost goes** splits the yearly cost between shut changes and
failures, and the schedule below it lists the coming shuts by date with the
chance that each one will need a change.

Airlines call that age a **soft life**: past it, the unit stays on until the next
opportunity (a shop visit, a check) and is changed then.

**One unit now** answers the question for the part in service today. Enter its
age and Reliafy compares replacing it now, at each coming shut (the next, the
one after, and on), between shuts, or running it to failure, with the chance it
fails before each shut, and recommends the cheapest.

**Save analysis** keeps the answer, with today's date, as evidence for an RCM
decision (and to share); **Export CSV** downloads the rule, the simpler rules'
costs and every shut in the plan by date.

The exact methods are free. For calendars whose pattern takes a very long time
to repeat, **Method and limits** offers a sampled method (Pro).

## One planned replacement: as planned, now, later or skipped

When a unit is on a plan that replaces it on fixed times and its next
replacement is coming up, the question is often about that one replacement: do
it as planned, bring it forward, let it slip, or skip it this time. Switch the
**Replacement mode** to
[One planned replacement](/strategy/replacement?mode=next) and give it:

- the **Life model**, the **Planned replacement cost** and the **Unplanned
  (failure) cost**, as for age replacement;
- **The unit's age now**, how often **The plan replaces it every**, and when its
  **Next planned replacement in** falls (within one interval);
- optionally a **Delay to compare**: a slip or a missed visit.

Press **Calculate**. The tiles give the **Lowest expected cost** option, the
**Expected cost, as planned**, and, with a delay, the **Added chance of failing
first** and the **Added expected cost** of that slip (the same figure as the
**Deferred by** row's **Against as planned**). The table lists each
option (**As planned**, **Now**, **Deferred by** the delay, **Skipped**) with
when it's done, its expected cost and the difference against as planned. Each
cost runs to the following planned replacement, where every option has a new
unit in, so they compare like for like. It's worked out exactly (RePyability),
not simulated, and undiscounted. **Details** adds what it costs if every
replacement may slip by the delay. Nothing is saved.

From the Explorer, **Open in › Optimise** on a task fills this in too: the
unit's age, the task's interval as the plan's, and when it's next due.

## Where to go next

If the component is inspected rather than replaced on a schedule — you're
looking for a hidden failure rather than pre-empting a visible one — the
[failure-finding interval](/strategy/failure-finding) calculator under Strategy
is the right tool instead: see
[setting a failure-finding interval](/guides/failure-finding-interval).

If you want to know how many failures to *expect* across a fleet over the next
year, rather than when to replace one item, that's
[fleet forecasting](/guides/forecast-fleet-failures-and-spares).

And if you're deciding among several candidate policies, save each analysis —
Reliafy keeps them under Strategy so you can compare and cite
them later, which matters when someone asks in six months why the interval is
what it is. An [RCM study](/maintenance/rcm) can cite a saved analysis as the evidence for a
failure mode's maintenance task: see
[running an RCM study](/guides/rcm-study).
To check the intervals of a plan you already run against your own failures, see
[check a maintenance plan against its
evidence](/guides/check-a-maintenance-plan-against-evidence).
