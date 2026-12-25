---
title: "Keep parts in stores, and know when they run out"
task: "What's on the shelf, will it run out for the work that's coming, what's already on order, and what should I buy?"
category: "Maintenance strategy"
prerequisites: "Some parts, and tasks that say which parts they use. A place to keep the parts in."
order: 29
# Reliafy Maintenance is operators-only for now: this guide is linked from the
# Maintenance pages themselves and stays out of the index until Maintenance opens.
hidden: true
---

**Maintenance › Stores** has four tabs: what's on the shelf, what runs out,
what's on order, and what to buy.

A store is any place you keep parts at. There's nothing to set up: say how many
of a part are at a place, and the place is a store.

## Say what's on the shelf

On **Stock**, use a part's **⋯ › Received, issued or counted…**. To start with
many parts at once, use **Import from a spreadsheet**: one row for each part in
each store, with its shelf and levels if the sheet has them.

**Shelf and levels…** says where to find it, when to reorder, and how many to
keep up to. **Move to another store…** takes stock from one store to another in
one step. A move isn't counted as use.

Parts used on a job leave the store on the day the job was done. When a job from
last week is closed today and you've counted the shelf since, your count stands:
the parts had already gone when you counted.

**Worth** is what's on hand at the part's own cost. The line at the top says how
many parts have no cost, so you know what the total leaves out.

## Needed and free

**Needed** is what your open jobs still have to use: the parts their tasks name,
less what's been recorded on each job. **Free** is what's left after that. When
the jobs want more than is on the shelf, none is free, and the line under it says
how many more they need. **Short** means an order won't bring the rest by the day
a job needs it.

Nothing is put aside for a job. The figure is worked out from the jobs each time
you look, so cancelling a job frees its parts at once.

## Which store a job uses

1. The one chosen on the job, if there is one.
2. If you have only one store, that one.
3. The store set for the place the work is at, or for the nearest place it's in.
   Set it on the place's page, under **Parts and stock**.

When none of these gives a store, the parts are still listed, under **No store
chosen**.

A job's page lists the parts it needs and says whether each is there in time.
**Plan a part** adds one its task doesn't name, for that job only.

## Will I run out?

**Running out** looks at the open jobs and the visits due in the next 30, 90 or
365 days, or any number of days up to a year. The visits are on the same dates
as in the maintenance plan. For each part that runs short it gives the first
day, how many, and which work it's for.

- Work due first gets the parts first.
- An order counts from the day it's expected. One that's late, or has no date,
  isn't counted on.
- If another store has some to spare, the row says so, and **⋯** moves it.
- When a part has been superseded, its own stock is used first, then the part
  that took its place.

A plan's next visits and a package's page say it too, on the visit that will be
short.

## Order parts, and receive them

**Order parts…** keeps a note of what's coming: how many, for which store, when,
from whom, your reference and the price. It isn't sent to anyone, and it approves
no spending.

When they arrive, choose **⋯ › Receive…** on **On order**. Take in all of it, or
some and leave the rest on order. If the price isn't the part's cost, a box
offers to change the cost. It's never changed unless you tick it.

Orders past their date show as late. Change an order or cancel what's left of it
from its **⋯**. If you received something by mistake, open the order and take it
back.

## What to buy

**To buy** lists each part that's at or below its reorder point, or that the work
coming will use up, after counting what's on order. It buys back up to **Keep up
to** when that's set, otherwise to the reorder point. **Export** downloads the
list as a spreadsheet, and a row's **⋯ › Order…** notes it as ordered.

To work out how many to hold over a year, counting failures as well as planned
work, use a [spares forecast](/guides/forecast-tools). It answers a different
question, and what you have on order or need for jobs doesn't change it.
