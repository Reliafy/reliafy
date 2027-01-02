---
title: "Model system availability (repairable RBD)"
task: "How do I build a repairable reliability block diagram and read its availability?"
category: "Reliability block diagrams"
prerequisites: "A system you can sketch as blocks, and a failure and repair estimate for each block."
related_href: "/systems/b"
related_label: "Open the RBD builder"
order: 30
---

Most reliability block diagrams answer the question *"will this survive to time
t?"*. That's the right question for something you run to failure and replace.
But if your system gets **fixed and put back into service** — a pumping
station, a production line, a data-centre power train — the question you
actually care about is different: *what fraction of the time is it up?*

That's availability, and Reliafy models it as a distinct kind of diagram. This
guide walks through building one.

## Choose the system type first

An RBD in Reliafy is either **non-repairable** (analysed for reliability over
time) or **repairable** (analysed for availability). It's a single choice for
the whole diagram, because it changes what each block needs and what the results
mean — you can't mix the two in one diagram.

Open **Modelling → System models → RBDs → New diagram**. A new diagram asks what happens to a block
that fails: choose **Is repaired**. On a diagram you already have, open its settings in the toolbar
(the button that reads "Hours · Non-repairable") and set **Kind** to *Repairable*. (Non-repairable diagrams give you reliability over time; repairable
ones give you availability — hover the menu for the reminder.)

![The diagram settings, with Kind set to Repairable](/guides/img/availability-02-system.png)

The moment you do, the diagram is in availability mode, and **+ Add block** (or a
right-click on the canvas) offers the blocks a repairable diagram can solve:
**components**, **junctions**, **voting nodes (MooN)** and **standby groups**,
whose duty unit and spares are each repaired when they fail. It also offers
**Parallel (two units, 1 of 2)**: two components side by side through a
junction, where either one keeps the system up and each is repaired on its own.
On an empty diagram the pair is wired from input to output; with a block
selected, it goes in series after it.

**Series (n identical)** and **Parallel (n identical)** work here too: *n* units of
one model, each with the repair time you set in the block's dialog and each repaired on
its own. Reliafy works the block out as the *n* units drawn side by side (parallel: any
one keeps it up) or in a row (series: all must work), so the answer is the same as
drawing them, and each unit has its own row in the results ("Pumps 1", "Pumps 2").

A **Sub-system** block uses another saved repairable diagram as one block, for
example a pump set used on two lines. Its blocks keep their own repair times, costs and
maintenance; in the results each is named for where it is ("Line 1 › Pump A"), and the
same saved pump set on two lines counts as two sets of units. The sub-system must
itself be repairable, and its diagram can't set its own repair crews, maintenance
groups or downtime cost: the diagram it's used in sets those. Edit the saved sub-system
and the diagrams that use it calculate with the change. To edit its blocks in place
instead, use **Maintenance plan › Expand sub-systems**.

**Load-sharing** is shown greyed, with why: its units would have to be repaired one
by one while the others carry more load, which can't be worked out yet. Draw each unit
as a component, or use a non-repairable diagram.

![The + Add block menu in repairable mode](/guides/img/availability-03-add.png)

## Every component needs two distributions

This is the part that's genuinely different from a normal RBD. A repairable
component is characterised by two things:

- **A non-repairable model** — how long it runs before it fails.
- **A repair-time distribution** — how long it takes to get back into service.

Availability depends on the *ratio* of those two, so the repair side matters
just as much as the failure side. A pump that fails monthly but is swapped in
twenty minutes can be more available than one that fails yearly but takes a
week to source parts for. A diagram with only non-repairable models can't tell you that,
which is why Reliafy insists on both.

Double-click a component to set them, each as a **Mean**, **Type parameters** or a
**Saved model**. Repair times are usually right-skewed — most repairs are quick,
a few drag on — so a **lognormal** is the conventional choice for
mean-time-to-repair. The block's summary shows the result: *MTTR 10.8 h* for a
lognormal with μ = 2.3 and σ = 0.4.

An exponential life or repair reopens as its **Mean** (the MTBF or MTTR you
typed), so a new value typed there is a mean too. If a number typed into a
**Type parameters** rate box looks like a mean (72 for a repair rate per hour),
the dialog asks: **Use 0.0139**, **Enter 72 as the MTTR**, or **Keep 72 as the
rate**. **Save block** waits until you choose.

When the repair time doesn't matter (or you have no data for it), tick
**Repaired instantly**: the block still fails, and still costs, but is never
down. **Every block repaired instantly** in the toolbar's **⋯** menu does the
same for the whole diagram.

