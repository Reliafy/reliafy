---
title: "Record a failure, find its cause and check the fix worked"
task: "How do I report a failure at a position, investigate it, record the corrective action, verify it worked and close the loop?"
category: "Maintenance strategy"
prerequisites: "A position in your asset tree."
order: 26
# Reliafy Maintenance is operators-only for now: this guide is linked from the
# Explorer's History tab itself and stays out of the index until Maintenance opens.
hidden: true
---

A failure report records one thing that went wrong, at one position in your
asset tree, and follows it until it can't happen again. Engineers call the
whole loop FRACAS (failure reporting, analysis and corrective action system);
in Reliafy it's the **History** tab of the Explorer (**Field reports** on a
product's design), and the loop has
five stages:

1. **Reported** — what happened, where, when, who found it, and how bad it was.
2. **Investigating** — what was found, and the root cause (ask *why* until the
   answer is something you can change).
3. **Corrective action** — what will be done so it doesn't happen again, by
   whom and by when.
4. **Verifying** — did it work? Reliafy checks whether the failure has come
   back at that position since.
5. **Closed** — signed off. A report that wasn't a failure, or repeats another,
   is **rejected** instead. A removal that was tested and found to have nothing
   wrong ends as **No fault found**: it stays on record as a removal, but never
   counts as a failure.

Every change is kept with who made it and when, so the history is the record.

## See what has failed, here and below

Open **Assets → Explorer**, pick a position in the tree and choose
the **History** tab (on a narrow screen it may be under **⋯** at the end of
the tabs). The list shows every report at that position and
at everything inside it, open ones first, with the level each sits at under
the row you picked. Pick a higher row to see more of the tree; pick a location
to see the reports at the positions there; pick an item to see the failures it
was involved in.

The chips above the list narrow it to one stage, or show everything that has
ever been reported. Search finds a report by what happened, who found it, the
failure mode or the position. The tree marks each position with the number of
open reports at it and inside it, so a branch with trouble stands out.

## Report a failure

Right-click a position in the tree (on a phone, press its **⋯** button) and
choose **Add failure report…**, or choose it from the **⋯** menu at the top
right of the panel (on a location or an item it asks which position first).
Say what happened in a line, and add the detail if there is any. The
date is today unless you change it, and the person signed in is who found it.
The item fitted at the position is recorded with the report, so the report
still says what was there even if the item is replaced later. A position with
nothing fitted takes a report too: it's kept at the position, with no item.

On a product's page, **Report a failure** asks which built item (by serial)
and then where on it: the whole item, or any position inside it.

Choose the consequence in the same words RCM uses (safety, environmental,
operational, non-operational, or hidden), so a report can be compared with
what the RCM expected of that failure mode. Pick the failure mode from the
position's own list, from the modes analysed on the positions above it (an
FME(C)A on a pump set covers its coupling), or describe a new one.

A report counts in the position's life data straight away: the item fitted
then is counted as failed on the day the report gives, even before it's
replaced. When a work order later replaces it for the same failure, that ends
the same life, so the failure is never counted twice. A rejected report doesn't
count, and neither does one with no fault found: if the item came off for it,
that life ends as still working (censored). A report with no item isn't in
any item's life data. The report's facts say which item it counts against.

## Follow the loop

The report opens with its stage shown across the top. Each stage has a card
under the facts, and the card for the current stage is open.

- **Investigation** — write what was found, pick a root cause category and say
  the cause in a line. The *whys* are a short list: add one each time you ask
  why, up to seven.
- **Corrective actions** — add each action with its owner and due date. Pick
  the work order that carries it out, or use **Raise work order** on the action
  to open a corrective work order on the position, linked both ways (the work
  order names the report). A number kept in another system goes in the
  reference box. Mark an action **Done** when it is, or **Drop** it if it isn't
  needed after all. Where work management is turned off, everything here works
  the same (a corrective action can change the design or the maintenance plan),
  except that there are no work orders to pick or raise: keep a reference
  instead.
- **Verification** — say whether the action worked. Beside it Reliafy shows
  the repeat check: whether the same position has failed again since the
  action was done, and whether it was the same failure mode.
- **Close** — sign off with a note. A report can't be closed until it's
  verified and every corrective action is done or dropped (the Close card
  lists any still open). If the verification says the fix didn't work, add
  another action and verify again, or reject the report. Rejecting a report,
  or recording no fault found, doesn't need the actions finished.

- **No fault found** — when the removed item was tested and nothing was
  wrong, record what the test found and how it was tested.

A closed, rejected or no-fault-found report can be reopened at any stage; its sign-off stays in
the history. Photos can be added to a report as they can to a work order.

## Rank what fails most

On a position's **History** tab, switch **Reports · Ranking** to **Ranking**. It
counts every failure at that position and everything inside it (on a
product's design, on every item built from it) over the **last 12 months**,
or **All**, or your own **Dates**, and ranks them:

- **Group by** — **Position** (each position just below the one you opened; on
  a product, each unit built), **Part** (part number, else item class) or
  **Failure mode**.
- **Rank by** — **Failures** (the count), **Failure rate** (per 1,000
  operating hours), **Downtime** or **Cost**.

A failure is a failure report (not rejected) or a failure recorded in the
maintenance history (an item removed for a failure, found failed at an
inspection, or repaired for a failure mode). A logged failure within 14 days of
a report at the same position, with the same failure mode or none, is the same
failure and is counted once. **No fault found** is shown beside each row but is
never counted as a failure.

Each row gives its operating hours, its rate with a **90% two-sided range**
(exact Poisson), and how many failures it would have had at the pooled rate of
everything there, given its hours (**Expected**), and under each row the Poisson
test against that pooled rate: *"Poisson test against the pooled rate (this many
or more): p < 0.001"*. The p-value is the chance of seeing this many failures (or
this few) at the pooled rate by chance alone; with fewer than three failures (and
fewer than three expected) the test has little power, and the row says so. The
ranking never calls anything good or bad: you decide what the numbers mean.

Operating hours come from each position's duty (its operating plan), else the
recent rate of its hours readings, else running all the time (24 h a day); the
fold **How this is counted** says which. Downtime and cost are each failure's
figures from its failure mode (or its position's class), set on the RCM tab.

The Pareto chart shows the groups by the measure you ranked by, with the
cumulative share as a line. **Export CSV** saves the table; a row's **⋯ › Open
in › Failure reports** shows the reports behind it, and a position's name picks
it in the tree.

## What the list tells you over time

Reports at the same position with the same failure mode are the signal that a
maintenance decision needs another look: the RCM tab shows the decision for
each failure mode, and the failure reports show whether it is holding. Use the
**Rejected** chip to find reports that turned out to be duplicates, and the
**All** chip to see the whole history of a position before you change its
strategy.
