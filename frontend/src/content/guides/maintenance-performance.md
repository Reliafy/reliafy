---
title: "See how maintenance is going, and the jobs behind each number"
task: "How much of the work is done on time, what's overdue, how much is planned, how long are things stopped, and what does it cost?"
category: "Maintenance strategy"
prerequisites: "Some work orders, raised here or brought in from another system."
order: 30
# Reliafy Maintenance is operators-only for now: this guide is linked from the
# Maintenance pages themselves and stays out of the index until Maintenance opens.
hidden: true
---

**Maintenance › Performance** adds up what was done over a period, for
everything or for one asset or place. Every number on it is a link: it opens the
visits, work orders, stops or parts it counts, and they add up to it.

It isn't one of your **Reports**, which are analyses you've saved. Nothing here
is saved: it's worked out from the work orders each time you open it.

## Pick the period and the place

The page opens on the last 12 months. **This month**, **3 months** and
**12 months** start on the first of a month, up to today; **Custom** takes any two days,
up to five years apart.

Pick an asset to see it with everything inside it, or a place to see everything
there. **By asset** gives the same figures for each one just under it; a name
opens that one on its own. The address holds what you've picked, so you can send
it to someone or keep it as a bookmark.

## When a number isn't there yet

Two visits done on time out of two isn't 100% on time in any useful sense. A
percentage or an average is given from five of what it's of. Under that, the page
says **Not enough yet**, with how many there are.

## Who did the work

**Who did the work** has a row for each person: the hours they logged, and the
visits on time, the overdue jobs and the closed work orders that are theirs. A
work order counts for the first person named on it, so one done by two people isn't
counted twice; the hours always go to whoever worked them. Work with nobody named
has a row of its own, so every column adds up. The table isn't there until somebody
is named on a work order or on its hours.

It doesn't say what each person's hours cost.

## Done on time

This counts the visits due in the period: a task on its own, or a work package.
Each is judged against its own window.

- **On time**: done by the last day of its window, as that window was on the day.
  Widening a package's window today doesn't make last year's visits on time.
- **Late**: done after its window, or not done yet with the window over.
- **Deferred past its original window**: deferred with a reason, and done after the
  window it had to begin with, or still to do with that window over. It's kept apart
  from work that was simply late, but it isn't on time, even if someone approved it.
  The page says how many are still to do by a new date that hasn't passed.
- **Skipped**: that visit was missed, with the reason given.

The four add up to every visit that was due. A visit deferred and still done
inside its original window is on time.

Two more are shown beside them and not counted. **Still inside its window** isn't
late yet. **Couldn't be judged** says why: the job had no due date, say, or its
window is in hours and nobody read the hours counter.

## Overdue now

What's late as of today, whatever period you've picked. It's the same count as on
Home, with how many days each has been late. A deferred visit isn't here until its
new date has passed.

## Planned work, and repair time

**Planned** is work from the plan's dates, and any other preventive or inspection
work order. **Not planned** is corrective work, and work raised by an alarm, an
event or a reading.

**Repair time** uses the hours logged as labour on corrective work orders. They're
people's hours, so two people for three hours is six. It also gives the days from
when each was raised to when it was closed, and uses those where nobody has logged
any hours. The page says which it's using.

## Downtime

These are the stops recorded on work orders, on failure reports or on the asset.
Where two stops of the same thing overlap, the time counts once. A stop while the
asset was out of service doesn't count.

The failure ranking on an asset's **History** tab has its own downtime: each
failure times the hours set on its failure mode, whether or not a stop was
recorded. With one asset picked, the page shows both, so you can see how far apart
they are.

## Cost, deferred and skipped, and parts

**Cost** is each work order finished in the period at the total on its own page:
labour, parts and other costs, with consumables under other. Hours with no rate and
parts with no price add nothing, and the page says how many there are. Someone's
usual rate is private to whoever runs the workspace, so for anyone else the cost
leaves those hours out, and says how many.

**Deferred and skipped** lists the reasons people gave. **Parts used** lists the
parts on those work orders, the dearest first.

## Take it with you

**Export to Excel** makes a workbook with the figures, the months, the assets, the
people, and a sheet for each figure with every row it counts.
