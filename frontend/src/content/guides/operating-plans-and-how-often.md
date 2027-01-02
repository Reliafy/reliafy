---
title: "Say how equipment runs, so tasks by hours land on dates (Explorer › Operations)"
task: "How do I tell Reliafy when a pump or a vehicle runs, so a task every 2,000 running hours, a pattern like the first Saturday of the month, or a task at the next shutdown falls due on the right date, in my time zone?"
category: "Maintenance strategy"
prerequisites: "A position in your asset tree with a task on it. Tasks counted in hours also need an hours counter there or above; forecasts and a part's life don't."
order: 29
# Reliafy Maintenance is operators-only for now: this guide is linked from the
# Operations pane itself and stays out of the index until Maintenance opens.
hidden: true
---

A task counted in running hours ("every 2,000 hours") has no date of its own.
Reliafy needs to know *when the equipment runs* to turn hours into a date. A
duty pump that runs around the clock reaches 2,000 hours in about 12 weeks. A
standby pump that runs two hours every Saturday takes about 19 years. The
**operating plan** is where you say which of the two you have.

## The Operations tab

In the Explorer, open an asset and pick the **Operations** tab. It shows the
tree with each position's operations beside it, one row a position:

- **Duty**: how it runs, in words (*Monday to Friday, 06:00 to 22:00 · about
  80 hours a week*), or *All the time (no duty set)*.
- **Booked runs**: set times booked on top of the duty, such as a campaign or a
  night's pumping (*9 runs, 5 Oct 2026 to 13 Oct 2026 · 153 h*). On those days
  only these times run; the duty applies again after them.
- **From**: *Own* when the duty is set on the position, or *From Site A* when it
  runs to the duty of a position above it.
- **Other use**: distance or counts a day (*400 km a day*), if any.
- **Shutdowns and outages**: the next window that takes it off-line, its own
  or one set above it, and how many more in the year ahead.
- **Time zone**: the zone the duty's clock times are in.

A position with no duty of its own runs to the nearest position above it that
has one, inside the asset you opened. So set the duty once, at the site or the
line, and every position below it takes it. To run one differently, give it
its own: that position, and the ones below it, use that instead. An item runs
as the position it's fitted to, so you set the duty on the position, never on
the item.

Click a position to open its **Operations** beside the table: its operating
plan, then its shutdowns and outages. A position's **Summary** keeps a short
**Operations** section: how it runs, with **Open in Operations**; its booked
runs (how many, the days they fall on and their hours); and the **Hours meter**
its ages count on, with the latest reading and its date (forecasts count the
age on from this reading). With no duty but hour readings, it says the rate the readings give
(*about 2.4 h a day*), because that is what its dates by use rest on. Each
task's next date says what it rests on, for example *Next planned 27 Apr 2027 ·
from its running-hours readings, about 2.4 h a day (no duty set)*. Older links
to a position's operating plan open here too.

## Say how it runs

A position with no plan here or above it says **No operating plan here or
above it**, and the form opens with nothing picked: until you pick a kind and
press **Save**, nothing is saved and it keeps running all the time as far as
the forecasts are concerned. Once you pick a kind, its fields hold a starting
point to change, and the preview is marked *Not saved yet*.

Under **It runs**, pick the kind that fits how the position really works:

- **Every week**: the same clock times every week, on the days you tick.
  Tick the days, then set a start and a stop. **+ Add a shift** adds another,
  for a short Saturday morning, say. A stop before the start ends the next
  morning, and the page says so. Two shifts can't overlap.
- **Roster**: a run of days on, then days off, over and over. Give the days on,
  the days off, the hours each day and the **First day on**. Four on and four
  off from 07:00 to 19:00 is about 42 hours a week.
- **Rate**: a rough amount of running, spread over each day: *About 3 hours a
  day*. Use it when you know the total but not the times.
- **Runs**: only the runs you list, one a line, each an on time then an off
  time (*2026-11-14 12:31, 2026-11-15 03:27*). Paste two columns from a
  spreadsheet or use **Import a CSV…**. It is off between the runs.
- **Km or cycles**: for what wears by distance or by counts, not by hours:
  *About 2,400 km a week*. It shows what that comes to a day, a month and a
  year, and in each of the next 12 months. Anything there that does go by
  hours is taken to run around the clock.
- **All the time**: around the clock, every day.

