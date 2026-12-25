---
title: "Missions: what will happen"
task: "How do I set up a mission on an asset (a 10-hour sortie or a year of use) and see the chance it completes and the failures to expect?"
category: "Maintenance strategy"
prerequisites: "A position with a model, an RBD, or positions inside it."
order: 28
# Reliafy Maintenance is operators-only for now: this guide is opened from the
# Explorer's Missions tab itself and stays out of the index until Maintenance opens.
hidden: true
---

A **mission** is a saved what-if: this system run through phases over a
stretch of time. It might be a 10-hour sortie, a summer peak, or a year of use.
Quick, one-off answers stay where the thing is (a model's Calculator, Optimise…,
the left menu's forecasts). A mission is the deliberate, detailed version you
keep and come back to. Nothing makes one for you.

## Where missions live

Open **Assets → Explorer** and choose the **Missions** tab. Pick a position,
and the tab lists every mission there and on the positions below it. Each
mission sits under the position it lives on, with its phases under it, then
each phase's covariates and node status rules. The heading counts them: "2 here
· 3 on 2 positions below".

A diagram that isn't on any product or asset (two camp generators drawn on
their own, say) takes its phases in the RBD builder instead: open it, then the
**⋯** menu at the right of the toolbar, **Phased mission…** (see
[phased missions](/guides/phased-missions)). Standby, start chances and
starts or landings by phase work there too.

Missions also still show under the model each runs on, on the **Models** tab.

## Make one

On a position, choose **New mission on …** (in the heading, or the row's menu). The
button names the position the mission is made on ("New mission on Pump A…"), so
with several in the tree you can see which one you are choosing. It stays
beside a position's missions after the first, for a second one (a summer and a
winter mission).
A mission covers that position and what's inside it, nothing above it. **For**
says so, and lists each position above: pick the top to cover the whole asset
or product. The form asks for its name, then, under **Clock and length** and **What it runs on**:

- **Clock:** **Operating time** or **Calendar time**.
  - **Operating time** is for a mission measured in use: a 10-flight-hour
    sortie, 500 cycles. Its length and every phase are in operating units:
    hours of operation (call them what you call them: "flight hours",
    "running hours"), or cycles or km where the models count in them. No date
    or calendar is needed; **On the calendar (optional)** puts it on the
    calendar if you want its dates.
  - **Calendar time** is for a stretch of the calendar: a summer, a year of
    use. Give a **start** (now or a date), a **length** in days, weeks, months
    or years, and its **calendar**: **Linked to Operations** uses this
    position's duty (its own, or the one from above; all the time with none),
    or give it its own duty, hours a day and days a week. The answers say how
    it converts: "12 months ≈ 2,087 operating hours at 8 h a day, 5 days a
    week". Linked to an operating plan that varies (weekends off, a
    campaign, set runs), it counts the hours the plan really gives over the
    mission's own days from its start, not the year's average: "1 months
    from 1 Dec 2026 ≈ 488 operating hours on this position's operating plan
    as it runs", and each phase gets the hours of its own stretch. Its phases
    show in the same calendar unit.
- **Length:** in the clock's units. A length in cycles or km against models
  that count in hours needs a rate, and is refused with a message until it has
  one.
- **Starting state:** **New**, or **As today**, each block at its item's age
  now. **Starting ages** under the answers lists each block's age and where
  it came from: its counter, the days since it was fitted, or 24 h a day when
  it has no counter and no duty. A block with no age to read starts new, and
  says why. A counter with no reading at the fitting date counts from 0 at
  the fitting when it's on the position itself and the item went in new;
  otherwise record its reading at fitting. An item fitted with **Date
  unknown** counts from the counter's 0: its latest reading is its age, and
  Starting ages says so. A counter read once, some days ago, gives its age
  at that reading, not carried on to today until a second reading gives a
  usage rate. A mission flown on one part (a position with one part inside,
  or its own model) shows the same choice as **New**, **An age** or **Its age
  now**: As today saves Its age now. A life in landings reads a
  landings counter, never a cycles one. A life on hours and starts reads
  both: its run-hour counter and its start counter (with no start counter
  and no usage rate on the block, the answer asks for one). A
  new mission on an asset with items fitted starts As today, and so does one on
  a product's design whose built items have meters; any other design starts
  New. Switching between them works the answers
  out again at once, without saving; **Save** keeps the choice. As today on
  a design has no age to read, and the answers say it's the from-new figure.
  - **Enter readings…** (As today, by the figure when a part has no age, and
    under **Starting ages**) opens one box for each meter the ages are read
    from, all on one day. A part with no counter gets one with its first
    reading; parts counted on the same meter share a box. Where one hour meter
    serves the whole asset, its box stands for every part with no counter of
    its own. **Save readings** works the answers out again.
  - **Before the mission** (As today, once the answers have read the ages): a
    row for each block with an age. **Renew** is a what-if: that part starts
    the mission new (nothing is recorded against the item), and **Starting
    ages** says so. **Stress so far** is what a block ran at over its age, one
    box for each covariate its phases set (a temperature typed with its unit,
    "75 °C"). Left blank, its past is taken at the first phase's values. It
    matters to a block on an accelerated life model, where the wear done at one
    stress counts at the next: two seals of the same age, one run hot, get
    different answers. On a proportional-hazards block the past cancels out
    and the answer doesn't change. Ticking **Renew** works the answers out
    again at once; after typing a stress so far, press **Calculate**. Neither
    saves anything: **Save** keeps them. On a built item's copy
    of its design's mission they're the item's own: the copy still follows the
    design.
