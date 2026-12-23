---
title: "Predict failure from condition measurements"
task: "How do I turn wear or degradation readings into a remaining-life prediction?"
category: "Life data modelling"
prerequisites: "Repeated measurements of a degrading quantity on several items, and a threshold that counts as failure."
related_href: "/models/degradation"
related_label: "Open degradation models"
order: 17
---

Some things don't fail without warning. Brake pads wear, bearings vibrate more,
insulation resistance drops, crack lengths grow. If you're measuring that
quantity, you have something much better than a failure history: you can see
failure *coming*, on the specific item in front of you, before it happens.

Degradation modelling turns those readings into a prediction. Instead of "units
of this type last about 4,000 hours on average", you get "this pad crosses the
limit in about 600 hours."

## What your data looks like

Long format: repeated measurements over time, for several items.

```
item,hours,wear_mm
pad-01,500,1.16
pad-01,1050,1.96
pad-02,500,1.15
```

Three columns matter:

- **Item id** — which item the reading belongs to.
- **Time** — when the measurement was taken.
- **Measurement** — the measured value.

You want several items, each measured several times. A single item's history
tells you about that item; a population tells you about the spread, which is what
lets you put uncertainty around a prediction.

## Defining failure

The other half of the model is the **failure threshold** — the value of *y* at
which the item is considered failed. An 8 mm wear limit, a minimum insulation
resistance, a maximum vibration amplitude.

This is a judgement call, and it's yours to make. It's usually a standard, a
manufacturer's limit, or the point past which secondary damage begins. It's worth
being deliberate about, because everything downstream is expressed relative to it.

Go to **Modelling → Models → Degradation → New model** and pick your dataset under **Saved
data** (datasets of readings come first; the rest are greyed out, with the reason), or upload a
file (it's saved as a dataset first: the dialog asks for **Item (i)**, **When it was read (x)** and
**Reading (m)** first, and needs no failure status). The dialog points out rows that look
wrong before they're saved: a row that repeats an earlier one exactly, and a
reading more than 10 times off its item's other readings (a value in inches
among millimetres, say). Nothing changes unless you press **Leave out the
repeated rows**, **Leave out the out-of-scale readings** or, for an inch value,
**Convert from inches (× 25.4)**. Readings added under **Add measurements** are
checked the same way. There is no
column step: the dataset's reading gives the three a degradation fit reads,
shown in one line with **Change**: **Item (i)**, **When it was read (x)** with its unit, and
**Reading (m)**, the measured value, with its unit, so the outputs are labelled properly. There is
no failure status: an item's readings simply stop. Anything that needs settling (an item
column with only one item, items read only once) is said under that line, with
**Change the reading**. A dataset that holds life data with its **Measurements** (readings on
the same units; see [condition and life](/guides/condition-based-risk)) is read
here by its measurements.

On the **Model** step you name the model and set its fixed inputs: **Fails when
m falls to** (or **rises to**) the **failure threshold**, in m's unit, and the
**path** — how degradation progresses. Which way m goes is guessed from the
first readings and checked against the threshold; the fit itself reads each
item's path. The
default, **Best (auto-select by AICc)**, tries all nine paths and keeps the one
with the lowest AICc whose paths keep heading to the threshold: a shape whose
path for some item turns back before it gets there (a quadratic tread loss that
curves up again) is left out, and Diagnostics names it and the items. Shapes
with no AICc (Power, Logarithmic, Lloyd-Lipow and Michaelis-Menten aren't
defined at time 0, so readings at 0 leave them out) are listed as not fitted,
with the reason. With only two or three readings an item there is nothing to
compare the shapes on, and it fits a straight line. **Linear** is the common case for steady wear; choose another
when the physics says wear accelerates or plateaus. Under **Advanced** (the
defaults are fine) are the life distribution and the population method. What the model does is fit a path to each item, extrapolate each to the
threshold, and then fit a life distribution to the resulting crossing times —
which is how a set of wear curves becomes a reliability model of the population.

![A fitted degradation model: wear paths extrapolated to the threshold](/guides/img/degradation-01-model.png)

For the sample brake pads (six pads, an 8 mm wear limit, linear paths) the
crossing times fit a Weibull with a mean life of **5,960 hours**. The line under
the model's name gives the answer: a new item's B10 is **4,710 hours** (the time by which 10%
of pads reach the limit), with **≥ 3,670 at 90%** beside it: we're 90% sure at
least 90% of pads last 3,670 hours. That one-sided lower bound is the design
life to plan with; the shaded band on the reliability curve is two-sided 90%.

A reading can move away from the threshold: a tyre whose tread reads deeper at a
later check. The form lists those readings under **Readings to check**, each with the
one it goes against. Tick one to leave it out of this fit. The model says how many
were left out, and which; the dataset keeps them all. An item needs readings at two
times for a path, so with only two of them neither can be left out.

B10 is for a new pad, one with no readings yet. The pads you've read have their
own times on the **Data** tab, and they can all be later than B10.

## Wear in random steps: a gamma or Wiener process

Some wear isn't a smooth path per item but builds up in random steps: a brake
pad loses a little on each landing, more on some than others. For that, choose
a process as the **path**:

- **Gamma process (wear only grows)**: every step is wear added, never taken
  away. Its two numbers are the shape per unit of time (α) and the rate per unit
  of wear (β); the mean wear rate is α ÷ β.
- **Wiener process (wear can dip)**: a steady drift (μ) with random ups and
  downs (σ), for a reading that can go back a little (a noisy gauge, a crack
  that closes when unloaded).

