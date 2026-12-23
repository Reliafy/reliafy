---
title: "See what's due, open work orders and close them"
task: "How do I see the maintenance due soon, raise work orders, and record what was done when the work is finished?"
category: "Maintenance strategy"
prerequisites: "A position in your asset tree with some tasks on it (from its RCM decisions, or added by hand)."
order: 28
# Reliafy Maintenance is operators-only for now: this guide is linked from the
# Maintenance pages themselves and stays out of the index until Maintenance opens.
hidden: true
---

**Maintenance** opens on **Orders**, where the work is run. The RCM on your
asset tree says what should be done and how often; Orders shows what that means
in practice, and the work orders that carry it out. **Packages**, beside it,
lists the work packages: tasks done together on one visit.

The line above the tabs gives the answer first: how many work orders are open,
how many are late, and how much is due soon.

## Open work orders

The **Open** tab lists what's still to do. Anything overdue comes first, the
latest at the top, with how many days late it is. The rest follow by due date.
A work order from a package shows how many of its lines are answered so far.

Pick a location to see only the work there and in the places inside it, or a
kind to see only the work raised by tasks, by packages or added by hand. Type
in the search box to find one by its number, title or what it's on.

## What's due

**Due soon** lists every scheduled task coming due within the horizon you
pick in **Look ahead**: 7, 30 or 90 days in one click, or **Custom** for any
number of days or weeks up to 366 days. Your choice is remembered on this
device and used by Home's "Due and at risk" and the Assets list's Due column
too, and each says the horizon it's showing. Each task shows the task, what it's on (a position, an item or a location), when it's
due, and its work order if it has one. Tasks in a package are grouped under it;
the rest come last, under "Not in a package". A task on a position inside
another says what it sits in ("Pump 3 › Drive motor"), so like tasks can be
told apart. Choose a site in **In** (the same choice as the Open tab) to see
only the work there; the search finds tasks by their site's name too.

**Create N work orders** raises what's missing in one click, and says what it
will make: one work order for each package visit, and one for each task that
isn't in a package. With a site chosen, it raises only that site's work. To raise one package's visit and nothing else, use
**Raise this visit** on that package's row (or on the package's own page).

A task that was already overdue when it went into a package stays overdue,
from its own due date, until it's done: the package's next visit doesn't make
it on time. Its due date says "late before it was packaged".

## Open a work order

Use **New work order** at the top of the page for work nobody scheduled:
something broke, or someone noticed a problem. Choose the position, say in a
few words what needs doing, pick the type (corrective, preventive, inspection
or other) and, if you know it, when it's due. You can also open one from a
position's own page.

A spreadsheet of past work (one row per item per position, with when it was
fitted, removed or failed) goes in with **Import from a spreadsheet**. Every
row is checked first; if any row is wrong, nothing is imported.

## Close it: say what was done

On a work order, **Close it** asks what was done. It starts from the task the
work order came from:

- a check (an on-condition task, a failure-finding test, or a task that asks
  for a reading) starts at **Checked, nothing done**;
- a fixed-interval task starts at **Replaced it**;
- a corrective (breakdown) work order starts at nothing: choose what was done,
  and **Close work order** stays greyed out, saying what's missing, until you
  do;
- other work with no task starts at a replacement on a position, or a repair
  elsewhere.

Change it to what really happened: **Replaced it**, **Repaired it**,
**Inspected it** (with what you found: OK, degraded or found failed) or
**Other work**. Only a replacement asks for the new item and whether the old
one failed, and it ends the old item's time at the position. On a corrective
(breakdown) work order **Did it fail?** waits for your answer; on planned work
it starts at **No, a planned replacement**. A line under the action says
what closing will record: a failure (counted as failed in life fits) or a
planned replacement (counted as still running). Add another
action when you did more than one thing.

When what failed is inside the work order's position (the seal inside the pump
whose check this is), pick it under **On** for each action: the finding, the
failure mode and the replacement are then recorded on it, not on the pump.
**Inspected it** with **Found failed** records the item as failed some time
between its last good check and today, and life fits count it that way. If
nothing was replaced or repaired there on the same order, the closed work order
offers **Raise a corrective work order** on that position. A
serial typed for the new item is kept even with no name: the item is named
after the part or what it replaces. Values filled in under **Readings and
settings** are recorded when you close it. A point the task names (the
"Vibration" point for a vibration check) is listed first, and a counter value
lower than its last reading is flagged as you type it.