Under the controls, **Reads as** says what you have entered in words, so a
mistake (a stop time typed as a start) shows before you save. Beside it are
the hours in a typical week, the hours each month for the year (this month whole,
the days gone included) and a strip of two weeks, one bar a day. The strip opens on
the first of any runs you've listed; **‹** and **›** beside it step two weeks at a
time.

Two optional parts:

- **Other use** adds use that isn't time to a plan of hours: *About 400 km a
  day*, or cycles, or landings. A life counted in km or cycles goes on dates through it: its
  forecast and spares take the km a day from here, else from its km counter's
  readings.
  Hours and starts come from how it runs, so they are not entered here.
- **Add runs on top (optional)** takes the runs you already know about, such
  as a campaign or today's and tomorrow's runs. From the start of the first
  run's day to the end of the last, they are all the running there is. Before
  and after them the plan you picked runs as usual, with no gap, and no hours
  appear or vanish at the handover. For example, a cider press on day shifts (Every
  week, Monday to Friday 08:00 to 17:00) with a harvest run from 08:00
  to 01:00 every day from 5 to 13 October: pick **Every week** for the day
  shifts, then fill in **Every day from** 5 Oct **to** 13 Oct **running**
  08:00 **to** 01:00 and press **Add 9 runs**: the 9 harvest runs go in
  the box, one a line, each ending at 01:00 the next morning. You can also
  type, paste or import runs there. **Runs** on its own
  is for a position that runs only when you list it.

