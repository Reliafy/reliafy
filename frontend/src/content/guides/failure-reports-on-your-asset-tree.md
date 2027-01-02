---
title: "Record a failure, find its cause and check the fix worked"
task: "How do I report a failure at a position, investigate it, record the corrective action, verify it worked and close the loop?"
category: "Maintenance strategy"
prerequisites: "A position in your asset tree (the first section says how to add one)."
order: 26
---

A failure report records one thing that went wrong, at one position in your
asset tree, and follows it until it can't happen again. Engineers call the
whole loop FRACAS (failure reporting, analysis and corrective action system);
in Reliafy it's the **History** tab of the Explorer, and the loop has five
stages:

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

## Start with a position

A report sits at a position: a slot in your asset tree that something fills,
such as "Supply fan" or the motor inside it.

1. Open **Assets** and choose **New asset**. Give it the name of the site
   (for example "North Road greenhouses").
2. Add a position at it (for example "Greenhouse 2 fan"), and positions inside that
   one with **New position inside** from its row's menu (right-click, or its
   **⋯**).
3. To record what's fitted, pick the position and choose **Fit an item…** on
   its **Summary**: the item's name, its serial number and the date it went in.

On the Free plan your own tree holds 5 lines (places, positions and items
together) and 5 failure reports; Pro has no limit. In a team's workspace the
team's plan applies.

## See what has failed, here and below

Open **Assets → Explorer**, pick a position in the tree and choose
the **History** tab (on a narrow screen it may be under **⋯** at the end of
the tabs). The list shows every report at that position and
at everything inside it, open ones first, with the level each sits at under
the row you picked. Pick a higher row to see more of the tree; pick a location
to see the reports at the positions there; pick an item to see the failures it
was involved in.

The chips above the list narrow it to one of the stages reports are at, or show
everything that has ever been reported. Search finds a report by what happened, who
found it, the failure mode or the position.

## Report a failure

Right-click a position in the tree (on a phone, press its **⋯** button) and
choose **New failure report…**, or choose it from the **⋯** menu at the top
right of the panel (on a location or an item it asks which position first).
Say what happened in a line, and add the detail if there is any. The
date is today unless you change it, and the person signed in is who found it.
**Which part** starts on the position you picked and lists what's inside it, so a fault
found at the fan can be put on its belt. If a report is already open there, on what
it's in or inside it, the form names it with a link. Tick **The same failure as…** and what
you write goes on that report as a note, under your name.
The item fitted at the position is recorded with the report, so the report
still says what was there even if the item is replaced later. A position with
nothing fitted takes a report too: it's kept at the position, with no item.

Choose the consequence in the same words RCM uses (safety, environmental,
operational, non-operational, or hidden), so a report can be compared with
what the RCM expected of that failure mode. Pick the failure mode from the
position's own list, from the modes analysed on the positions above it, or
describe a new one. **Give it to** hands it on as it's filed, with what you're asking;
left blank, nobody has it yet. A report made at the wrong position moves with its
history: **Edit…** has **Move it to another position…**.

Something noticed that may not be a failure (a smell, a flickering lamp, a gauge that sticks)
can be reported too: choose **Something to look at**. It takes the same path,
but isn't counted as a failure anywhere until somebody presses **It was a
failure** on it. If it turns out to be nothing, close it with a note.

A report counts in the position's life data straight away: the item fitted
then is counted as failed on the day the report gives, even before it's
replaced. When it's later replaced for the same failure, that ends the same
life, so the failure is never counted twice. A rejected report doesn't
count, and neither does one with no fault found: if the item came off for it,
that life ends as still working (censored). A report with no item isn't in
any item's life data. The report's facts say which item it counts against.

## Pass it to the next person

One person finds a failure, another looks into it, and somebody else signs it
off. **Give to…** hands the report to the next of them: who has it, what you're
asking and by when. In a team's workspace you pick from its members, and the
report goes to the top of that person's **Home**, under **Waiting for you**, with
your question; so do the actions they own. Reliafy doesn't send an email, so tell
anyone who isn't in the workspace yourself. The report says who has it now and
what they're asked; **Give to…** again opens on that, to put it right. Once they
have recorded the investigation or the check, and have no action of their own
open, it says that in place of the day you gave: the report stays with them until
someone passes it on. Home's *What changed* lists every report that changed and
who changed it.

**Notes and questions** keeps what people wrote and what each was asked, dated and
under the writer's name; nobody edits anyone else's. In **Investigation**,
**Attach an analysis…** keeps the model, comparison or data
behind the cause with the report: find it by name, or paste its address (a
comparison open on your screen: copy the address from your browser). It opens
for everyone in the workspace.

A report filed on the wrong part is moved from its **⋯** menu, **Move to another
position…**.

## Follow the loop

The report opens with who has it and what they're asked, then where it stands: the
five stages in a row, each with who did it and when, or what's still to come and what's
past its date. Press one to open its part below. What happened is next, then one card with
the notes, the investigation, the actions, the verification, the finish and the history;
the part for the current stage is open. The stage moves on as the work is recorded, or
pick it yourself from the drop-down beside **Give to…**.