## When one job makes other work count again

Some jobs make smaller ones pointless for a while: after an engine overhaul on
1 April, the six-monthly inspection due on 23 June is better done on 1 October.
To set that up, open the overhaul on the Explorer's **Maintenance** tab and use
**Change…** under **Restarts**: list the tasks and packages it restarts, or
everything on the asset. It works only when the job was really done, not when
it's marked not done or finds a problem, unless you tick that too.

A task required by law (**Where it comes from** says law, regulation or
standard) keeps its dates until it's done: restarting everything leaves it out,
and any package it's in. You can still restart it by picking it by name, but
that doesn't record it as done.

A task can also restart when its item is replaced (**When the item is
replaced**, under How often). In a package, the task is then left off the visits
that come too soon.

Before you close a work order, the form shows what closing it moves:

- **This also did** lists the planned tasks at that position and inside it that
  aren't on the job. Tick any it did as well: they're recorded as done by it.
- **Closing this moves** gives each task and package that restarts, with its
  date before and after. When a task's limit falls between two visits, choose:
  its own job, wait for the later visit, or do it again on the earlier one. If
  you don't choose, it gets its own job, so it never passes its limit.
- An open job for something that restarts can be cancelled at the same time.

You can also use **Restart…** on a task, on a package (at the visit you pick) or
on everything at a position, from a day or a reading, with a reason. A restarted
task isn't recorded as done: its history says what restarted it.

## When a meter is replaced

A new hour meter starts low, but the machine's hours don't. On the counter's ⋯
menu, choose **Meter replaced…** and give the old meter's last reading and the
new one's first. An old meter at 9,000 h and a new one reading 3 h is 9,003 h of
use, and work due by hours goes on from there. From then on, enter readings as
the new meter shows them.

## Look back: closed work orders

The **Closed** tab holds every closed and cancelled work order, newest first,
with what was done on each. Search it by number, title, notes or what it was
on.

## Packages

**Packages** lists each work package with what it's on, its timing in words
("every Saturday"), its next visit (or its open visit, marked when late), how
many tasks it holds and whether it's active or paused. A paused package shows
its reason beside **Paused until …** and, with a return date, its first visit
once it's back ("21 Dec 2026, after the pause"). On the package's page the pause
shows from–until: visits inside it are skipped, and a package on set dates keeps
the dates after it. The top search finds a
package by its name. Open one to see its
tasks, its next visits and its recent work orders. Packages are made from the
tasks on the Explorer's **Maintenance** tab: select the tasks, then **Package…**
in their right-click menu. There each package shows as a row where its tasks
meet, with its next visit in the **Next due** column.

## When work management is turned off

A deployment can run Reliafy as reliability software only, with work
management turned off. Then the maintenance plan is **hypothetical**: its
tasks, intervals, packages and shutdowns are groupings and dates for the
forecasts and simulations, and nothing is raised, marked done or overdue.

- There's no **Orders** page, no work orders and no list of what's due:
  Maintenance opens on **Packages**, and the changes the records propose to
  the plan are listed there.
- A task's next date is shown as **Next planned**, not due.
- Each task has an optional **Last done** (its row's date, or the task's
  form): an input to the forecasts only. It records no work. Leave it blank and
  the forecasts count from the day the task was added, or from a new item
  fitted since. **Clear it** puts it back to blank.
- History still goes in as data: fit and remove items (saying how each ended),
  add past fitments, or import them. Failure reports work in full.
- Home shows the plan and its risk (changes proposed, critical spares short)
  instead of the work due.

Work orders recorded before it was turned off are kept, only hidden. Turned
back on, they show again.

## Dates follow your time zone

"Today", due dates and overdue are worked out in the workspace's time zone.
Until one is set, they follow UTC. When your device is somewhere else, the page
offers to use your device's time zone in one click, or you can choose one on
**Settings**.
