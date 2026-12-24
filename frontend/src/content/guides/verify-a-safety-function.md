---
title: "Verify a safety function (SIL / PFDavg)"
task: "How do I check that a safety instrumented function reaches its SIL?"
category: "Reliability block diagrams"
prerequisites: "The function's elements, their dangerous undetected failure rates (λDU) and proof-test intervals."
related_href: "/systems/rbds"
related_label: "Open the RBDs page"
order: 33
---

A safety instrumented function (SIF) is a loop that brings a process to a safe
state on demand: sensors that see the hazard, a logic solver that decides, and
a final element — usually a valve — that acts. For a low-demand function,
IEC 61511 (and IEC 61508 behind it) asks for its **average probability of
failure on demand, PFDavg**, and the **SIL** band that figure falls in.

Reliafy works it out from a block diagram of the function: each element's
dangerous undetected failures, the proof tests that find them, the voting
between redundant channels and their common cause.

## Start from the starter

On the RBDs or Strategy page, choose **Verify a safety function →
Open the starter**. It opens a diagram, unsaved, of the usual
shape:

- two pressure transmitters voting **1oo2** (either one can trip), in a
  common-cause group with β = 5%;
- a logic solver;
- a shutdown valve, the final element.

Each element fails dangerously undetected at a constant rate (λDU), is
proof-tested every 8,760 hours (yearly) and is repaired at once when a test
finds it failed. The diagram is a **Safety function**, with a target of SIL 2:
the switch in the diagram's settings (the toolbar button beside Undo) is on, and the chip beside it holds the
target. Calculate it as it is to see the results, then make it yours.
Until you **Save**, your edits stay in this browser tab, so a reload keeps
them; the note above the diagram says when they've been brought back.

![The starter: two transmitters in a common-cause group, a logic solver and a shutdown valve](/guides/img/sif-01-starter.png)

Each block's summary shows its λDU, *instant repair* and its proof-test interval
(⏱ 8,760 h); the transmitters also carry their common-cause chip, ⚭ β 5%.

To draw your own from nothing, choose **Make it a safety function (SIL)** on the
empty diagram. To turn an existing one into a safety function, switch on
**Safety function** in its settings (the toolbar button beside Undo). A safety function is a repairable diagram,
so the switch makes it one.

## Describe each element

Double-click a block to open it. To rename it in place, select it and press F2,
or right-click it and choose **Rename**.

- **Name** — the tag or description your report will use: every result calls
  the block by it.