![The component dialog with a Weibull non-repairable model and a lognormal repair-time distribution](/guides/img/availability-04-models.png)

Wire the diagram up as you normally would: drag from the input handle through
your components to the output, with redundant units in parallel. Or select a
block and use **+ Add block → Copy of it beside it (a separate unit, in parallel)** to add its redundant
partner already wired in (or **New block beside it** for a different one).

![A controller in series with two redundant pumps](/guides/img/availability-05-wired.png)

## Spares on the shelf

A spare in the store is a standby unit: it does nothing until a running one
fails, and the failed one comes back after its repair. So each part with spares
is one **Standby group** (**+ Add block → Standby group**):

- **Units running**: how many the plant needs working at once.
- **Spares**: how many you hold, on standby or on the shelf.
- **Mean repair time**: the repair turnaround, from failing to back on the
  shelf. For a part that's bought new instead, its lead time.

Put one group for each part in a line, and **Calculate**. The availability is
the plant's with those spares. **Which change gains most?** gives what one more
spare of each part adds, the largest first, so you can add spares one at a time
and see what each is worth. With **Add costs to change…** and a price for each,
**Benefit per cost** orders them by gain for the money.

For example, a cooling plant that needs three fans (MTBF 9,000 hours, 14 days to
repair) and two compressors (12,000 hours, 21 days), with one spare of each, is
available 99.10% of the time. One more fan takes it to 99.65%, one more
compressor to 99.42%.

For one part and its lead time alone, the
[Spares forecast](/forecasts/spares) is quicker.

## A unit that gets worse with each repair

Some units don't come back as good as new: each repair patches them up, and the
failures come closer together. If you've fitted that history on
[Models › Repairable](/models/recurrent) (Crow-AMSAA, Duane, Cox-Lewis, ARA,
ARI, G1 or generalised renewal), pick it for the block: it's under
**Repairable models** in the block's **Saved model** list. The model then says
how the unit fails between replacements, and brings its own repairs. The block
still needs its repair time.

A unit that keeps getting worse and is never replaced ends up always broken, so
the block's **Repairs and replacement** section asks *when it's replaced with a
new one*:

- **At an age**: replace it when it reaches that age (with the time and cost of
  a planned replacement, if you know them).
- **After repairs**: repair it so many times, then replace it at the next
  failure.
- **Never**: only for a model whose failure rate never rises. A constant rate
  (HPP) never needs a rule; nor does a Crow-AMSAA or Duane fit with shape 1 or
  less, a Cox-Lewis fit with a trend of 0 or less, or a renewal model whose life
  doesn't wear out (exponential, or Weibull shape 1 or less). The section says
  which applies to your model, in words.

With the block's repair and replacement costs set, Reliafy works out the best
rule and fills it in, marked **Suggested**. Change it if you like; **Find the
best replacement rule** puts the suggestion back.

The section also says how the block's long-run availability is worked out. A
Crow-AMSAA or Duane model with a replacement rule is worked out exactly, and a
Cox-Lewis one numerically, both for free; so is a constant rate. A renewal
model (ARA, ARI, G1, generalised renewal), whose repairs make the unit only
partly as good as new, has no exact long-run answer, so those blocks are
**Simulated · Pro**.

## Check, then calculate

The check runs by itself after each change: click its answer at the right of the toolbar (**✓ Valid**, or the
number of problems) for the full list. In availability mode this checks
the thing that actually blocks the calculation — that every component has *both*
a non-repairable model and a repair time — and it will name any block that's missing one.
Once it passes, the button reads **✓ Valid**; click it to see how the figures
will be found. For this diagram the long-run figures are exact and nothing needs
simulating.

![The validation check: valid, with availability computed without simulation](/guides/img/availability-06-validate.png)

Then switch to **Calculator**. It asks two questions, each with its own input:

- **Out to (the horizon):** pick a month, a year, five years, the **Long run**, or
  **Custom** and type a length. The answer is the average availability over that
  stretch, the failures and downtime expected in it and the uptime, with the
  long-run figure beside it.
- **Availability at t:** type one time. The result shows **Availability at** that
  time: the chance the system is up at that moment (A(t)), with the average from
  0 to t and the failures and downtime by t under it.

Times are in the diagram's unit (hours, unless you set another). Press
**Calculate**. **Times the system fails** counts the whole system stopping, not each block's failures. Both answers are exact, worked out from the failure and repair
models with no simulation, so they carry no sampling range; **What to improve**
shows how the fitted models' own uncertainty widens them (90% two-sided).