- **Runs on:** a saved RBD on this position or one below it (the RBD made
  from a product's structure included), or **Built from its positions**.
  Built from its positions keeps the redundancy sets marked in the tree
  (k of n, standby) and puts the positions in no set in series. Before it's
  added, **New mission** asks about look-alikes inside that no set marks
  ("Fan 1", "Fan 2", "Fan 3"), the same question **Make an RBD** asks:
  **Every one needed**, **Fewer will do** or **Duty and standby**, and how
  many. The answers are saved on the tree as redundancy sets. The mission
  says so when everything ended up in series, until you rewire its RBD.
  Either way the mission gets an RBD of its own (a copy), so changing it never
  changes the original. A mission built from its positions (or from a
  position's model) is a copy of their models too: when a position's model in
  use changes, the mission says **Out of date**, names the blocks, and its
  figure isn't called exact until you press **Refresh**, which gives each of
  those blocks the model in use now and keeps the phases.

**A position with more than one life model** (fatigue by landings and seal
leaks by flight hours, say) counts every one: each is its own block, in
series, so either way of failing ends the mission. Each runs on its own
measure: a model in landings or cycles uses the landings each phase counts,
and a model on two clocks (hours and starts) uses each phase's hours and its
starts. A position's usage rate only fills in a phase that counts none. Two models for the same failures (a design figure and a
field fit, both for every failure, or both for the same failure mode) are
alternatives, so only the one in use counts. The answers name the models
combined and any left out; give each model its failure mode on the Models
tab to combine them. A mission added on one model's row runs on that model
alone.

The mission starts with one phase covering its whole length. Add phases, give
each its covariates (a constant value, or a schedule over the phase) and say
which blocks each needs, just as in
the Missions and phases guide. When a block's model counts landings, starts or
cycles (or a model on two clocks counts starts), each phase has a box for that
count beside its duration (on the phase's details and in the mission editor):
a phase of landings only can last no time and reads "40 landings" in the table.
**New mission** asks for the same counts beside its length, for its first
phase. A one-shot block (a chance per demand) gets a **times called on** box on
each phase's details. The phases rule: the mission's length is always their
sum.

## The two answers

Open a mission (double-click it, or **Open** in its menu) to see two cards, over
the set-up they come from:

- **Chance of completing:** the chance the system gets through every phase
  without a system failure, on the mission's clock ("97.8% chance of
  completing a 10-flight-hour mission"): 97.8% means about 98 in 100 missions
  like this finish without a system failure. Its bound is **90% one-sided**: at
  least this chance, from the fitted models' uncertainty. A mission of several
  phases has no bound yet, and says so.

  When a block's load (or another covariate) changes from phase to phase, the
  card says how the change is applied, as the RBD Calculator does: as
  **proportional hazards** (the failure rate follows the value in each phase,
  and wear done at one level isn't carried into the next) or as **cumulative
  wear** (accelerated failure time or accelerated life: each hour ages the part
  at the rate for that phase, and the wear carries on). The two give different
  answers for the same phases. A value outside the model's data is held at the
  edge of it, and the card says so ("50% is held at 60%, the lowest in the
  model's data").
- **Failures to expect:** the part failures during the mission when each failed
  part is replaced at once with a like new one, whether or not it stops the
  mission, with a **90% two-sided range**
  of outcomes ("0–2 part failures · 90% two-sided": in 90 of 100 missions like
  this, between 0 and 2 parts fail). The range
  comes from simulated missions, which is Pro. When the range is 0 part
  failures, the card adds the share of missions with a failure. Where every
  part failure ends the mission (nothing redundant), that share is exactly 100%
  minus the chance of completing. Where a part can fail and the mission still
  complete, it reads **simulated missions with a part failure**, with the
  number of simulated missions, and can be larger than 100% minus the chance. When phases switch blocks off,
  stand them by or change a vote, each block is counted over the share of the
  mission it runs: a block not needed in a phase still runs, and a spare on
  standby runs only at its dormancy while idle. The card lists each share. A
  phase with a life model of its own, or a block guaranteed working whose
  failure rate changes with age, has no figure here yet.

Under the cards, it says what it assumed: its running time and dates, the
starting state, and that **planned maintenance isn't counted yet**. The current
maintenance plan on its positions is listed, read only.

A block with no model, or only a placeholder for one, stops both answers. They
name it: give it a model in its RBD, then open the mission again.

## Each built item on a product's design

On a product's design (**Products**, then the product, then its **Missions**
tab), a mission that has items built from the design shows **Built items**
above its answers: one table with each built item's chance of completing, each
flown on its own copy of the mission from its own starting state (as today, with
that copy's renewals and stress so far), the lowest chance first, and the
design's own figure (from new) after them. Once the items have ages, the design's
own answers are folded under the table, to that figure; press **Answers for the
design** to open them. For a mission of one phase it also
names each item's **Weakest part**: the one behind most of its failures, with
its share, and any part level with it (within one percentage point).

Where hours are missing, the row says so. **As today, 2 of 5 parts taken as new
(no age recorded)** has some of its hours and not others. **From new (no ages
recorded)** has none (no counter readings, nothing fitted), so its figure is
the design's, not its own. Both come after the items whose ages are all read.
Last is **All N together**: the product of the items' chances, taking the items
to fail independently of each other, naming any it counts with parts taken as
new. Each item's name opens its copy of the mission, where **Enter readings…**
takes the hours that are missing.

## Rename or delete

**Rename…** and **Delete…** are in a mission's menu. Deleting asks first; it
removes the mission and its own RBD, never the RBD it was copied from.
