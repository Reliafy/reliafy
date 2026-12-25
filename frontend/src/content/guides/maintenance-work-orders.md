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
kind to see only the work raised by tasks, by packages or added by hand, or only
what a law requires. Once
work orders have people or a priority, you can pick those too: **Me**, **Nobody**
or one person, and **Urgent** to **Low**. Type in the search box to find one by
its number, title, who it's assigned to or what it's on.

To change several at once, tick them. A bar at the bottom of the window offers
**Assign…**, **Priority…**, **Planned date…** and **Print…**.

To come back to the same list, choose **Save this view…** once you've narrowed
it, and give it a name. It keeps the tab, the filters and the search. In a team
you can tick **Everyone in the workspace has it**; otherwise it's yours alone.
Pick it from **Saved views** any time. The page's address holds the filters too,
so you can send somebody the link.

**Export to Excel** downloads the list as it's filtered, with each work order's
hours, costs and id.

## Who does it, and how urgent it is

On a work order, choose **Change** beside its status. **Assigned to** takes one
person who leads and up to nine others: pick somebody from the team, or type the
name of a contractor. A name you type is never matched to somebody in the team.
**Priority** is Urgent, High, Normal or Low. Both are optional.

The one who leads can also be a **group** of your team's people, such as
Fitters. It's then in the **My work** of everyone in the group, until one of them
chooses **Take it** or starts it: from then on it's theirs. The team's owner or an
administrator makes groups in the team's settings, under **Approvals**. You don't
need any approval rules to use one.

A task or a package can say who **usually** does it, and how urgent its jobs
are, under **Who does it**. Each work order raised from it starts with them. A
change there leaves the jobs already open as they are, unless you tick to change
the ones that haven't started. A task in a package has its work on the package's
jobs, so the package says who does it.

If you work in a team, **My work** in the menu shows what's assigned to you:
late first, then this week, then later, with the most urgent at the top of each.
A job says **Short of parts**, and which, when the stores won't have what it needs
by its day. Press **Start** when you begin one. It's made for a phone. If changes are waiting
for your approval, a line at the top takes you to them.

When somebody leaves the team, Orders says what is still in their name and
offers to give all of it to somebody else at once.

## Print a job, copy it, or link it to another

On a work order, open **⋯**.

- **Print…** puts the job on paper: what must be in place first, what to do with
  a box for each step and a blank for each number, the tools, the parts with
  their shelf, and room to write what was done and sign. The square code opens
  the job's page on a phone. To print several, tick them in Orders, choose
  **Print…** on a week of the calendar, or use the link at the top of My work: a
  page in front lists them by day. The print dialog can save a PDF instead.
- **Copy…** opens a new job like this one, on the same asset, with the same
  words, steps, parts, priority and people. Give it a new date. If the first one
  was a visit of the plan, the copy isn't: the plan's dates don't move.
- **Link another job…** says how two jobs go together: one **waits for** the
  other, both have the **same cause**, or one **repairs** what the other found.
  Each then shows the other. Starting a job that waits for one that isn't done
  asks you first, and lets you go on.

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

### Bring in what another system knows

**Import from a spreadsheet** takes the export as it is, with its own headings
and codes. First say what the sheet holds. It's best to bring them in this
order. The last three look for positions that are already here, and an open work
order looks for its planned task:

- **Items and failures**: one row for each item at a position, when it was
  fitted, when it came out, and whether it had failed. Positions that aren't
  here are made.
- **Parts and stock**: one row for each part, or for each part in each store.
- **Maintenance plan**: one row for each task, how often it's done and when it
  was last done. "500 h or 6 months" and "first Monday of every month" are read
  as they're written. Tasks with the same package are done together.
