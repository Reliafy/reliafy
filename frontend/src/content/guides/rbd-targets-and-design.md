---
title: "Set a system target and design to meet it"
task: "There's a target for the whole system: what does each block need, and where should the redundancy go?"
category: "Reliability block diagrams"
prerequisites: "A diagram whose blocks all have non-repairable models (and, for a repairable one, repair times)."
related_href: "/systems/rbds"
related_label: "Open your RBDs"
order: 34
---

A requirement is usually written for the whole system: "97% reliable over a
2,000-hour season", or "99.9% available". The diagram tells you whether the
design meets it. Two tabs then tell you how to close the gap:

- **Targets** splits the system target into a target for each block. It
  answers "what must each part achieve?", which is what you hand to a
  supplier or a maintenance team.
- **Design** changes the structure instead. It works out how many copies of
  each block to fit: the most reliable design for a budget, or the cheapest
  one that reaches the target.

Both are exact and work on the diagram as it stands, saved or not. This
guide uses a greenhouse's ventilation: a power supply, a pair of extract fans
(either one is enough) and the motor that opens the louvres, in series.

## Give each block a target (Targets tab)

Open the diagram from **Modelling → System models → RBDs** and choose the **Targets** tab. Enter the
**Target reliability** (a percentage, e.g. 97) and the **Mission time**, pick a **Method** and
press **Allocate**.

![The Targets tab: a 97% target at 2,000 hours, and what each block needs](/guides/img/targets-01-allocate.png)

For the greenhouse, a 97% target at 2,000 hours needs all three blocks to
improve. The system is at 89.8% today. The power supply has to go from 94.2% to
98.6%, the louvre motor from 97.3% to 99.15% and the pair of fans from 98.0% to
99.32%. Meet those and the system meets 97.0%.

The method decides how the improvement is shared out. **How the methods
compare** under the form explains each one; in short:

- **Cost-based** (the default) finds the cheapest way to the target. Making
  a block better costs more the closer it gets to perfect, and more again
  for a block that is hard to improve. It ranks the effort; it doesn't use
  your prices.
- **Improvement** cuts every block's chance of failing by the same factor.
  It suits an existing design you want to lift evenly.
- **Minimum effort** raises only the weakest blocks, to one common level. It
  works on series systems only.
- **Simple (weighted)** starts from the diagram alone, before you have block
  data. A weight makes a block take more or less of the change.
- **Equal** gives every block the same reliability: a quick first budget. Fix
  a block at what it is, and the rest share what's left equally.

**Equal** and **Simple (weighted)** need no life on any block and no mission
time, so you can split a target as soon as the diagram is drawn. With a
mission time, each target is also given as a mean life at a constant failure
rate: 98.5% over 2,000 hours is a mean life of about 132,000 hours, a figure a
supplier can quote against.

