---
title: "Overhaul every so often, and replace after so many overhauls"
task: "How often should I overhaul a repairable unit, and after how many overhauls should I replace it instead?"
category: "Maintenance strategy"
prerequisites: "A repairable model of the unit with minimal repair (Crow-AMSAA, Duane, HPP or Cox-Lewis), saved or typed in, and what a repair, an overhaul and a replacement cost."
related_href: "/strategy/overhaul-replace"
related_label: "Open overhaul and replace"
order: 24
---

A gearbox, an engine or a pump is repaired when it fails and carries on, a
little worse each time: its failures come more often as it ages. An overhaul
takes off part of that age but doesn't make it new. A replacement does. So the
question is two numbers: **overhaul every X**, and **replace after N
overhauls**. Overhaul too rarely and you pay for repairs; too often and you pay
for overhauls. Replace too soon and you throw away a working unit; too late and
the age the overhauls leave behind piles up.

Reliafy finds the X and N with the lowest long-run cost, and puts the plan
beside the simpler ones, so you can see what each choice costs.

## Choose the model and enter the costs

Open **Decisions → Strategy → Overhaul and replace**. Under **Repairable model**,
choose **Saved model** for a model from Models › Repairable, or **Type parameters**
to type in a Crow-AMSAA or Duane model's scale alpha and shape beta (with its
unit). The model must be a minimal-repair one: an imperfect-repair model can't
say how often an overhauled unit fails, so it's refused with that reason. Times
stay in the model's unit, so a model in flight hours gives an answer in flight
hours.

**Between replacements** says what happens to the unit: **Repaired and
overhauled**, or **Repaired only** when it's never overhauled, which needs just
the two costs and answers with one number, how often to replace it.

Then enter:

- **Repair cost, per failure**: fixing one failure.
- **Overhaul cost**: more than a repair, or you'd overhaul at every failure.
- **Replacement cost**: a new unit fitted.
- **An overhaul takes off (% of its age)**: 100% makes it as good as new; 50%
  takes off half its age. There's no default: ask whoever does the overhaul.
- **Most overhauls to search** (19 if left blank).
- **Replaced now at** (optional): the interval you work to today, priced beside
  the best one and marked on the chart.
- **Use a year** (optional): what the unit runs a year, in the model's unit. The
  costs are then given a year as well.

**Downtime (optional)** takes the hours a repair, an overhaul and a replacement
keep the unit down, and the cost of an hour down. Each event's cost then
includes its downtime. The model's clock stops while the unit is down, so
downtime adds cost, not time.

Press **Calculate**.

## Read the answer

The result is four figures for the cheapest plan searched: **Overhaul every**
(the interval X), **Replace after** (the number of overhauls N, with the
replacement interval), the **Cost rate** per unit of time (a long-run average, not discounted) and the **Repairs per
replacement cycle**. For a gearbox modelled as a power law with alpha 500 and
beta 2.2 flight hours, a repair at 3,000, an overhaul at 22,500 that takes off
60% of its age, and a replacement at 90,000: **Overhaul every 805 flight hours**
and **Replace after 19 overhauls**. **Overhaul every: None** means the cheapest
plan has no overhauls (replace only). When the failures don't get more frequent
with age, the result is **Lowest-cost plan: Run to failure**, with its cost
rate.

On a saved model fitted to data, a **Repaired only** answer also gives the
interval's 90% two-sided range from the fit, and any plan says when its replacement
is past the longest record in the data. A saved analysis keeps both. One saved from
a model's **Overhaul interval** also keeps the cost of repairs only that the interval was
compared with there.

The chart shows the cost rate against the overhaul interval for no overhauls
(replace only) and for a few numbers of overhauls, with the best plan marked.

**Against the other plans** puts the best plan beside three simpler ones,
each at its own best:

- **Run to failure**: repair each failure and replace the unit at the n-th
  failure (the best n), with no planned work. Its interval, marked ≈, is when
  that failure comes, on average.
- **Overhaul only, never replace.**
- **Replace only, no overhauls.**

Its last column says how much more or less each plan costs than the best one,
as a share of the best plan's cost. The cheapest plan of another kind can beat
the best overhaul-and-replace plan, and when it does, a note under the figures
says so. In the gearbox example, overhauling every 736 flight
hours and never replacing costs 5.0% less, because each overhaul takes off so much age that the unit
never gets old enough for a replacement to pay. A best plan at the most
overhauls searched points the same way: search more and compare.