- **Work orders**: one row for each work order, closed or still open. They get
  new numbers here and keep their old ones, which the search finds. A closed
  one goes into the history on its own dates: a failure counts in the life data
  as one closed here would, and no task's dates change. For the open ones, see
  [below](#bring-your-open-work-orders-with-you).

Then, for each:

1. **Choose the file** (CSV or Excel, at most 5,000 rows).
2. **Say what the columns are.** Headings the app knows are matched for you;
   pick the rest. Codes such as `B01` need a word each: did it fail, or not?
   If the dates could be read two ways (03/04/2021), say which comes first,
   day or month. Give the mapping a name and the next export starts from it.
3. **Check, then import.** You see what would be made, and nothing is written
   yet. A problem names its row and column; fix the sheet and choose it again.
   With any row wrong, nothing is imported.

Map the other system's own ids too, if the export has them. They're kept on
what they belong to, you can search by them, and a row is found again even
after a rename. The same file twice adds nothing the second time.

### Bring your open work orders with you

On the day you switch, export the work orders that are still open and import
them as **Work orders**. Closed ones can be on the same sheet: a row with a
closing date is closed, and a row without one is open.

- **Status**: the usual words are known (WAPPR, APPR, INPRG, WMATL, Released,
  On hold). For any other, you say what it means. Cancelled ones are left out.
- **Who has it**: a name or an email of somebody in the team is matched, and so
  is the name of a group. Any other name is kept as typed, and the check lists
  the ones that matched nobody.
- **Planned task**: map the column with the task's name or number, and the work
  order is linked to that task. The app then doesn't raise a second one for the
  same visit. It keeps the task's due date if the sheet's is later: use
  **Defer…** to move it, so there's a reason on record. A package's name makes it
  that package's next visit.

The check says how many closed and how many open ones come in before anything is
written. Import a newer export whenever you like. A work order that's here
already is left as it is, whatever you've done with it since. If the new sheet
says it's closed, it's closed here on that day. It's left open, and the check
says so, if work has been recorded on it here, if it's a package's visit, or if
closing needs approval in your team.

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

## The checklist

A task's checklist is a line per step, and each step is a tick on its work
order. A step can ask for more. On the task, open **Checklist** (or **Ask for
more than a tick** under it) and choose for each line:

- **Pass or fail**.
- **A number**, with its unit and, if you like, the lowest and highest it should
  be. Under **Also a reading of**, pick one of the asset's own measurements and
  the number is recorded there too, so it's typed once.
- **One of a few choices**, which you list.

On the work order each line takes its answer as you go, and it's saved at once.
A line that fails, or a number outside its limits, says so, asks what was wrong
and offers **Raise a repair job**: one for each line, and only when you ask.
Once it's raised, the line shows its number. A line with no answer doesn't stop
you closing; the form lists those still blank.

A work order keeps what its lines asked when it was raised, so changing the task
later doesn't change a job already out.

## When the asset was stopped

Under **Asset stopped** on a work order, **Add a stop** records when it stopped
and when it ran again, or just how many hours and on which day. Add as many as
there were. A breakdown's stop starts as **Not planned**, and planned work's as
**Planned**; change it if that's wrong. Leave **Ran again** empty while it's
still stopped, and use **It ran again…** when it does. If what stopped is the
whole set, not the pump you worked on, pick it under **What stopped**.

A stop is kept once. If the work order is a corrective action on a failure
report, both show the same one, and a change on either is a change on both.

To see an asset's downtime, open its **History** tab in the Explorer and choose
**Downtime**: the hours it was stopped between two days, planned and not, and
each stop. Two stops at the same time count once. Time while the asset was out
of service isn't downtime. A stop on something inside it is listed under it, not
added to it: record one on the asset too if that stopped.

## Change it or cancel it

Until it's closed, a work order can be changed or cancelled, whether it's open,
planned, in progress or waiting: from its page's **⋯** menu, or from its row's
**⋯** on **Orders**. Cancel work that won't be done; close work that was.
Cancelling records no work, so it says when some lines are already answered or
parts have been taken from stock.

Cancelling a planned visit's work order doesn't settle the visit. It's still
due, and a new work order is raised on the next run. If it won't be held, choose
**Skip this visit** in the cancel form and say why.

## Hours, and what they cost

**Log labour**, under **Labour, parts and costs**, records the hours, who worked
them and an hourly rate. In a team, **Who** offers its members. The team's owner
or an administrator can give each member a **usual hourly rate** on the
[Team page](/team): it fills the rate in, and they can change it for those
hours. Nobody else sees a usual rate, or what those hours cost: for everyone
else the line says **Private**, and the total says how many lines it leaves out.
An approval rule that starts at a cost does count them, and says only that the job
reaches the rule's amount.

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
- a task that replaces the item (**Replace at age**, and it leaves the item as
  new) starts at **Replaced it**;
- a corrective (breakdown) work order starts at nothing: choose what was done,
  and **Close work order** stays greyed out, saying what's missing, until you
  do;
- anything else, such as an oil change, greasing or work with no task, starts
  at **Other work**: done, with nothing replaced.

Change it to what really happened: **Replaced it**, **Repaired it**,
**Inspected it** (with what you found: OK, degraded or found failed) or
**Other work**. Only a replacement asks for the new item and whether the old
one failed, and it ends the old item's time at the position. On a corrective
(breakdown) work order **Did it fail?** waits for your answer; on planned work
it starts at **No, a planned replacement**. A line under the action says
what closing will record: a failure (counted as failed in life fits) or a
planned replacement (counted as still running). Add another
action when you did more than one thing.

A repair, a failure or something found failed or degraded also asks for its
**Cause**, from the same list a failure report uses. It's optional, like the
failure mode.

When what failed is inside the work order's position (the seal inside the pump
whose check this is), pick it under **On** for each action: the finding, the
failure mode and the replacement are then recorded on it, not on the pump.
**Inspected it** with **Found failed** records the item as failed some time
between its last good check and today, and life fits count it that way. If
nothing was replaced or repaired there on the same order, the closed work order
says so at its top and offers **Raise a corrective work order** on that position. A
serial typed for the new item is kept even with no name: the item is named
after the part or what it replaces. Values filled in under **Readings and
settings** are recorded when you close it. A point the task names (the
"Vibration" point for a vibration check) is listed first, and a counter value
lower than its last reading is flagged as you type it.

