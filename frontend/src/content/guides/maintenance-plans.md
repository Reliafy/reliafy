---
title: "See an asset's maintenance plan, and change it with a draft"
task: "What's done on this asset and why, what does a year of it take, and how do I try a set of changes before making them?"
category: "Maintenance strategy"
prerequisites: "An asset or a place with some tasks on it (from its RCM decisions, or added by hand)."
order: 29
# Reliafy Maintenance is operators-only for now: this guide is linked from the
# Maintenance pages themselves and stays out of the index until Maintenance opens.
hidden: true
---

Every asset and every place has a maintenance plan: all the tasks on it and
inside it, and the packages they're done in. **Maintenance › Plans** opens any
of them. Nothing is copied to make it, so it's always the plan as it is now.

## Read the plan

The figures at the top are the next 12 months: package visits, work orders,
labour hours and cost. They come from the dates of the tasks and the hours,
parts and costs entered on them. When some tasks have no hours or no cost, the
figure says how many it leaves out. It never guesses one. Work due today counts
once, not again on the same date next year, so a yearly visit is one a year
whichever day you look.

- **Tasks** lists every task, why it exists (the failure mode it prevents, or
  where it comes from), how often it's done, its package, when it's next due,
  and what it takes in a year.
- **Packages and visits** lists the packages with their windows, and the next
  visits by date.
- **Gaps** lists the failure modes with no task and what was decided for each,
  the tasks that name no failure mode, and the tasks in no package.
- **Versions** lists what was issued, when and why, who approved it, and
  compares any two.

## Give it an owner, review dates and versions

A plan works without a record. Set one up (**⋯ › Set up a record**) to say who
owns it, why it exists and how often it's reviewed, and to number its versions.

One record covers everything below it. A part with a record of its own is left
out of the plan above it, and the page says so.

**Mark as version** names the plan as it stands. You can then compare it with
later ones, whether or not you use drafts.

## Prepare changes in a draft

You can still change a task or a package straight away, where it is. Use a draft
when several changes belong together, or when you want to see what they do first.

1. Choose **Start a draft** and say what it's for.
2. Use a row's **⋯** on the plan: change how often a task is done or what the
   next one counts from, take it off the plan, move it to another package, or
   change a package. **Add a task** is at the top.
3. Choose **Review draft**.

The plan stays as it is until the draft is issued.

## Look at what the draft does

The draft's page works the changes out on a copy and shows:

- the next 12 months now and with the draft: visits, work orders, hours and cost.
  When a task the draft adds or changes has no hours or no cost entered, the
  difference says **Not known**, and which figure is missing. Enter them on the
  task once the draft is issued.
- each task and package whose dates, hours or cost move
- the open work orders it touches.

An open work order that hasn't been started is updated: lines are added,
changed or taken off, with the reason. One that has been started is left as it
is, with a note on it saying the plan has changed. You can choose otherwise for
each one.

If somebody changes the same task meanwhile, the page shows what it was, what it
is now and what the draft makes it. Preview the draft again to carry on from
there.

## Issue it

**Issue** makes every change, or none if one can't be made. When the plan has a
record it gets its next version, with your name, the date, your note, the draft's
reason and anyone who approved it.

A draft you don't want can be withdrawn. It's kept, and can't be issued.