A process doesn't fit a path to each item. The whole population shares the two
numbers, read off the steps between each item's readings, and an item fails the
first time its wear reaches the threshold. Give **New part** (its reading when
new) if you know it: every item then starts there at time 0, so the step to its
first reading counts too. Left blank, it's estimated from the readings. A
reading that falls to its limit (a pad's thickness) is fitted as wear lost.

The model's page shows **Wear** (the readings, the mean wear line and the
limit, beside the two numbers with their 90% two-sided ranges), **Time to
limit** (the reliability curve with its 90% two-sided band, and B50, B10 and B1
with 90% one-sided lower bounds) and **Data**. Eight brake pads read every 500
landings, new at 0 mm with a 6 mm limit, give a gamma process wearing about
0.00084 mm a landing: 10% of pads reach 6 mm by about 6,650 landings.

A saved process plugs straight into a block diagram: a **Wear** block's **From a
saved model** takes it (see [build an RBD](/guides/build-an-rbd)), and the
diagram follows it when you refit it. Tracked items need a path model, so
**Track items** isn't offered for a process.

## Reading the model's page

The page has five tabs:

- **Paths**: each item's readings and fitted path against the threshold (paler
  past the item's last reading), with the first items to reach it, the path
  shape, the life model and the design life beside them. With more than eight
  items, those first three are in colour and named; the rest are grey.
- **Calculator**: the population's reliability curve with its confidence band.
  Enter a reliability to get the time (the best estimate and the design life),
  or a time to get the reliability. Change the confidence here too. These are for
  an item with no readings yet: one with readings has its own time under **Data**.
- **Model characteristics**: the mean life, the design life and the B-lives
  (B1, B5, B10, B50) with their band.
- **Diagnostics**: can you trust it? *Do the two routes to a life agree?*
  compares the life the path model implies with the life fitted to the
  crossing times. *Do the readings scatter evenly about each path?* shows each
  reading less its path: a curve or a funnel there says the path shape doesn't
  suit the readings. When the fit chose the path, *Which path shape fits the
  readings best?* ranks every shape it tried.
- **Data**: what the model was fitted to, when each item reaches the threshold,
  soonest first, and every parameter. **Best estimate** starts from the spread of
  all the items' paths and moves to the item's own readings, with a 90% lower
  bound beside it. **Its own line** is where the item's fitted line alone gets
  there, and **Rate** is how fast that line moves at the last reading. With two
  readings an item there is no scatter to work a range from, so only its own line
  is given.

**Work to your shutdown dates.** Where every item's time counts from the same day
(belts all fitted in March 2023), give that day in **Time 0 is** on the **Data** tab,
and every time has its date beside it, there and on the **Paths** chart. Ages the
app worked out from one start fill it in for you. Then put the shutdown in
**Reached by**: each item's chance of having reached the threshold by then, the
chance that at least one has, and, shaded, the items whose 90% lower bound comes
first. Those chances come from the same spread as the best estimate and its
bound, so an item whose bound is that very day has a chance of 10%. The dates are
kept in your browser and go into the **CSV**.

## From population to individual

The population model is useful, but the real payoff is per-asset.

Under **Decisions → Risk →** [Condition monitoring](/risk) (or **Track items** on the model's page, which opens the model's fleet, or a new one on that model),
**Track the model's items** brings in every item the model was fitted to, with its
readings, and **CSV** downloads the list; **Register item** adds another one — Truck 07's front-left pad, specifically. Record measurements against
them as you take them; the items with the least life left are at the top. Each new reading updates that asset's own projection: its
current trajectory, when it's forecast to cross the threshold, and how much
confidence to place in that. Each asset's life left, counted from its last reading
and not from today, comes with a 90% lower
bound (the sample Truck 12 pad: *4,585 hours, at least 4,290 at 90%*), and its page shows
**Expected limit crossing** and **Crossing, lower bound (90% one-sided)**: with 90% confidence it
won't cross before that. Change the
**Confidence** there for a stricter or looser bound.

The tracked figure is worked out from the readings registered for that asset
under Condition monitoring, starting from the spread of the model's paths. It
is worked out the same way as **Best estimate** on the model's **Data** tab, so
the two differ only when they're based on different readings (one registered
reading against a dozen in the dataset, say).

That's the loop that makes condition monitoring worth the effort. A reading taken
on Tuesday can change a replacement date by Wednesday, for one named asset,
rather than feeding a fleet-wide average that nobody acts on.

![Condition monitoring: each tracked asset with its projected threshold crossing](/guides/img/degradation-02-tracking.png)

## A caution about extrapolation

Predicting a crossing time means extrapolating beyond your last measurement, and
the further out it is, the less you should trust it. An item at 30% of its
threshold has a wide, soft prediction; one at 85% with a consistent trend has a
sharp one.

Treat early predictions as *ordering information* — which assets are ahead of the
pack — rather than dates to put in a plan. As readings accumulate the predictions
tighten, and that's when they're worth scheduling against.

## Run it yourself in Python

**Download as Python**, first in the model page's **⋯** menu, gives a script that refits a degradation model with
SurPyval from its data and prints the numbers on the page. It's free for everyone who can open the model.

## Where to go next

The modelling approaches and worked examples are covered in the blog post on
[degradation analysis](/blog/degradation-analysis-predicting-failure).

If you'd rather predict from failure history than from condition readings,
[fit a non-repairable model](/guides/fit-your-first-model) instead — the two are
complementary, and plenty of equipment justifies both.