**Repaired only** gives **Replace every** instead. For a compressor modelled as a
power law with alpha 1,500 and beta 2.4 hours, a repair at 900 and a replacement at
25,000: **Replace every 5,210 hours**, at a cost rate of 8.228 an hour with about
20 repairs on the way. Replaced at 8,000 hours it costs 14% more. The table also
prices half and twice the best interval, 32% and 39% more here.

Under **Replace every**, and shaded on the chart, are the intervals **within 1% of
the lowest cost**: 4,620 to 5,860 hours here. Anywhere between them costs nearly
the same, so a replacement can move to suit a budget or a shutdown.

**The best X for each number of overhauls** lists every N with its own best
interval and cost rate, and **How it's worked out** gives the method and its
assumptions.

## Save it, or work from a position

Press **Save analysis** to keep the answer. It's worked out again on the server
from the inputs, so it can be evidence for an RCM decision.

On a repairable model's own page the same tool is under **Plan ahead →
Overhaul and replace**, and **Overhaul interval** beside it answers from the two
costs alone, with the range the fit allows and, for one unit, how far it is from
the end of its record to the interval, marked on the curve too. **Use this model**,
top right of the page, opens either. An answer saved from **Overhaul interval** keeps
those labels: **Overhaul or replace every**. On the Explorer's **Models** tab, a model's ⋯ menu
has **Add a strategy…**: the strategy tools for that kind of model open beside
the tree, the position's class costs filled in where they're set. Once you save
one there, the model has a **Strategy** row under it.

Run from a position, a model in running hours is put on the calendar at that
position's operating plan: 1,000 h is about 125 days at 8 hours a day. With no
plan set, it's taken to run all the time, 24 hours a day. The answer says which.
A model in km or cycles needs the plan's **Other use** (400 km a day, say);
without it, the answer says it can't be put on dates and what to set.

## Repair or replace, for a fleet

Some units are worse than others: they fail far more often and are written off
sooner. For a fleet like that, choose **Fleet: repair or replace** at the top of
the page. It prices three rules for a new unit, whose frailty (how much more
often than a typical unit it fails) isn't known yet:

- **Keep repairing until written off**: repair every failure.
- **Replace at an age**: as above, but replace a unit that reaches the best age.
- **Replace at a failure**: repair the first few failures and replace at the
  k-th. Counting failures is how a fleet finds its worst units.

Enter the joint frailty model's parameters:

- **Repeat failures: scale** and **shape**: a typical unit expects
  (t / scale)^shape failures by age t.
- **Write-offs: scale** and **shape**: the Weibull life to a write-off.
- **Frailty variance**: how much units differ (0 if they're alike).
- **Frailty's power on write-offs** (1 if left blank): how much more a frail
  unit's write-off risk rises.
- **Unit of the model's times**.

Then the **Repair cost, per failure**, the **Replacement cost**, and optionally
the **Other cost of a failure** (its downtime), the **Write-off cost** (the
replacement plus the failure cost if left blank) and the **Most failures to
search** (30). Press **Calculate**.

For repeat failures at scale 100 and shape 2, write-offs at Weibull 400 and 2,
a frailty variance of 0.5, a repair at 1, a replacement at 10 and a failure
cost of 2, the figures are **Lowest cost rate: Replace at a failure**, **Its
cost rate** 0.08987 per hour, **Best replacement age** 199 hours (0.1108 per
hour) and **Best failure to replace at** the 4th. **Each rule** lists the three
with their cost rates and how much more each costs than the lowest; keeping on
repairing costs 50% more here.

It's worked out numerically from the model's parameters by RePyability (no
simulation), so it's free. Typed parameters carry no uncertainty, so there are
no bounds on the cost rates. It's undiscounted. The same calculation is
`analyse repair_or_replace` in the API, the CLI and over MCP.

## What it assumes

- Each failure is repaired back to how it was just before it failed (minimal
  repair), so the failure rate follows the unit's age.
- An overhaul takes off a fixed share of the unit's age; a replacement makes it
  new.
- Costs are long-run averages over many replacement cycles, not discounted.
- It's exact, worked out from the model's failure intensity, so it's free.