**Settings for each block** lets you tick a block you can't change as **Fixed**
(one that's already ordered, say), give it a **Weight** (blank counts as 1), cap how good
it can get (**Best (%)**) or say how easily it improves (**Feasibility**, 0 to
0.99). Which columns appear depends on the method. Under **Equal** only the
block you fix needs a figure of its own, so the rest can still be blank.

If the target can't be reached that way, the answer says so, gives the
range the system can reach and names the blocks you fixed (and what at),
limited or gave a weight of 0. Where the highest can be reached, a link tries
it; another goes to the **Design** tab, where a copy of a block may do it.

The answer is drawn on the diagram as well, each block with what it needs.
The figures go together: the target is met when every block meets its own. They
are rounded to the side that meets it, a reliability or mean life up and a repair
time down, so a block that just meets the figure shown is good enough.
**CSV** by the table saves it as a file, to send a supplier, with the target,
the mission time and the method beside each block. The target, the
method and what you typed for each block are saved with the diagram, as are
the prices and limits on the **Design** tab.

### A repairable diagram: availability targets

On a repairable diagram the target is an **availability**, and there is no
mission time. The **Availability** method gives each block the availability
it needs, and then the two ways to get there: a longer **Mean life** at
today's repair time, or a shorter **Repair time** at today's mean life. Any
pair in the same ratio works too. **Mean life and repair time** instead
finds the cheapest pair of the two for each block; **Change** lets you move
only one of them.

![Availability targets: the mean life or repair time each block needs](/guides/img/targets-02-availability.png)

The repairable example is a sawmill: a log loader, two saws side by side (either
one keeps the mill going) and a drying kiln. A 99.9% target needs two blocks to
improve. The kiln needs 99.929%: a mean life of 78,300 hours instead of 40,000, or a
repair time of 28.6 hours instead of 56. The saws are marked **keeps its
own**: blocks with scheduled maintenance, proof tests, standby, instant
repair or a common-cause group keep their figures, because a single mean
life and repair time can't describe them.

## Add redundancy where it pays (Design tab)

Targets assumes the structure stays as drawn. Often the cheaper answer is a
second unit. On a non-repairable diagram the **Design** tab works this out.

1. Set the **Mission time**. A diagram whose blocks are all one-shot has none
   to set.
2. Choose a **Goal**: **Most reliable within a budget** (and the **Total
   cost of the design**: the blocks as drawn plus any copies, so to spend
   $120,000 more on a design that costs $265,000 now, enter 385,000; the
   field shows both), or **Cheapest to reach a target** (and a **Target reliability**,
   such as 97%).
3. In the table, give each block its **Unit cost**, the **Max copies** to
   consider and how many copies **Must work** (2 for a 2-out-of-3).
   **Redundancy** chooses **Active** copies, **Cold standby** (with the
   chance a spare starts when called, as on a standby block) or **Best of both**. Untick a block to
   leave it as drawn. Tick **Weight** or **Volume** to add those limits.
4. Press **Find design**.

![The cheapest design reaching 97% at 2,000 hours, and the cost–reliability trade-off](/guides/img/targets-03-design.png)

With unit costs of 250 for the power supply, 900 for a fan and 400 for the
louvre motor, the cheapest design that reaches 97% adds a second power supply
and a second louvre motor. Reliability at 2,000 hours goes from 0.8980 to
0.9759, and the cost from 2,450 to 3,100. The pair of fans is good enough as it
is.

The **Cost–reliability trade-off** chart shows the most reliable design for
every cost. The diamond is the design as drawn, and a hollow point falls short
of the target. Click any point to inspect
that design instead. It is often worth paying a little more for a big step
up, or saving a lot for a small step down.

**+ type** adds an alternative model for a block, such as a dearer but
longer-lived fan. With **Mix types within a block** ticked, a block's
copies can be of different types.

Press **Apply to diagram** to draw the design on the canvas. Review it on the
Builder tab; nothing is saved yet, and autosave waits. **Save** keeps the design
in this diagram; **Save as new…** (in the ⋯ menu) keeps it as a copy and leaves
this diagram as it was, so you can keep rev A and rev B side by side. **Undo**
(`Ctrl+Z`) takes it back. The Design tab keeps what you typed while the diagram
is open.

Only single components and parallel blocks of identical units can be given
copies. The tab lists any other blocks (standby, k-out-of-n, sub-systems)
as staying as drawn, and says when the cost leaves them out. A target can be out
of reach because of one of them: the answer names it and what it holds the system to.

### A repairable diagram: the cheapest design to own

On a repairable diagram, more copies cost more to buy but save downtime.
The Design tab weighs the two over the time you own the system. It needs a
**Purchase price** on at least one block (double-click it → **Costs**) and
the **System downtime cost** (the diagram toolbar's **⋯** → **Costs…**). Set the **Ownership
horizon**, an optional **Minimum availability** and **Discount rate**, and
press **Find the cheapest design**. This part is in Pro.

![The cheapest design to own over 10 years, at 7% a year](/guides/img/targets-04-cheapest.png)

For the sawmill, owned for 87,600 hours (10 years) at 7% a year, a second
kiln pays for itself. It costs 60,000 more to buy, but it lifts the
availability from 99.83% to 99.97% and cuts the total cost of ownership from
618,534 to 526,339. The table under it repeats the choice for other
horizons: here the answer is the same from 5 years to for ever.

**Trains** copy a whole chain at once, such as a pump with its valve and
motor. Each copy is another path into the node the chain feeds. The costs
behind these figures are in
[costs, intervals and what to improve](/guides/rbd-costs-and-intervals).

## How it works

The block targets come from the diagram's structure. The system's
reliability is a function of its blocks' reliabilities, and each method is a
different rule for choosing block values that give the target. Cost-based
allocation minimises a total cost of improvement, where improving block
*i* from *R*ᵢ towards its best costs more and more as it gets close. The
design search scores every combination of copies exactly, up to the
maximum you set. When there are too many combinations it uses a fast greedy
search and says so.

## Where to go next

- [Build a reliability block diagram](/guides/build-an-rbd) covers the
  diagram itself.
- [Model system availability](/guides/repairable-availability) explains the
  availability figures behind the repairable targets.
- [Costs, intervals and what to improve](/guides/rbd-costs-and-intervals)
  prices the downtime and chooses maintenance intervals on the same tab.