Set **From** (the date the plan starts) and, if you like, a **Name** (*Day
shifts*), then press **Save**. A new plan from a date ends the one before it
from that date. Nothing earlier is rewritten, and **Its own plans** keeps the
history. **Change it** edits the current plan. **Give this its own plan**
starts one on a position that takes its duty from above. **Clear (use Site
A's)** ends a position's own plan, and it runs to the duty above it again (with
nothing above, **Clear (run all the time)**). Set the **Time zone** if the
position isn't in the workspace's.

## Shutdowns and outages

Under the plan, **Shutdowns and outages** lists every window in the year ahead
that takes the position off-line, each saying where it's set:

- a **shutdown** is a work package made into a shutdown on the Maintenance tab
  (*Annual shut · 1 Mar 2027, 72 h*, with its cost each time). It takes its
  position, or the positions you chose inside it, off-line, so every position
  below shows it too. **Open the package** goes to it.
- an **outage** is a planned spell out of service: **Plan an outage…** takes a
  start date, an optional return date and why. Its tasks, and those of
  everything inside it, aren't due meanwhile. **Back in service…** ends it, and
  asks what the dates of its tasks do.

### Back in service: what the dates do

The dialog lists every task on the position and inside it, what came due while
it was out first. One choice covers them all, and each task can have its own:

- **Keep the dates**, the usual choice. What came due while it was out is due
  now, from its own date.
- **Carry on**: the time out doesn't count, so each date moves on by as many
  days as it was out.
- **Start again**: what came due is due on the day it's back, and counts from
  there.

A monthly check due 23 Jan 2027, on a pump out from 5 Jan to 1 Jun, is due
23 Jan, 19 Jun or 1 Jun. A task that a law, a regulation or a standard requires
always keeps its date. So does one that goes by use, whose meter didn't run
meanwhile. A task in a package is done on the package's next visit.

## Plan against actual

If the position has an hours counter, the pane compares the last 90 days of
the counter with the plan: *it ran about 82% of the planned hours*. If they
differ, it offers **Use 82%**. That saves the same plan with only that share of
the planned hours counted. It is never saved unasked.

## How hours become dates

For a task every 2,000 operating hours, Reliafy works out when the position
reaches the next multiple. The hours counter it uses is the position's own,
else the nearest one on a position above it, the same counter the item's age
comes from: a seal with no meter of its own counts its pump's hours. When the
counter is on a position above, the line says so (*counted on BP-2 hours (on
Booster pump BP-2)*). With no hours counter on it or above it, the task has no
due date: **Add an hours counter…** in the task's details, or straight after
you add the task, puts one there with its first reading.

1. If the position has an hours counter with a reading, it starts from the
   latest reading and goes forward through the plan.
2. If it has a plan but no reading, it counts hours from the plan alone.
3. With no plan but a counter that has two readings at least a day apart, it
   uses the rate they give, and says so: *From its running-hours readings,
   about 8 h a day*, with a link to set a duty in Operations.
4. With no plan and no rate (one reading), it assumes the equipment runs all the
   time, 24 hours a day, from that reading, and says so: *No duty or readings:
   assuming it runs all the time (24 h a day)*, with a link to set a duty in Operations.

Under the task's **How often**, a line says which it used and when the next one
falls due (*Due by use at 14:00 on 12 Feb 2027 ... Hours from the operating
plan*). If there is nothing to go on, the line says what is missing: say how it
runs, or record an hours reading.

### A position with no plan

Where a position has no plan above it either, and no readings, Reliafy does not
guess a date for a task in operating hours: the forecast lists it under **Left
out** and says *Say how this runs (an operating plan), or record an hours
reading, to put the tasks by use on dates.* Where it needs an age for a position that has no counter (for an RBD, or a
life in hours), it assumes the position runs all the time since it was fitted,
and says so in words (*running all the time since it was fitted (no counter or
duty): check it*). That is the longest the age can be, so check it.

## How often

A task's **How often** is one line: *Every [2,000] [operating hours]*. Pick the
unit from the list: operating hours and the calendar (days, weeks, months,
years) always, and cycles, starts or km where the position has a counter that
counts them. In operating hours (or km, or cycles) it falls due through the
operating plan, as above; in the calendar, so long after it was last done, or on the plan's dates.

**More scheduling options**, folded under it, holds the rest. Folded with
anything set, it says what in one line (*Also every 6 months, whichever first*):

- **Or every**: a second limit. "Every 2,000 hours or every 6 months" falls due
  at the sooner of the two.
- **When it falls due**: *At its interval (default)*, or:
  - **On set calendar dates**: dates that don't move when the work is late,
    said as a sentence in place of the *Every* line:
    - *On the first Saturday of every month*;
    - *On Tuesday, every 2 weeks* (every second Tuesday);
    - *On a date, day 1, of every 6 months from March*: 1 March and 1 September
      each year (every 2, 3, 4 or 6 months falls in the same months each year,
      from the month you pick);
    - *On the last day of every 3 months from March*: the last day of each
      quarter;
    - *On the first Tuesday of November, every year*.

    A fifth Saturday exists in only some months, and the rest are skipped. A day
    past a short month's end (the 31st) falls on its last day.
- **First due** (a task by the calendar): the date it first falls due, so you
  never have to record a made-up "last done". On set calendar dates, the weeks,
  months or years count from it: *every 4 weeks on Monday*, first due Monday 4
  January, falls on 4 January, 1 February and so on (left blank, they count
  from the week the task was made in, which can be the other 4-week cycle).
  - **At planned shutdowns** (a position's task): *At the first planned shutdown
    12 months after it was last done*. The task waits for the next planned
    shutdown of its position, or of a position above it, once the time has
    passed. The shutdowns are the shutdown packages there (a package made a
    shutdown, with its dates). With none planned, the task says so and has
    no date.
  - **When an event happens** (a saved task): a reading on a measuring point
    passes a limit, or someone logs an event by name (*Lightning strike*). With
    **Keep the interval too**, whichever comes first; without it, the *Every*
    line gives way and the task waits for the event.
- **The next one counts from**: *The day it was done* or *The plan's dates*
  ([below](#what-the-next-one-counts-from)).
- **When the item is replaced**: *Restart* or *Keep* its schedule, the default
  named.
- **Only in** (a saved task on the calendar): when in the year it's done,
  *October* *to* *March*. Each month has a **Day** box beside it for a season
  that starts or ends inside a month (*12 June to 4 October*); left blank, the
  season starts on the month's first and ends on its last. Its dates outside it
  are skipped: monthly from 15 March, October to March only, is next due on
  15 October. *Any time of year* clears it.
- **Except** (a saved task on the calendar): dates it isn't done on, one day or
  a range (**Add a date or range**, *24 Dec 2026 to 2 Jan 2027*). A date on one
  is skipped and the next on its rhythm counts; an interval counts whole
  intervals from when it was last done, or from the plan's date. **Remove** takes one off. The next
  dates under the line, next due and the forecasts all skip them.

Under the schedule, a saved task has a **Last done** date: when it was last
done, if you know it (*15 October 2026*). The next dates, **Next due** and the
forecasts count from it (on the plan's dates, the next is the first of those after it): a 6-monthly clean last done on 15 October 2026 is next
due on 15 April 2027. Clear it to go back to having no record.

### What the next one counts from

A yearly test due 2 January 2027 is done early, on 31 December. Is the next one
due on 31 December 2027, or 2 January 2028? Each task and package says, under
**The next one counts from**:

- **The day it was done**: one interval after that day. Done late, the next one
  is later too.
- **The plan's dates**: they stay where they are. Done on 31 December or on
  9 January, the next is 2 January 2028. By hours it's the same: due at 100 h
  and done at 95 h or at 130 h, the next is at 200 h. A month's end doesn't
  drift: 31 January, 28 February, 31 March.

The line under the choice works it out with the task's own dates. Nothing moves
when you choose: the date it has now stays, and the plan goes on from there.

A task starts on *The day it was done* and a package on *The plan's dates*. A task
in a package follows its package, and says so with a link; taken out of it, the
task goes on counting the same way until you change it. Tasks done at shutdowns,
or raised by an event, always count from the day they were done.

On the plan's dates, one missed or done very late isn't raised once for each
date that passed: there's one job, and the next is the first of its dates after
the day it's done. Deferring or skipping one doesn't move the others.

When a law, a regulation or a standard requires a task on the plan's dates, its
next one can fall more than an interval after it was done. The task and its work
order then say so, before you close it: *Next due 2 Jan 2028: 12 months and 2
days after it was done*. Press **Count from the day it was done instead** if the
law needs that.

A work package's **How often** picks its type first (days, weeks or months, a
calendar rule, or running hours), then the same sentences.

Under the line it always shows the rule in words and its next dates, worked
out as you choose, so a wrong rule shows before you save it. **All dates in a
window**, under the task's options, lists every date the rule gives over a
**Window** (12 months unless you pick another), by the same rule, season and
excluded dates, with the count and the window's first and last day. **Copy as
CSV** copies them (a date and its weekday a line) for a spreadsheet. Where work
management is off, a task has an optional **Last done**, so the next date
counts from then.

On the **Maintenance** tab, the **Interval** column says the rule in words
(*The first Saturday of every month*), and each task's **Forecast** row counts
its dates over the year, whatever the type.

**Optimise…** on a task with a calendar rule gives its answer in the task's
unit, and offers two ways to use it: the plain interval, or the nearest rule
like the one it has (*every 8 weeks on Monday* in place of *every Monday*).
When the life is in operating hours and the task goes by the calendar, the
best age is put on the calendar through the position's operating plan as it
runs from today, not its yearly average: 620 h on weekday shifts with a
nine-day harvest first is 82.7 days (to 16:00 on 22 Dec 2026), and the
answer says what the average would have given. Optimal replacement opened
from a position (**Open in › Optimise**) does the same.

Under a replace task's answer, **Value at its interval now** shows what the
task is worth against not doing it over a window from today (**Value over**: 12
or 36 months, or **Custom**, up to 120): **Value against not doing it**,
**Failures avoided** (with it and without), the **Task's own cost** and the
**Cost of failures without it**. Without the task the part runs to failure; with
it, a new part goes in on each of the task's dates (block replacement), and a
failure in between is replaced too. Costs are expected costs over the window,
not discounted. Where the model's parameters carry 90% confidence bounds, the
value's range is worked out with each parameter at each end of its bounds, one
at a time. **Details** has the costs used, the part's age and the clock.

A task on **Every Nth visit** counts from the package's first visit: every 3rd
is visits 1, 4, 7 and so on, and the form says which under **N**.

A work package with a task done every visit and one done every few visits (a
task on every Nth visit, or a layer's task) shows **Layered visits** in its
pane: pick the task for **Every visit** and the one for **Every few visits**.
The tiles give the cost a year **Now**, at the **Lowest long-run cost** (the
visit interval and how often the deep task goes with it), and if both **Run
both to failure**, with the **Visit's own cost**. **Each depth, and what was
assumed** lists the best interval and cost for the deep task every 1 to 12
visits. Each task needs a life model and both costs, as **Optimise…** does.

"The last working day of each quarter" can't be said yet: use the last day,
or the last Friday, of every 3 months.

## The time zone

Plans are clock times at the site, and "today" is the site's today. A plan can
have its own **Time zone** (a site in another state); otherwise it uses the
workspace's. Set the workspace's time zone in **Settings › Time zone** (a team's is on its **Team** page, set by
the owner). Not set, dates follow UTC: a day ends at midnight UTC, not where
you are. Maintenance shows a line with **Use** (your device's zone) while the
zone isn't set and your device isn't on UTC.

Once saved, the hours are worked out in that zone with daylight saving
counted. The preview before you save is a quick one in plain clock hours.

## Where to go next

The dates feed the forecasts: the **Forecast** view of the **Maintenance** tab
gives the work, failures and costs by month, and says where its hours came from.
