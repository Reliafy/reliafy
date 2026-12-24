---
title: "Cost a repairable system and choose its maintenance intervals"
task: "What does this system cost to own, how often should we service it, and which change saves the most?"
category: "Reliability block diagrams"
prerequisites: "A repairable diagram with life and repair models on its blocks, and rough costs: repairs, parts, a planned service, an hour of lost production."
related_href: "/systems/rbds"
related_label: "Open your RBDs"
order: 37
---

Availability says how often a system is down. Money says whether it matters.
A repairable diagram can carry the costs that go with each block (repairs,
parts, planned work, the price of a spare unit) and the cost of the whole
system being down. Reliafy then gives you:

- the running cost and the total cost of ownership, block by block;
- the service and proof-test intervals that cost least, chosen together;
- the change that saves the most, under **What to improve**.

This guide uses a sawmill: a log loader, two saws in parallel and a drying
kiln. The saws wear out and are replaced every 1,500 hours.
Lost production costs 2,000 an hour. Costs are in whatever currency you use.

## 1. Plan the maintenance and put the costs on the blocks

On a repairable diagram, open the diagram's settings in the toolbar and switch on
**Show the maintenance plan**. A table opens under the diagram, the diagram still in
view, with a row for every block. This is the one place a block's planned work
is set. It opens on every block; with blocks selected on the canvas, **Show only
them** narrows it to their rows and **Show all** brings the rest back. Changes apply as you type, and the diagram saves them by itself (unless you turned autosave off).

![The maintenance plan: how much of the time each block runs, its task, interval, time off-line, cost and group](/guides/img/costs-00-plan.png)

Each row has:

- **Runs**: the share of the time the block runs ("Runs 25% of the time"), as a
  percentage. Blank means
  it runs all the time, so a task counted in running hours is the same number of
  calendar hours. Set it when the block's life was measured in running
  hours: a pump that runs 25% of the time lasts four times as long in calendar
  time, and the diagram takes that into account. Leave it blank when the life
  came from calendar dates.
- **Task**: **Run to failure**, **Replace at age** (replaced when it reaches
  this age since it was last replaced; a failure restarts the clock, as the
  work orders count it), **Replace at fixed times** (at every multiple of the
  interval, whatever its age: a package on fixed dates), **Inspect on condition** (inspected, and replaced when the
  chance of failing before the next inspection is too high) or **Proof test**
  (its failures stay hidden until a test finds them).
- **Every**: how often, and what it counts. Pick **running** hours beside the
  number for a task counted in hours of use, such as a replacement every 500
  running hours or a proof test every 2,000. It's kept as you typed it and put
  on the calendar through **Runs**; the row shows the calendar time it comes to
  ("= 2,000 h on the calendar at Runs 25%"). A proof test's first test and full
  test, and early renewal at a group stop, count in the same unit. Switching
  the unit converts the numbers, so the schedule stays the same.
- **Takes**: how long the task takes the block off-line. Blank means no
  downtime.
- **Cost**: per task. A range such as **300–700** is drawn afresh each time.
- **Restores**: what the task leaves the block as. Today every replacement
  leaves it **As new**.
- **Group**: blocks in the same maintenance group share a set-up cost
  (scaffolding, a crane, a shutdown) each time the group stops.
- **Crew priority**, when the repair crews are limited: higher is served first.
- **More**: the task's own settings, such as the threshold for replacement on
  condition, early renewal at a group stop, or a proof test's first test and
  coverage.

A row with something missing says what to set.

Double-click a block for its **Costs**: **Repair cost** and **Parts cost** per
failure, **Block downtime** (a cost while this block is down, even if the
system is up) and the **Purchase price**. A per-failure cost can be a
**range**. The dialog's **Maintenance** section sums up the block's plan, and
**Edit in the plan** saves the block and opens the plan on it.

