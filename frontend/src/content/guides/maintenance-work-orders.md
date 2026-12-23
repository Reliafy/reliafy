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

## Defer or skip a visit

A visit is the next time a task, or a package, is due. **Defer…** and **Skip…**
are on the work order, on the package's page beside its next visits, and on the
task in the Explorer, whether or not its work order is raised yet. Both ask why.

- **Defer** gives this one a later date, before the next one is due. The work
  order moves with it, and lists, Home and counts go by the new date. The
  original date is always kept, with every deferral, who made it and when, and
  the record says whether the work was done inside its original window. A task
  that goes by use can move to a later reading.
- **Skip** means this one isn't held. It counts as missed, its work order is
  cancelled, and the next one is the next in the pattern. One that has been
  started can't be skipped: close it with what was done.

Neither moves the plan's dates: every Saturday, or a task or package whose next
one counts from **The plan's dates**, keeps the ones after it.
If a law, a regulation or a standard requires the task, the dialog says so, and
you tick that you've checked it may be deferred or skipped. **Undo** takes the
last one back.

A package's visit that has passed stays due until it's done, skipped or
deferred, and those that pass after it wait with it on one work order. **Skip…**
skips the first; tick **Skip the 3 since as well** to skip them all.

**Edit work order…** shows a planned visit's date with **Defer…** beside it, so a
later date always keeps the original one and says why. Other work, like a repair,
has a plain due date to change.

## Notice, working days and holidays

A task's or a package's work order is raised **14 days** before it's due. For
more or less notice, use **Change…** beside its next visit.

Set the days you work, and your holidays, on **Settings** (or on the team's
page). A place can have its own, on its page. A visit that falls on another day
then stays on its day, or moves to the working day before or after: with New
Year's Day set as a holiday, one due Friday 1 Jan 2027 moves to Monday 4 Jan.
Moving isn't late, and it doesn't move the plan's dates. **Change…**
on a task or a package gives it its own rule. Until working days are set,
nothing moves. A task that goes by use never does.

A visit required by law, a regulation or a standard never moves later. Where
others move to the working day after, it goes to the working day before: a
pressure test due Saturday 2 Jan 2027 is on Thursday 31 Dec. If that day has
already gone, it stays on its own date. A package's visit does the same when one
of these tasks is on it.

## Before you start: what the job needs

Permits and isolation come first on an open work order, in a box headed
**Before you start**. On a package's work order each one says which lines it's
for, and each line shows its own.

**What it needs** lists the rest: people and hours, access equipment, tools,
parts, consumables and the method. It also says why the task exists: where it
came from, with its reference, and the failure modes it prevents. On a
package's work order this is added up for the visit; open **What it needs and
why** under a line for that line alone. A line's instructions show under its
name.

These are copied when the work order is raised, so changing the task later
doesn't change a job already out. If the task's permits or isolation have
changed since, the box says what the task says now: check which applies before
starting. An older work order, raised before these copies were kept, shows its
task as it is now, and says so.

## Change it or cancel it

Until it's closed, a work order can be changed or cancelled, whether it's open,
planned, in progress or waiting: from its page's **⋯** menu, or from its row's
**⋯** on **Orders**. Cancel work that won't be done; close work that was.
Cancelling records no work, so it says when some lines are already answered or
parts have been taken from stock.

Cancelling a planned visit's work order doesn't settle the visit. It's still
due, and a new work order is raised on the next run. If it won't be held, choose
**Skip this visit** in the cancel form and say why.

## Parts taken from stock

Under **Labour, parts and costs**, a part taken from a store brings that
store's stock down. Take the line off again and the parts go back into the same
store; the question before it goes says how many and where. A line added before
the store was kept with it goes back only when the stock's own history leaves no
doubt which store it was. Otherwise the stock stays as it is, and it says so.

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

### A package's visit

Answer each line as you go: **Done**, **Done with a problem** or **Not done**
(with why). Each answer is saved at once. For a problem, say what you found:

- **Found failed**: what's fitted there counts as failed, some time since its
  last good check, in the life data. Name the failure mode if you know it.
- **Degraded**: worn or drifting, but still working. It isn't counted as a
  failure.
- **Something else**: anything that isn't about the item itself, such as a
  missing label. It's kept as a note.

Once the visit is closed, each problem that wasn't fixed on it offers **Raise a
corrective work order**, on the position it was found at. Once it's raised, the
visit shows its number instead (**Raised: #4**), and the new work order links
back to the visit. Each problem gets one: if someone else has just raised it, you
get theirs. If that one is cancelled, the button comes back.

## Look back: closed work orders

The **Closed** tab holds every closed and cancelled work order, newest first,
with what was done on each. Search it by number, title, notes or what it was
on.

## Packages

**Packages** lists each work package with what it's on, its timing in words
("every Saturday"), its next visit (or its open visit, or one that passed with
nothing raised and is still to do, each marked when late), how many tasks it
holds and whether it's active or paused. A paused package shows its reason
beside **Paused until …** and, with a return date, its first visit once it's
back ("21 Dec 2026, after the pause"). On the package's page the pause
shows from–until: visits inside it are skipped, and a package on the plan's dates keeps
those after it. The top search finds a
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
