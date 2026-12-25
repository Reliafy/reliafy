---
title: "Quick forecasts: spares, labour hours and costs"
task: "How many spares will these units use next year, how many maintenance hours will they need, and what will they cost? I want a quick answer, not a saved forecast."
category: "Maintenance strategy"
prerequisites: "How often the work is done, or a life model of the part (a saved non-repairable model, or its distribution and parameters) and roughly how old the units are. Both if you have them."
related_href: "/forecasts/spares"
related_label: "Open the spares forecast"
order: 23
---

**Decisions › Forecasts** has one quick forecast tool with three answers:

- [Spares forecast](/forecasts/spares): how many spares the units will use, and
  how many to hold.
- [Hours forecast](/forecasts/hours): the maintenance hours they will need.
- [Cost forecast](/forecasts/costs): what they will cost to maintain.

It's a scratch pad: nothing is saved. Fill in the inputs and press
**Calculate** (at the end of the inputs, or Enter in any field; it reads **Calculate again** once you change an input). The three
views share the same inputs and the same answer, so you can switch between
**Spares**, **Hours** and **Costs** at the top without typing anything
twice or calculating again. Change an input after an answer and it says
**Inputs changed: Calculate again**; the answer stays until you do.

If something is missing when you press **Calculate**, it says what beside the
field and goes there: "Enter how old it is now", "Pick the unit of its age and
its life".

For a forecast you keep, with each item named and its own usage, use
[Fleet forecasts](/forecasts) instead.

## Fill in the inputs

At the top: **Units**, **Running** (all the time, so many hours a day, or so
many hours a week) and **Next**, the window to forecast: so many days, weeks,
months or years, so many **operating hours**, or so many of the part's own
unit when its life is counted in use (landings, cycles, starts). Then add one
or both of these sections (each has **Add** and **Remove** at its right):

- **Work on a schedule**: what the work is, how often (every so many hours,
  days, weeks, months or years) and what it needs **each time**. No model is
  needed. Its count comes from the schedule, so it's **certain**: no range, no
  chance involved. It's assumed just done at the start. Work by hours goes
  through the running hours; work on the calendar counts on dates whatever the
  running.
- **A part that fails**: its life, **Saved model** (it brings its own unit) or
  **Type parameters** (the distribution, its parameters such as **Scale η** and
  **Shape β**, or **Only have an MTBF?** for the exponential, and the **Unit**, hours unless you pick another: days, weeks,
  months, years, cycles, starts, km, miles or operations); its **Age now**, in
  the same unit; and what a failure needs (**if it fails**). Its failures are a chance, so they
  come with a likely range. They're *worked out* (exact arithmetic, the same
  as a forecast opened from the Explorer), not simulated; only a list of more
  than 60 different ages is simulated, and the answer says so.