![A saw's costs, with its maintenance summed up](/guides/img/costs-01-block.png)

## 2. Price the downtime

In the **⋯** menu at the right of the diagram's toolbar (not the one beside the
page's title), choose **Costs…**. Set the **System downtime cost** per unit of
time the whole system is down, the **Ownership horizon**, and an optional **Discount rate** (% a year, which needs the diagram in hours,
days, weeks, months or years).

![Diagram costs: 2,000 an hour of downtime, owned for 87,600 hours, at 7% a year](/guides/img/costs-02-diagram.png)

Two more settings in **Costs…** price the bad year, not just the average:

- **Downtime threshold**: a limit on the system's downtime per window, in the
  diagram's unit (24 hours, say).
- **Availability contract**: a **Target availability** (%) over each
  **Contract period** (blank uses the Calculator's window), a **Penalty per
  point short** for every percentage point under it, and optionally a **Bonus
  per point over** and a **Cap per period**.

**Crews and groups…** in the same menu sets how many **Repair crews** work at
once (blank is unlimited) and each maintenance group's **Set-up cost per
stop**. With fewer crews than jobs, a failed block waits for a crew. That is
realistic, but for most non-repairable models it means the figures are simulated
rather than exact.

## 3. Read the cost of ownership

Validate, open the **Calculator** tab and press **Calculate**. The costs are
under **Details and simulation**, in **Cost of ownership**.

![Cost of ownership: the running cost, the total over 10 years, and each block's share](/guides/img/costs-03-ownership.png)

For the sawmill:

- The **Running cost** is **7.99 an hour**. It's tagged *numerical*: the saws' replacement at
  an age is worked out by numerical integration, not simulated.
- Over 87,600 hours (10 years) at 7% a year, the **Total cost** is
  **620,989** from new, including the **Purchase** of 110,000. The table
  under it gives the total at the long-run rate for 5, 10 and 20 years and for ever.
- The bars split the running cost: lost production 43%, parts 27%,
  scheduled replacement 23% and repairs 7.4%.
- The block table shows the trap. The saws make up 44% of the blocks' cost each
  but only 2% of the downtime. The kiln is 82% of the downtime but only
  8.7% of the blocks' cost. The block that stops the plant isn't the one that costs
  the money.

**Planned vs unplanned** above it splits the unavailability and the running
cost. Here 99% of the downtime comes from failures. Of the 7.99 an hour,
1.89 is planned (the saws' replacements and the lost production while they
happen) and 6.10 is unplanned (repairs, parts and the lost production from
failures). The system's downtime counts as unplanned when it would still be
down with every block in planned work counted as up, and as planned
otherwise; lost production is shared out in the same proportions. Where the
long-run answer isn't exact, the shares come from a simulation of the window
and are applied to the run's unavailability. Each share of the downtime shows
its time a year beside it (the share of a year, in the long run) when the
diagram's unit is a time, such as hours: it can differ from the Calculator's
first-year downtime, which counts the early years from new. The chance of no
stoppage has no exact value with scheduled maintenance, so only a simulation
gives that one; the split is exact where its tag says so.

**What the plan buys** compares the diagram with the same one run to
failure. The saws' replacements avoid about **4.7 failures a year**. System
failures drop from 0.73 to 0.69 a year, and the running cost from 8.22 to
7.99 an hour. These are long-run figures, calculated rather than simulated. Where a diagram has none
(limited crews with planned work, imperfect repair), it says so instead.

**Downtime risk** comes with every simulation. It reads each simulated
window's downtime, planned and unplanned:

- **Downtime per window, median**, with its 90% band (the 5th to 95th
  percentile of the simulated windows), and the **mean**.
- **Downtime in the worst 1 year in 10** (**window** when the window isn't a
  year): the 90th percentile of the simulated windows. This is the bad year, not
  the precision of the average availability.
- **Downtime cost per window, mean**, at the system downtime cost, with its
  band, once a system downtime cost is set under Costs….
- **Chance of more than** the threshold **down**, with its 90% one-sided upper
  bound, once a downtime threshold is set.

For one pump that fails on average every 1,000 hours and isn't repaired within a
100-hour window, a threshold of 10 hours gives a chance of about 8.6% (the
pump failing in the first 90 hours: 1 − e^−0.09), and the band runs from 0 to
about 49 hours.

**Availability against** the target, above the details, prices the contract on
each simulated period, from the same start as the window: the **Chance a period
meets** the target (with
its 90% one-sided lower bound), the **Chance a period falls below** it (with
its 90% one-sided upper bound), the **Expected penalty per period** (and its
95th percentile) when a penalty is set, the **Expected bonus per period** when there is one, and the
**Availability per period** with its 90% band, with the periods drawn either
side of the target. When the blocks have capacities, the chances come twice: **by
output** (the share of the demand, or of the full output, delivered) and **by hours**
(any output counts as up). The penalty goes by hours. A period of 28 to 31 days is called a month. A point is one percentage point
of availability; part points pay in proportion, and the cap limits each period.
For the same pump with a 95% target over 100 hours at 1,000 a point short, the
chance of meeting it is about 91% (e^−0.095) and the expected penalty about
4,370 a period. Nothing here is discounted.

The penalty is optional: a **Target availability** alone checks a guarantee. See
[check an availability guarantee](/guides/availability-guarantee).

## 4. Choose the intervals

The **Design** tab's **Maintenance and proof-test intervals** chooses every
block's interval together. A block whose failure stops the system is worth
servicing sooner than one with a standby beside it, and doing them together
gets that right.

1. Under **Blocks to choose for**, tick the blocks whose intervals may move.
   The rest keep theirs.
2. **Choose for**: **Lowest cost**, **Lowest cost, availability at least**,
   or **Most available within a cost rate**. A safety function adds the
   PFDavg and SIL targets.
3. For proof tests, list the **Intervals to choose from** (blank uses a
   monthly to four-yearly calendar), and tick **Stagger the tests** to test
   redundant channels at different times.
4. Press **Choose intervals**.

![The chosen replacement ages: 1,823 hours instead of 1,500](/guides/img/costs-04-intervals.png)

For the saws, the cheapest age is **1,823 hours** rather than 1,500. The
running cost falls from 7.99 to 7.92 an hour, and the availability barely
moves. When the chosen intervals match the ones drawn, the result reads
"Chosen intervals: as drawn" with the running cost.

Each interval comes back in its task's own unit: a proof test counted in
running hours gets its best interval in running hours ("every 2,000 running
hours"), and blank **Intervals to choose from** uses the monthly to
four-yearly calendar at the block's **Runs** share. **What to improve** reads
those intervals in running hours too.

**Apply to diagram** writes the intervals on the blocks without saving, and
autosave waits. Review them, then press **Save** (or **Save as new…** to keep them
as a copy). With fewer crews than jobs, the intervals are chosen as if no
repair waits; **Simulate with your 2 crews** (or however many) then checks the plan
with the waiting included (a full run is Pro, a quick estimate is free). The same tab also finds
the [cheapest number of copies](/guides/rbd-targets-and-design) to own.

## 5. Find what to improve

**What to improve**, under the availability on the Calculator tab, moves
each lever one step the way that helps: a block's mean life, its repair
time, the spread of either, its maintenance interval, one more crew. It
then ranks them by what that step gains.

![What to improve, ranked by the running cost saved](/guides/img/costs-05-improve.png)

- **Step** sets how far each lever moves: 10%, 25% or 50%.
- **Measured over**: the **Long run**, or the Calculator's **Out to** horizon from new.
- **Rank by**: **Availability**, or **Cost** (the running cost saved per
  unit of time) once the diagram has costs.
- **Add costs to change…** lets you say what each change would cost you,
  and **Order** by **Benefit per cost**.
- **Set limits…** says how far a lever can go: a repair time that can't fall
  below 4 hours, say.

Ranked by cost, a 10% longer life for both saws together saves most: 0.292
an hour. It saves money in parts but gains almost no availability. A 10% longer
life for the kiln is close behind, at 0.29, then a shorter repair for it. A
longer life for one saw alone saves half as much as for the pair.

The other tabs ask other questions of the same diagram. **Over time** shows
which blocks matter most, and when. **Shares** shows where an all-round
improvement would pay off. **Pairs** finds blocks worth improving together.
**Right now** shows what is moving availability today. **Uncertainty**
shows whose uncertain inputs widen the answer most.

## How sure are the numbers?

Most figures here are long-run values, calculated rather than simulated, and
the page says which (exact, numerical or simulated). Two tools add the spread:

- **Run simulation**, under **Details and simulation**, gives the range of outcomes: the chance
  of no outage, percentiles and a confidence band. Runs are kept under **Run
  history**. See [model system availability](/guides/repairable-availability).
- **Compare with…**, under the answer, puts this diagram against a saved
  copy with one change (a faster repair, a spare unit). Where both allow
  it, the difference is exact; otherwise both are simulated with the same
  random numbers, so the interval measures the change itself. It compares
  over the window you calculated (1 year, say). Where the blocks have
  capacities it starts with what each design delivers: its production
  availability, the average output, and, with a guarantee set, the chance a
  period's output falls below it.

For a non-repairable diagram, the **Confidence band** on the Calculator
carries the fitted blocks' uncertainty through to the system: see
[B-lives and confidence bounds](/guides/b-lives-and-confidence-bounds).

## How it works

The running cost is a long-run rate. Each block's cost per unit of time is
its cost per event (a repair, a part, a planned replacement) times how
often that event happens in the long run. The lost-production cost is the
system downtime cost times the system's unavailability. The total cost of
ownership is the purchase prices plus the running cost over the horizon.
With a discount rate, the purchases count at the start and the running
costs are discounted continuously, so it is a present value. A diagram with
no exact long-run cost rate (cold standby with limited crews, say) is
discounted the same way at its simulated running cost, and says so. "From new"
uses the expected costs year by year, since a new system fails less (or
more) than in the long run.

## Where to go next

- [Set a system target and design to meet it](/guides/rbd-targets-and-design)
  for targets per block and the cheapest design.
- [Find the optimal replacement interval](/guides/optimal-replacement-interval)
  for one component on its own.
- [Verify a safety function](/guides/verify-a-safety-function) for proof
  tests and the PFDavg.