- **Asset stopped** — when it stopped and when it ran again, or just how many
  hours. A work order that carries out one of the corrective actions shows the
  same record, so it's said once.
- **Investigation** — write what was found, pick a root cause category and say
  the cause in a line. The *whys* are a short list: add one each time you ask
  why, up to seven.
- **Corrective actions** — add each action with its owner and due date. A
  number or link kept in another system (the job that carries it out, say)
  goes in the reference box. **Done…** asks for the day the work was done (often
  not today: repeat failures are counted from it) and what was done; **Drop it**,
  in the action's **⋯**, is for one that isn't needed any more: say why, and it
  stays on the report as dropped.
- **Verification** — first say what will show it worked: how long it must run
  without failing again, the day that's counted from, and when to look. Reliafy
  shows the repeat check beside it: whether the same position has failed again
  since, whether it was the same failure mode, and how many days it has run. Then
  record what you found. **Too early to say** is an answer too; **Check again**
  adds a later check and keeps the earlier one with its own name and date.
- **Finish** — a table of who did what and when, so the person signing can see
  it's all there, then their note. It says whose name the sign-off will carry,
  and what of it they did themselves. A report can't be closed until a check
  says the fix worked and every corrective action is done or dropped. The card
  lists what's still open, and **Too early to say** leaves the check on that
  list. To close it without a check that worked (the pump is being scrapped,
  say), write why: the reason stays on the report.

The Finish card has three ends. Choose the one that's true:

- **Close it** — it failed, and it's dealt with.
- **No fault found** — an item was taken off and tested, and nothing was wrong
  with it. Record what the test found and how it was tested. It counts as a
  removal, never as a failure.
- **Reject it** — it shouldn't be a report: nothing failed and nothing came
  off, or it repeats another report. Say why, and name the other one.

The last two don't need the actions finished.

A closed, rejected or no-fault-found report can be reopened at any stage (**Reopen
at…**, where its stage was); its sign-off stays in
the history.

To hand a report to somebody with no account here (an auditor, a supplier), choose
**Print or save as PDF…** from its **⋯** menu: one document with what failed, who
did what and when, the investigation, the actions, the checks and every change. Untick
**Notes and every change** at the top to leave out what people wrote to each other.

## Change the maintenance plan from a report

The fix is often not a job but a change to the plan. Under **Corrective
actions**, **Propose a change…** offers three: how often a task is done, a new
task, or a new decision for the failure mode (the last two need the report's
failure mode). The proposal is a corrective action like any other, with an
owner and a date, and nothing in the plan changes yet.

**Make the change…** does it. If it touches a work package or an open work
order, Reliafy says how first. The report then says who made the change and
when, how often the task is done now, and whether it's been done since.

## Rank what fails most

On a position's **History** tab, switch **Reports · Ranking · Downtime** to **Ranking**. It
counts every failure at that position and everything inside it over the
**last 12 months**,
or **All**, or your own **Dates**, and ranks them:

- **Group by** — **Position** (each position just below the one you opened),
  **Part** (part number, else item class) or
  **Failure mode**.
- **Rank by** — **Failures** (the count), **Failure rate** (per 1,000
  operating hours), **Downtime** or **Cost**.

A failure is a failure report (not rejected) or a failure recorded in the
position's history: an item found failed or removed for a failure, or a repair that
names its failure mode. It lasts from when it's found until it's repaired or taken
off. So what one work order found and repaired is one failure, and so is what a later
one repaired. What fails after a repair is another, and two failure modes are two. One
within 14 days of a report at the same position, with the same failure mode or none,
is the same failure and is counted once. **No fault found** is shown beside each row but is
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
figures from its failure mode (or its position's class), where they're set: the
stops you record are under **Downtime**, beside Ranking.

For a year's figures, pick **All** on the **Reports** list, set **Since** and
**Until**, and press **Export CSV**: every report in those dates with its stage,
whether it counts as a failure, who has it, its open actions, and how many days it
took to sign off or has been open; then the failures nobody reported.

The Pareto chart shows the groups by the measure you ranked by, with the
cumulative share as a line. **Export CSV** saves the table; a row's **⋯ › Open
in › Failure reports** shows the reports behind it, and a position's name picks
it in the tree.

## What the list tells you over time

Reports at the same position with the same failure mode are the signal that
the way it's looked after needs another look: the failure reports show whether
a fix is holding. Use the **Rejected** chip to find reports that turned out to be duplicates, and the
**All** chip to see the whole history of a position before you change its
strategy. Once some are closed, the line above the list says how long they took
from report to sign-off.

Under the list, **Failed, with no report** shows the failures in the history that
nobody reported (an item removed for a failure, say). **Report it…** opens the form
with what the history says already: the item that failed, the day, how it failed and who
recorded it.