A window in use is put on the calendar at its rate, and the answer says how:
operating hours through **Running** ("500 operating hours at 10 h a day is 50
days on the calendar"), and the part's own unit through the use a unit adds a
day (four aircraft deploying for 300 landings each at 5 landings a day: "300
landings at 5 landings a day (each unit) is 60 days"). With no rate given, it
says what's missing rather than guess one. A window of up to 92 days is shown
by day, whole weeks by week, whole months by month; any other length is split
into equal periods of about a week, and the answer says how long each is.

Each view asks only its own extra: on **Hours**, the hours each time and
the hours if it fails; on **Costs**, the cost each time and the cost if it
fails; on **Spares**, how many of which spare each time (a failure uses a like
part). A value typed in one view is kept in the others, and what's typed stays
until the browser tab is closed.

**Spares** also asks **How many to hold**: the part's **Lead time**, what's
**In stock now**, the **Service level** (the chance of not running out, 95%
unless you change it) and the cost of a spare. For a part that's repaired and
comes back, tick **Repairable** and give the repair turnaround in place of the
lead time. **Review every** and **Parts per failure** are under More options.

With both filled in, say what the work does to the part: it **doesn't change
the part's life** (an oil change, a test), or it **replaces the part** (a
planned replacement at that age, so the failures left are those before it).
**When the part is replaced** (under More options) is **Restart its
schedule** by default (age replacement: a failure restarts its clock, so the
planned count is a chance) or **Keep its schedule** (block replacement: on its
dates, failures or not). Work that doesn't change the part's life and restarts
when it's replaced shows its scheduled count with a note on how many fewer
replacements may make it.

**More options**, at the bottom, holds the rest: a different age for each unit,
the cost of a spare on **Hours** and **Costs** (added to each failure and
replacement), and the other views' figures. A life in cycles or kilometres asks how many a unit adds a day,
beside its age.

## How many to hold

With a lead time given, **Spares** answers this first. **Hold** is the smallest
stock with at least the service level's chance of lasting the lead time.
**Runs out with 2** is the chance of running out with the 2 in stock now, and
how many to order. The chart draws that chance for every stock level: grey bars
are the levels that run out more often than the service level allows. For
example, 50 fan belts with an MTBF of 14,000 hours, running all the time, and a
3 week lead time: 1.8 failures expected, so hold 4. With 3 in stock the chance
of running out is 11%.

The lead time keeps the time you typed: 16 weeks stays 16 weeks when a longer
window counts in quarters. At a constant failure rate (an exponential life) the
age makes no difference, so it's optional.

### A list of parts at once

A list of critical spares goes in whole. **Paste a list of parts**, at the top,
takes rows copied from Excel: each part's name, its units, its MTBF or failure
rate, its lead time and the stock on hand. The columns are found by their
headings (**How the columns were read** changes one), and a row that can't be
read is named with why. **Calculate** then works them all out. Every part in the
list runs as **Running** in the form says, at the form's service level. An MTBF
on its own is a constant failure rate, so no ages are asked for.

**Parts worked out here** has a row for each part, pasted or worked out in the
form under it: how many it's short by (tagged when it's any), the chance of
running out with what's in stock, the highest first, then how many to hold and
how many are in stock. Above it, **Short: 2 of 4 parts** counts the parts with
fewer in stock than the hold.
**+ Another part** clears the form for the next one, a part's name opens it
again, and **Export CSV** saves the table. It's kept until the browser tab is
closed, not saved to the workspace.

Each part here is on its own. To see what the spares of several parts do for one
system's availability, draw them as standby groups: see
[Spares on the shelf](/guides/repairable-availability).

## Read the answer

Each view leads with its figures as labelled tiles: the view's total
(**Expected cost**, **Expected hours** or **Expected spares**), then, where a
part can fail, **Likely range**, **Failures expected** and, for one unit,
**Chance of one or more**; for work alone, **Times done**. On the Cost
forecast, fill in **Budget for the window** under the part and a tile gives the
**Chance above** that budget: the chance the window's cost passes it, worked
out exactly from the part's failures and planned replacements (not given when
many different ages are simulated, or when a cost is missing). The window is on the
card's header. Then:

- **The lines**: one row for each owner, the work and the part's failures, with
  how many times, the view's figure and **how it's counted**: *from the
  schedule* (no chance involved), *from the life model* (exact arithmetic) or
  *simulated from the life model* (many seeded runs, the same every time).
- **Ranges** are **90% two-sided**: in nine years out of ten the number falls
  inside it. A count of failures has whole-number ends, so "0.0465 (0 to 0)"
  means even one failure has under a 5% chance, and "0 to 1" that one is
  possible. **Failures expected** counts the ones a check doesn't catch first.
  With no duty and no hours counter, a life in hours is taken to run 24 h a
  day (since it was fitted and through the forecast), and the figure says so:
  set a duty in Operations, or record an hours reading, for a truer number. A life
  in km or cycles goes by the km a day in the duty (**Km or cycles**, or **Other use** beside its hours), else its
  counter's readings; with neither it's under **Not counted**, never assumed.
  When the labour hours or costs aren't recorded, **Failures expected** leads
  and the line under the tiles says what isn't counted. A certain line has none; in a total it's added to both ends of the
  range. "90% chance of no failure before month 2" is **90% one-sided**, the
  lower bound on life.
- **Not counted**: anything a figure leaves out because it wasn't given (no
  cost if it fails, no hours each time). The total then says it's the known
  total. Nothing is guessed.

The line under the heading gives the last day of the forecast. A job due the
day after it isn't counted: it belongs to the next forecast, and the answer
says so with its date. Every quarter over 12 months is three jobs for that
reason, not four.

The chart shows each period with its likely range as whiskers, and **By
month** gives the same numbers in a table. **Export CSV** saves them. On
**Spares**, **When next** gives the period by which each of the first spares is
likely used.

## Supporting work: what if it isn't done?