### Work required by law

When a law, a regulation or a standard requires the task, the job says **Required by
law** beside its title, and closing it asks who inspected or did it and the result:
**Passed**, **Passed with conditions** or **Failed**. The certificate's number, the day
it runs out and the file can be given then or later. A failed one offers
**Raise a corrective work order** once it's closed.

**Maintenance › Required by law** lists all of this work with its results and proof.
**Read the guide** there says how to use it with an auditor.

### Certificates, reports and other documents

**Documents**, under the photos, holds PDFs (up to 20 MB each) and links for this job: a
certificate, a contractor's report, an invoice. Add one before or after the job is closed,
even months later. A PDF opens on the page; **Remove…** in its ⋯ menu takes it off. The
job's **History** says who added or removed each one.

### A package's visit

Answer each line as you go: **Done**, **Done with a problem** or **Not done**
(with why). Each answer is saved at once. For a problem, say what you found:

- **Found failed**: what's fitted there counts as failed, some time since its
  last good check, in the life data. Name the failure mode if you know it: it
  starts on the one the task is for, when it's for just one.
- **Degraded**: worn or drifting, but still working. It isn't counted as a
  failure.
- **Something else**: anything that isn't about the item itself, such as a
  missing label. It's kept as a note.

Once the visit is closed, each problem that wasn't fixed on it is said at the
top and offers **Raise a corrective work order**, on the position it was found
at. Once it's raised, the visit shows its number instead (**Raised: #4**), and
the new work order links back to the visit. Each problem gets one: if someone else has just raised it, you
get theirs. If that one is cancelled, the button comes back.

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
  If a law requires one and its next date would be more than an interval away,
  the form says so, and you can count from the day it was done instead.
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
on. **Export to Excel** here downloads every one that matches, not only the ones
shown.

### See who did what

A job's page says who closed it, who ticked each line of its checklist, and who wrote
each note. The printed sheet and the export say the same. Open **History** at the end
of the page for everything that happened on the job: what, when and who, newest first.
Jobs closed before December 2026 show names too, wherever the record has them.

### Correct a wrong close

A job closed on the wrong day, as **Replaced it** when it was repaired, or that wasn't
the right job at all, can be put right. On its page, open the ⋯ menu and choose
**Correct this close…**

- **Something in it is wrong** opens what the job was closed with. Change what was
  wrong, leave the rest, and say why.
- **It isn't done: open it again** undoes the close. The job is open as it was before.

Everything that hung on the close follows: what's fitted, when its tasks were last done
and are next due, readings, parts taken from stock, and the lives a model is fitted to.
A job raised since from the wrong date is cancelled if nobody has started it, and raised
again on the right day. One that has been started stays, and the page tells you. The
first version stays in the job's **History**.

For work required by law, who inspected it, the result and the certificate can be put
right here too.

If something recorded later rests on the close, only those and the closing notes can be changed,
and the dialog says what's in the way. For example, the pump it fitted has been replaced
since, on job #52. Open #52 again first, put this one right, then close #52 again.

A job that was cancelled, or that came in with an import, can't be corrected this way.
Where your team has a rule on closing jobs, a correction waits for the same people.

### Say what failed on a closed job

What failed can be said or changed on its own, even when something later rests on the
close. On the job's page, under **What was done**, choose **Say what failed** beside a repair, a replacement, or an
inspection that found something wrong. Where a failure mode is named already, the button
is **Change**. Pick the failure mode, or describe a new one, and **Save**.

- It counts as if it had been said when the job closed: in the failure ranking, on
  the **Performance** page, and in the lives a model is fitted to.
- The job keeps who changed it, when, and what it said before.
- For a replacement, it also asks whether it failed. Naming what failed makes it a
  failure. **No, a planned replacement** makes it a planned one again.
- If it isn't known after all, choose **Not known**.
- A corrective job that was closed with nothing recorded has one **Say what failed**
  button. Saying it records a repair on the day the job closed.

Nothing already worked out from the old answer is redone. If a life model was fitted to
it, the job says the model is out of date and which decisions rest on it, and links to
the model for you to fit again.

To take everything out at once (assets, tasks, readings and the rest as well),
use **Export maintenance data** in [Settings](/settings).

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