- **Failure** — the dangerous undetected failures. It opens on **Type
  parameters**, with a box for the **Rate λDU**, read as your certificate gives
  it: *6e-7 per hour*, *0.6 per million hours* or *600 FIT*. **Mean** takes the mean time to a dangerous failure (1/λDU) instead, and
  **Saved model** a rate from your own records (see
  [below](#a-failure-rate-from-your-own-proof-tests)).
- **Proof test** — how often the element is tested, when its first test is (to
  stagger redundant channels' tests) and the test's coverage (below 100% when
  a test can't find every dangerous failure). A coverage outside 0 to 100%
  shows its reason under the field, and the check refuses the diagram, so it
  won't calculate until it's fixed. A rate of 0 or below is refused the same
  way, naming the block ("Failure rate must be above 0").

When every element is tested at the same shutdown, type the interval once:
**Show the maintenance plan** in the diagram's settings, then **Proof-test every
block, every** and **Set for every block**. A block's coverage is kept. With several
blocks selected, **Edit together** has a link to the plan too.

Redundant channels that belong to one common-cause group must be identical:
give them the same λDU, as a rate or as a **Mean** (a mean of
1,000,000 hours is λ = 1e-6 exactly). If a group's members differ, the check
(at the right of the toolbar) says so before you calculate.

Failures that are found at once by diagnostics aren't part of λDU. **Every
block repaired instantly** in the toolbar's ⋯ menu repairs every element as
soon as its failure is found, the usual assumption for a PFDavg.

## Voting and common cause

Two channels side by side, both feeding the next stage, are a **1oo2**: either
one is enough. For **2oo3** and other votes, add a **Voting node (MooN)** from
**+ Add block**: at least M of its N branches must work.

Redundant channels rarely fail independently. Select them (shift-click) and
choose **Common-cause group**, then give **β as a percentage** of each one's
dangerous failures that take out the whole group at once. IEC 61508-6 puts β
between about 1% and 10% for sensors and final elements, depending on the
defences (separation, diversity, testing). The common cause usually sets a
floor under a redundant pair's PFDavg.

## Read the results

Once the check shows **✓ Valid**, open the **Calculator** and calculate. A safety function's
results lead with:

- the **PFDavg** and the **SIL** band it falls in (low demand: SIL 1 below 0.1,
  SIL 2 below 0.01, SIL 3 below 0.001, SIL 4 below 0.0001), and whether it
  meets the target, with how much of the band's limit it uses;
- the **risk reduction factor** (RRF = 1 / PFDavg);
- the **hardware fault tolerance (HFT)**: how many dangerous failures each part
  can take and still trip, read from the diagram (1oo1 = 0, 1oo2 = 1,
  2oo3 = 1), and the function's own, the smallest of them. It is architecture
  only: rates and common cause don't enter it. The safe failure fraction and
  the spurious trip rate need each block's safe and detected failure rates,
  which blocks don't take yet, so they aren't shown;
- **PFD(t)**, which climbs between proof tests as hidden failures build up and
  drops at each test. Its average is the PFDavg;
- the **Peak PFD**: the highest PFD(t), reached just before a proof test, and
  the test it comes before.

Type a time into **PFD at t** (beside **Out to**) to read PFD(t) at that moment,
with the peak beside it. At a test's own time it reads just after the test.

The **Fault tree** tab's top event on a safety function is the same PFDavg:
the exact average over the test cycle, with the common-cause groups. It isn't
the product of the blocks' averages, which understates blocks tested together.

For the starter that's a **PFDavg of 0.004478: SIL 2, met**, at 45% of the SIL 2
limit of 0.01, a risk reduction factor of 223. The chart draws PFD(t) on a log
scale over the SIL bands, with the PFDavg dashed and the SIL limit dotted.

![The starter's results: PFDavg 0.004478, SIL 2 met, and PFD(t) over the SIL bands](/guides/img/sif-02-results.png)

Under **Details and simulation**, **Where the PFDavg comes from** lists each element's share:

- **Share of PFDavg** — the element's part of the PFDavg, with each
  common-cause group on a row of its own. The common cause's part is what the
  PFDavg would fall by if the shared cause never struck. The two channels of a
  1oo2 split the time they are down together half and half. These add up to
  100%.
- **Share of dangerous failures** — each element's share of the function's
  failures, with each common-cause group on a row of its own. These add up to
  100%.

The element at the top is where a shorter test interval, a better element or
more redundancy does the most good. In the starter it is the single shutdown
valve: **98%** of the PFDavg; the transmitters' common cause is about 1.5% and
each transmitter on its own a few hundredths of a percent.

**What to improve**, between the chart and **Details and simulation**, says the same as a ranked
list of changes, each moved 10% the way that helps, with each one's change in
the PFDavg (a minus is an improvement). In the starter the top two
are the valve's proof-test interval (8,760 → 7,884 hours) and its mean life; the
transmitters' common-cause β comes a distant third.

## Try a change: a second shutdown valve

Suppose the function has to reach SIL 3. The valve dominates, so give it a
partner:

1. On the **Builder** tab, select **Shutdown valve** and choose **+ Add block →
   New block beside it (in parallel)**. The new block is wired beside the valve, the
   pair merged through a junction: either valve closing is enough, a 1oo2.
2. The new block opens. Name it *Shutdown valve B*, type a failure rate λDU of
   **1e-6**, and under **Proof test**
   press **Edit in the plan**. That saves the block and opens the diagram's
   **Maintenance plan** on it: set its **Task** to **Proof test**, every
   **8,760** hours.
3. Calculate again: the PFDavg falls to **1.37e-4, SIL 3**.

That figure treats the two valves as independent, which two valves of one type
on one line rarely are. Select both valves (shift-click), choose
**Common-cause group** and give β = **8%**. Calculate again: the PFDavg rises to
**4.833e-4**, still SIL 3, but three and a half times the independent figure, and the valves'
common cause is now 71% of the function's dangerous failures. That's why a
redundant pair's β deserves as much care as its λDU.

![Two shutdown valves voting 1oo2 in a common-cause group](/guides/img/sif-03-two-valves.png)

<a id="a-failure-rate-from-your-own-proof-tests"></a>

## A failure rate from your own proof tests

A datasheet's rate is a claim about someone else's valves. Your proof-test records say how
yours do.

- **From a count.** Search for *failure rate*, or go to **Models › New model › Count failures in
  a running time**. Type how many were found failed and the time all of them stood between
  tests, added up: 30 level switches over 5 years is *150 years*. You get the rate with its exact 90% bounds.
- **From the records.** Fit the file to an **Exponential**: one row for each test, with the date of the
  test before it, its own date and what it found. The time from the two dates is offered as you upload.
- **The datasheet's rate, moved by your tests.** On the fit's **Model** step choose **With a prior**, then
  **Numbers I know**, **Exponential**, and type the datasheet's rate with its unit (*6e-7 per hour*). How far it's
  trusted is the choice above it.

A failure found at a test happened some time before it. Each of these counts that unit's
whole time to the test, so the rate is a little low when many are found failed, and hardly
at all when few are.

Save the model, then pick it in the block as a **Saved model**. To keep the design as it was, use
**Save as new…** first, change the copy, and choose **Compare with…** on the Calculator.

## What it doesn't check

The PFDavg is one requirement of a SIL. Reliafy doesn't check the
architectural constraints (hardware fault tolerance and safe failure fraction),
systematic capability or the demand rate, so confirm those against
IEC 61511 separately. With no proof tests at all, every failure counts as found
at once and the SIL is marked optimistic.

## Where to go next

The **Design** tab's **Maintenance and proof-test intervals** chooses the
proof-test intervals, staggered or together, that reach a target SIL at the
least cost. **Download as Python** in the toolbar's **⋯** menu exports the diagram as a
script that prints the same PFDavg and SIL.