Choose **keeps the part on its life (supporting)** for work like greasing or
an oil change, and say what not doing it does: **If it isn't done: failure
rate × 2** (twice as likely to fail in any hour while it isn't done). The
answer then gives its **Worth**: the failures (and their cost) it avoids in the
horizon, for its own cost. That's a comparison of two forecasts, so it's
added to no total; the work's cost stays on the work, the failures on the part.

**What if it's** stretched to a longer interval, or not done, shows the answer
with that change beside the plan: not done, the failure rate × 2 the whole
time; stretched from every 4 weeks to every 6, it's overdue a third of the time,
so the failure rate is × 1.33 on average. A shorter interval than the one the
life assumes has no modelled benefit, and says so. When the interval is more
than a fifth of the part's mean life, the averaged rate is a rough guide and
the answer says **Approximate**. **Grace** (under More options) is how far
overdue it may run before the impact starts. Several supporting tasks on one
part multiply. Nothing is saved.

## Start from the Explorer

A position's **Summary** tab in the Explorer has a **Forecast** section with **Cost**,
**Spares** and **Hours** buttons (the **Operations** tab has it in the heading). On the
**Maintenance** tab, a position, a task or a work package has **Open in ›** in
its menu: **Optimise**, **Spares forecast**, **Hours forecast** and **Cost
forecast**. Each opens the tool on that row and everything below it,
with a line naming where it came from and a link back to the tab you were on. From
the menu, pick the position in **From a position in your assets**, over the form:
it opens the same thing. There is no form: the
records are the inputs, and the answer is set out **by owner**:

- **Each task** has its own line: how many times it falls due in the horizon
  (from its schedule, so *certain*), its labour hours and its cost each time.
  A task in a package is counted once, through the package; a package's visit
  cost (call-out, set-up) is its own line.
- **Each failure mode** with a life model has its line: the failures expected
  with the plan in place and their likely range (*worked out*). Under it, the
  **corrective** line (after a failure: its hours, spares and cost from the
  failure mode's response if it fails; a cost of a failure typed on the mode
  overrides the response's cost, and the position class's figure is used when
  neither is there) and, when a check with a P-F interval finds
  some in time, the **follow-on** line (found at an inspection: its hours,
  spares and cost from the failure mode's follow-on task, **Follow-on: when
found**, on the Maintenance tab). The same
  failure mode on several positions at the same cost is one owner.
- **Supporting tasks: what if** lists each supporting task with an impact, its
  **Worth** (the failures it avoids in the horizon, for its cost), and a
  what-if: stretch it or mark it not done to see the forecast **With your
  changes** in a column beside the plan as recorded. Nothing is written. A
  supporting task whose own interval is already longer than the one its life
  assumes counts its impact in the plan as recorded too.
- **A supporting task** (greasing, an oil change) reads *Keeps it on its life*:
  the life model already assumes it, so it changes no failure while it's done
  as planned. An assumed impact carries an **Assumed** chip.
- **The total** is the sum of the lines, each counted once, with its 90%
  two-sided range; on **Costs** it splits into planned, follow-on and
  corrective. Hours or costs with nothing recorded read **not known**, never
  0. **Failures expected** shows its 90% two-sided range beside it, such as
  0.624 (0 to 2).
- **No failure at all** is the chance that nothing here fails in the window:
  each life's chance of none, multiplied. With several positions that assumes
  they fail independently, and the answer says so. A snow-making machine booked
  for six nights, its motor 1.1% likely to fail and its fan 4.2%, gets
  through with no failure 94.8% of the time. With a check counted, it's the
  chance every failure there would have been is found in time.

On **Spares**, **Spares: how many to hold** comes first. It takes the time to
**Hold for** and a **Service level** (the chance of not running out in that time).
It opens on the page's window: for a part's lead time, type it (11 weeks, say) and
press **Calculate**, and the rest of the page keeps its own window. **Running**
beside them says the hours it rests on: the duty as you set it, the rate of the
hours readings, or all the time where nothing says, with the link to change it.
Fewer hours a year can mean one fewer to hold. It gives, for each part, the stock
that reaches it, through each position's own plan. A part goes by its positions'
name, with the part number of the items fitted, and the life model it's forecast
from beside it. With one part, a chart draws the chance of running out at each
stock, so you can see what one more or one fewer buys.
For example, five laundry dryers' drum belts, each dryer on its own
plan, 4.81 failures expected in the year: hold 7 for 95% (98.0% chance of
enough; 6 gives 90.9%).

**Not counted** lists every gap with a link to where it's fixed: a failure mode
with no cost of a failure (its failures are still counted, their cost isn't), a
check with no P-F interval (its finds aren't counted, so every failure goes to
the corrective line), a fitted position with no life model (one with none of its
own whose position class has a fitted model is forecast from the class's, as the
Models tab shows it, and says so; an out-of-date class model is flagged beside
it), a task that can't
be put on dates, a task with no cost or no labour, and a failure mode with no
response if it fails (**Add** opens the form for it on the Maintenance tab),
and one whose finds have nothing recorded for them (**Add** opens the form for
a follow-on there). A total
with a gap says it's the **known** total; nothing is guessed.

The window is from today: 12 months unless you set another number of days,
weeks or months, or **operating hours**. **From** sets a later first day, to
ask about a window in the future on its own: the chance of getting through a
nine-day harvest that starts next Monday, say. **to** shows the window's last
day; pick a date there to set the window in days, so a harvest from 5 to
13 Oct is asked by its dates (From 5 Oct, to 13 Oct: 9 days). The length
takes a number only: a date typed there ("29 Dec") is refused as you type, with
the reason, and nothing is forecast until it's a number. A window that starts
later is cut out of the forecast from today: it counts the failures and the
work that fall inside it, so it adds up to the same as those months in a
forecast from today. An item that fails before the window starts is replaced
then, and the one that replaced it runs in the window. The line under each life
says the age today's item would start the window at ("1,340 h … 18 h more by the
window's start on 5 Oct 2026, so 1,358 h then"). To ask instead for the chance of
getting through the window given everything starts it working (a campaign you
check the plant for on the day), tick **Take every item fitted today as working
when the window starts**. For a window in **operating hours** ("the next 500 running
hours"), pick *operating hours* in the unit list beside the number. They go on
dates through the position's own duty, else the rate of its hours readings,
and the line under the window gives the sum ("500 h ≈ 209 days at 2.39 h a
day, so the window runs to the end of Tue 27 Apr 2027"). Like "12 months to
30 Nov", the window ends on its last whole day. A position with neither a duty
nor hours readings is refused for a window in hours, with the reason, rather
than assumed to run all day; set its duty or pick days, weeks or months. The running hours come from the position's duty, else the rate of its hours
readings, else 24 hours a day, and the line under the title says which. **By
month** (by week for a window under about four months) gives the tasks, labour hours, planned cost, failures and unplanned cost
for each month, with a total row. Beside them are the **operating hours** each
month: the position's own, from its operating plan as it really is (its set
runs first, then the general pattern) or its hours counter, so you can check
the map from dates to hours before trusting anything built on it. A cider press
on weekday shifts with a nine-day harvest of 17-hour runs reads 288 h in
October (18 h of shifts, 153 h of harvest, 117 h of shifts) and 189 h in
November. Opened on something with no plan of its own, such as a fleet whose
rigs each have their own, it shows each position's hours instead (up to four
columns on screen). Where the lives go by distance or a count (taxi clutches on
a life in km, with the km a week in the operating plan), the table leads with
the failures and gives each one's **Distance** in the month instead of hours
nothing goes by. On **Spares** a chart higher up shows the failures month by
month, and on **Hours** the operating hours, with their total first in the
answer. A column with nothing in it (no tasks, no labour hours, no costs) is
left out; **Export CSV** saves the table with every column. Nothing
is written back to the Explorer.

**Operating plan: what if** tries a different way of running without
changing the real plan: pick the position (the one opened, or one inside it),
set how it would run with the same **It runs** fields as Operations (a
every week, a roster, a rate, runs only, all the time, with set runs
first if you like), the distance or count it does under **Other use** (3,000 km
a week in place of 2,400), and **What-if from** when it would take over, then
**Compare**.
A position with no plan of its own (a part that runs when its machine does) runs
as the position above it until that day, then to the what-if.
The forecast with that plan sits beside the plan as recorded, with the
change: operating hours, failures expected, the chance of no failure at all,
the costs, and each task's dates (a service by operating hours moves with the
hours). For example, a dough mixer on one day shift: 2,349 h, 0.284
failures and $2,274 a year, services on 4 Jan, 26 Apr and 16 Aug; with two
shifts from 1 March, 3,427 h, 0.452 failures and $3,613, and four services,
the second on 1 Apr. **By month: as planned and what if** shows both month by month.
Nothing is saved, and the plan as recorded is unchanged. A what-if that
changes nothing says why, for example that it starts after the window ends.

**Open in › Optimise** opens [Optimal replacement](/strategy/replacement) with
the task's model and costs filled in, to try other intervals. To change a
task's interval, use **Optimise…** on the task itself.