### The chance of no stoppage

With **Out to** set, the answer also gives the **chance of no stoppage**: how likely
the system is to run through the whole window without failing once. It's free and
needs no simulation wherever it can be worked out exactly:

- **Blocks in series** (every block alone stops the system), with any life models.
  No repair can come before the first stoppage, so it's the chance each block
  survives the window from its age, multiplied together. Repair times don't matter.
- **Exponential lives and repairs**, in any arrangement. Repairs count: one pump
  can fail and be repaired while its partner keeps the system up.

It works from new, or from **As of now** (the blocks' ages and any block in repair).
A worn lathe shows why the ages matter: a spindle at 9,000 h (Weibull, scale
14,000 h, shape 2.2) in series with a chuck at 5,000 h (Weibull, scale 7,000 h, shape
1.7) has a **62.50%** chance of no stoppage over the next 1,500 h. From new it would
be 92.29%. A block that's down now in a series diagram makes it 0.

Wear-out lives or other repair-time models in a redundant arrangement, standby
groups, planned work and common-cause groups have no exact answer. The answer then
says why, naming the blocks, and offers the simulation beside it (a quick one is
free a few times a day; the full one is Pro). Once it has run, the answer gives the
share of simulated windows with **no downtime at all**, which counts planned work
too, and the simulated availability on a line of its own beside the exact one.

The answer names what it took the **Repair crews** to be: **No limit**, or the
number set. Every repair starts at once unless you limit the **repair crews**, which every block shares: open the
diagram's settings in the toolbar and press **Repair crews**. The button then names the limit ("Days ·
Repairable · 1 repair crew").

Many blocks sharing busy repair crews have no exact long-run answer either. With
**Long run** chosen, the simulation runs past its start: failed blocks queue, and the
first weeks from new say little about later. The answer is the mean over the second half
of the run, with the times it covers beside it. If that half was still changing, there is
no long-run figure and the answer gives the window's own, with the hours down in it.

### A block that may not start

Some blocks have to start when the window begins: a standby generator when the
mains fail, a fire pump when the alarm sounds. Open the block and give its
**Chance it starts** under **Start on demand** (98 for 98%). Leave it blank if it
always starts, or if it's already running.

The chance counts **once, at the start of the window**. If the block fails to
start, it goes straight into repair; once repaired it's taken to start, because
getting it running again is part of the repair. A block that's already down under
**As of now** is in repair, so its chance doesn't apply. The long-run availability
doesn't change: in the long run the start is forgotten.

Every figure over the window takes it in: the availability over time, the share of
the window with the system up, the expected failures and downtime, the chance of no
stoppage, and the simulation. Each is worked out for every way the blocks can start
or not, then weighted by how likely that is, so a figure that was exact stays exact.
The answer lists the blocks under **Starts on demand**.

For example, a plant nursery's two frost heaters, either one enough, each with an
MTBF of 600 h and a mean repair of 8 h. The frost comes now, heater B is 3 h into a
repair and heater A must light, with a 95% chance. Over the next 48 h the chance of
heat throughout is **93.62%**: the 98.55% it would be if A always lit, times A's
95%. The heat is on for **99.46%** of the 48 h, on average.

Spares that may not start when a running unit fails are a standby group's
**Chance a spare starts** instead: that one counts at every switch-over.

### How long until it first stops: Reliability

Availability says how much of the time the system is up. The **Reliability** view, beside **Availability** at the
top of the Calculator, answers the other question: how long until the system first goes down, and the chance it
runs a chosen time without a stoppage. It's laid out like a non-repairable diagram's Calculator: **Out to** (a
month, a year, five years, **Auto** or **Custom**) sets the horizon and the time the answer is read at, then the
**chance of no stoppage** over it, the **mean time to first failure**, the **B10** and **B50** lives, the **design
life** at the reliability you set, and the curve. **As of now** starts it from today's ages, with any block down
now counted as in repair for as long as you say. A block's **State now** can also be **By condition**: the
unit in service now judged by a condition and life model from its readings, its replacements by the block's own
life model ([how](/guides/condition-based-risk)).

Repairs count: one pump can fail and be repaired while its partner keeps the system up, so a redundant system
lasts longer than the same diagram without repairs. In series no repair can come before the first stoppage, so
the answer is the non-repairable one for the same lives. For example, a drying room (a thermostat with an MTBF of
30,000 h and a mean repair of 6 h, then two dehumidifiers, either one enough, each with an MTBF of 1,500 h and a
mean repair of 36 h), the chance of 30 days with no stoppage is **95.65%** from new, and **93.50%** with
dehumidifier B 12 h into a repair.

The note under the answer says how it was worked out. Blocks in series (any life models) or exponential lives and
repairs are exact and free. Anything else is simulated, from thousands of histories: that's Pro, and the Free plan
gets the quick, time-capped run. A confidence band from fitted blocks comes with the exact answer; tick
**Confidence band** as on a non-repairable diagram. The chance of no stoppage then gets a 90% one-sided
lower bound (at least this likely to run the time without a stoppage), and the lives theirs; the shaded
band on the curve is two-sided 90%.

## Reading the results

![Availability results: 99.384% in the long run, the weakest link and the largest single gain](/guides/img/availability-07-results.png)

The headline is the **long-run availability** — the fraction of time the system
is up — with the downtime it means in a year, in the diagram's unit or in hours. Where the
whole diagram is one vote, what it needs is under it (*At least 17 of 20 up*). For the example, a
controller in series with two redundant pumps, that's **99.384%**, about
**54 hours down a year**. The chart under it is availability over time, A(t),
settling from 100% when everything is new to its long-run value.

Change the diagram and calculate again, and **Before** shows the answer it had just before, beside the new one,
with what changed (*MTTR 2 d, not 3 d, on 20 blocks*). It's one earlier answer, kept in this browser tab only.

**Weakest link** names the block behind most of the downtime: here the
**controller, with 97%**, because it sits alone in series while the pumps cover
for each other. It's left out
where every block is alike, as none is weaker than the rest. **Largest single gain** names the change from **What to improve**
with the largest effect (**Largest gain** where that's alike blocks moved together): a 10% shorter mean repair
time on the controller lifts availability to 99.444% and saves about 5 hours of
downtime a year.

**What to improve** below ranks every lever the same way: each block's mean
life, its repair time, its proof-test interval, a common-cause β, one more repair
crew. Blocks replaced together in a maintenance group have one interval
lever for the group, moved together, so the group's stop is never split. A
lever whose step changes nothing is listed as **No effect**, not ranked. Blocks that are
alike and joined the same way (20 identical taxis at one vote) are one row: *any one of
the 20*. **All 20 together** beside it is the same step on every one of them, worked out as one
change to the diagram: a 10% shorter repair on 20 taxis (one failure every 45 days, 3 days to repair, 17 needed)
lifts 96.70% to 97.60%, where on one of them it adds 0.05 points. On a
simulated diagram, a step the simulation can't tell from no change goes the
way the lever helps (a longer life, a shorter repair) and ranks below the
gains it can tell. In the example the pumps' levers are worth about a thirtieth of the
controller's. That's the asymmetry worth knowing before you spend money:
redundancy and faster repairs pay where the downtime is, and do almost nothing
elsewhere, however satisfying they feel.

The figures behind the headline (mean up and down time, failure frequency
per hour with the stops a year beside it,
expected failures and downtime over the window, and each block's importance) are
under **Details and simulation**. There, **Run simulation** (Pro) adds the spread of outcomes:
**Downtime risk** (the median downtime per window with its 5th to 95th
percentile band, and the downtime in the worst 1 year in 10), a confidence band,
and the chance of a window with no downtime. The range given beside the
simulated availability is the precision of the average, not the spread from one
year to the next. On the Free plan,
**Run quick simulation** gives a shorter, time-capped estimate a few times a
day. Each run on a saved diagram is kept under **Run history** (7 days on Free,
90 on Pro), where you can compare two runs side by side. Coming back to the
diagram, the Calculator opens on the horizon you last used and links to its last
simulation.

## Where to go next

Save the diagram and it keeps its repairable setting, so you can come back and
re-run it as your failure and repair estimates improve.

If you want the theory behind the numbers — the MTBF/MTTR formula, how
availability composes through series and parallel structures, and the
distinction between inherent and operational availability — that's covered in
the Learn article on [system availability](/learn/system-availability).

The analysis comes from [RePyability](https://github.com/derrynknife/RePyability),
an open-source Python library; its guide to
[repairable systems](https://derrynknife.github.io/RePyability/guide/repairable/)
runs the same calculations in code.

To start a diagram from the equipment as it stands today (what is down now, and
how long each part has run) rather than from new, see [the chance a system lasts
from the equipment you have today](/guides/rbd-as-it-is-today).
