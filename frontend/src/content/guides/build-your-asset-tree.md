---
title: "Build your asset tree: places, positions and items"
task: "How do I add a site, put positions (pumps, motors, valves) at it and fit the items that fill them?"
category: "Maintenance strategy"
prerequisites: "An account. Nothing set up first."
related_href: "/asset-register"
related_label: "Open Assets"
order: 25
# The asset tree is open to every account (12 Dec 2026; its Excel import and export and FME(C)A
# since 22 Dec). The rest of Maintenance isn't: whatever needs it goes in "If you have all of
# Reliafy Maintenance", at the end, never in the steps.
---

Your asset tree has three kinds of thing in it:

- **Places** (an asset and the areas inside it): a site, a greenhouse, a
  boiler room. Where things physically are.
- **Positions**: the jobs that need doing at a place, each a slot something
  fills. "Duty pump", "Standby pump", the motor inside each. A position keeps
  its history whatever is fitted to it.
- **Items**: the serial-numbered things fitted to positions (or kept as
  spares at a place). An item can move; its history follows it.

## Start with an asset

1. Open **Assets** and choose **New asset**. Give it the name
   of the site (for example "North Road greenhouses").
2. The asset's page opens. Its main button is **Add a position here**: add the
   first position (for example "Greenhouse 2 fan"). Its **Location** is filled with
   the asset, so it shows at the site straight away.
3. Add the areas inside the asset (a boiler room, a packing shed) with
   **Location inside**, if you want them. A position can be at any of them.

Choose an asset's name on the **Assets** page and the **Explorer** opens on
that asset alone: its tree, search, tabs and pickers show nothing from any
other asset. The **Explorer** always shows one asset. To look at another, go
back to **Assets** and choose it there.

Equipment you added without a place (a position with no location and nothing
above it) is listed on **Assets** too, as its own row marked "Not at a place
yet", beside the places. Choose it to open its tree in the **Explorer**; use
**Type** to show only places or only equipment with no place. To give it a
place, choose **Set a place…** from its row's ⋯ menu.

To find something without knowing which asset it's in, type in the search box
on **Assets**: an asset's name, a position's name or tag (FAN-12), or an item's
name or serial. Under the assets that match, it lists the positions and items
that match, each with the asset it's at. Choose one to open its page.

From any page, the search in the top bar (or **⌘K**, **Ctrl K** on Windows)
finds the same and more: places, and your data, models and diagrams. A position
or an item opens in the **Explorer** on its own asset, with it picked.

To see two assets together, merge one into the other. Choose **Merge into
another asset…** from the asset's **⋯** on the **Assets** page (or from its top
row's menu in the Explorer, under **More**). Pick the asset it joins and where in that asset's
tree it goes; the pane says what comes along before you choose **Merge**.
Everything inside it keeps its history, failure modes, reports and fitted items.
To split it off again, choose **Make this its own asset…** from its row's
menu, under **More**.

## Add positions inside positions

A fan unit has a fan and a motor inside it. Open its asset from **Assets**
(it opens in the **Explorer**), pick the fan unit and choose **New
position inside** from its row's menu (right-click, or its **⋯**). A position
inside another is wherever that one is, unless you give it a place of its own.
After you add one, the fan unit stays picked and the new row is marked under
it, so choosing **New position inside** again adds another beside it, not
inside the one you just made.

Several parts at once? **Add several…**, under **Directly inside** on a
position's Summary and beside **New position inside** in the tree's last row,
takes **A list of parts**: one a row, typed or pasted from a spreadsheet, each
with its Weibull scale and shape if you know its life. One **Add** makes the
positions and puts a life model on each part that has one. **Undo** takes them
all back.

Eight motors or four legs alike? Choose **Like parts, numbered** there: a name
and a count, so `Motor {n}` × 8 makes Motor 1 to Motor 8. **Check** shows the
names first, and a name already there is skipped.

### Add a backup

**Add a backup…** on a position's row menu opens beside the tree. Choose
**How many in all** (2 to start with) and **How they share**: **Any 1 of
them running** or **Duty and standby** (cold standby). **New positions** shows
their names first: Controller gets Controller 2, Pump 1 gets Pump 2, Fan A gets
Fan B. Each is a copy of the position with everything inside it and its class.
**Add** makes them and the redundancy set in one go, and the message that follows
has **Undo**. If the position is in a set already, the copies join that set.

In the Explorer arranged by **Locations**, a place's menu has **New position
here** too: the new position is at that place.

Open an asset at a place and arrange it by **Positions**, and the tree still
shows the groupings its positions sit in (a *House*, its *Climate control*),
even when those groupings have no place of their own. They're shown muted:
they're there to show where things belong, not things at that place.

## Fit the items

Pick a position in the Explorer: its **Summary** shows what's fitted, with
**Fit an item…** where nothing is (also in the position's **⋯** menu). The
**Item name** says what it is (its make and model, or part name); its **Serial
number**, the one on that unit, goes in the box below. Give the
date it went in (the month or the year will do), or tick **Date unknown** if
nobody knows: its age in days is then counted from today, the least it can be,
and is shown as unknown until you correct it. Where the position has a counter,
its latest reading is the age in that unit.

Setting up a whole asset or a built item at once? On its **Summary**, under
**Directly inside**, **Fit every empty position…** puts a new item, named after
its position, into every empty position inside it, all on one date. **Check**
lists them first; **Undo** takes them back while nothing has changed. Then fit
any part that went in on another date (a replacement) on its own.

When the item is changed, press **Replace…** beside it (or in the position's
**⋯** menu). Say when, why the old one came out (it failed, with how, or it
was still working) and the new item's serial: a replacement is a renewal, so
a new life starts at the position from that day.
**Remove…** takes the item out with nothing put in its place (a correction,
or an item moved elsewhere). The Summary's facts then list what was there
**Before**: the item that came out, its dates and how it ended.

Old records? Pick the position, choose **Open the full page** from the **⋯** beside its
name, and choose **Add past fitment** under **Life data**: what was fitted, when it went in
and came out, and whether it failed. The same page lists every life the position has
had, and **Fix** corrects a date.

Two positions with the same name (a hydraulic pump in each of four rigs) show
the row they sit in after the name in the tree ("in Rig 2"), so you pick the
right one.

## Import or export your tree

Already have your hierarchy in a spreadsheet? Bring it in from Excel instead of
adding positions one by one.

1. On **Assets**, or in the **Explorer**, open the **⋯** menu and choose **Export to
   Excel…**, then **Download Excel**. Even an empty tree gives you the file with
   the right columns, and its **Read me** sheet explains each one.
2. Fill in the **Hierarchy** sheet, one row per position. The **Path** says
   where it sits, every level from the top: `Site 1 > Greenhouse 2 > Fan A`.
   Add its **Tag**, **Position class**, **Location** and the **Fitted item**
   (with its serial, part number and **Installed on** date) if you know them.
   A newly fitted item needs its **Installed on**: a date, a month or a year,
   or `unknown` when nobody knows. A blank one is refused, so an old part
   never goes in as new today. If what you have is how far or how long it has
   run since it was fitted, leave **Installed on** blank and give that instead:
   its unit in **Counter** (`km`) and the figure in **Reading** (`357940`), which
   is then its age.
   A row's parent must be in the file or already in Reliafy.
3. Choose **Import from Excel…** in the same menu
   and pick the file. Reliafy checks every row first and shows what will
   happen ("Will create 312 positions, 40 locations and 290 items") and any problems, by row, with what to fix. Notes, such as a tag
   that's on two rows, don't stop the import.
4. Choose **Import**. It all goes in, or nothing does.

Importing the same file again changes nothing: each row finds its position by
its **ID** (in an exported file), else by its **Path**. So you can export, edit
in Excel and import again:

- Change a **Name**, **Tag** or class and the position is updated.
- Change a **Path** to move a position; the preview says how many will move.
- Nothing is ever deleted. Positions missing from the file stay, and a blank
  cell never clears a value; the preview counts what wasn't in the file.
- An item already fitted is never swapped by an import (use **Replace…**),
  and its fitted date isn't changed.
- Locations the file names are made if they don't exist.

A plan with a limit on positions checks it before anything is written: the
preview says how many the file would add and how many the plan leaves room for.

To export one part of the tree, choose **Export this branch…** from a
position's row menu. A CSV holds the Hierarchy sheet alone; Excel also has the
Locations sheet.

Items built from a product's design are on a sheet of
their own, **Built items**: every position of each one, with its counters and
their last readings. Type new readings there and import the file to record them.
A built item's row is found by its **ID**, or by a **Path** that starts with its
name or its serial (`FL-03 > Mast`), on that sheet or on Hierarchy. An import
records readings on a built item and nothing else: its parts, names and classes
come from its design, so change them there. The export leaves out the designs
themselves, tasks, failure modes and history.

## If you have all of Reliafy Maintenance

Accounts with all of Reliafy Maintenance have more tabs in the Explorer and more on each
page. These parts of the tree need it.

### What's here and below

Pick any row, at any level, and its **Summary** says what the row itself is
(its class, what's fitted, where it is), then **Here and below**: how many
positions and fitted items sit below it at every depth, and how many tasks,
failure modes, models and failure reports are on it and below it. Hover over
a count to see how many are the row's own; choose one to open the tab that
lists them, each row there saying where it lives. With the Explorer opened on
one asset, only that asset is counted. Stock isn't added up: a spare held for
several positions would be counted more than once.

### Which positions back each other up

With like parts inside (Motor 1 to Motor 8, or positions of one class),
**Directly inside** offers **Redundancy…**: say which back each other up (any 7
of the 8 motors, or a pump on duty and one on standby). It opens beside the
Models tab's table, where an RBD built from what's inside takes the sets.

When you add a position (or **Add several…**) next to one that looks like
it, and neither is in a set, a line under the new row asks **Backs up
Controller?** with **Either will do**, **Standby** and **No, both needed**.
Each answer is saved as a redundancy set (the last as one where every one is
needed, shown as **All needed**), so you aren't asked again and the RBDs built
from the tree match. **×** leaves it unanswered for now. With three or more
alike, **Redundancy…** beside the answers says how many are needed.

### Counters

Parts whose life is counted in use (hours run, landings, starts) take their
age from a counter. One counter on the whole asset (a generator set's run
hours, an aircraft's flight hours) ages every part on it, so you don't need one
per part: on the asset's **Summary**, under **Counters**, press **Add a
counter…**. A position's **Summary** has the same under **Measurements**, for a
counter of its own (a position's own page has **Add a counter** under
**Measurements** too, and its dialog takes an optional **First reading** and the
day it was **Read on**, saved as the counter's first reading). It asks what it counts (running hours, flight hours,
landings, starts, cycles, km and so on, starting on the unit the lives there are
in; running hours and flight hours are the same clock) and its first reading: the value on a day, 0 on
the day a new unit went in. Type numbers as 2,900 or 2900. It says which parts
it ages: every part here and below with a life model in that unit, unless one
has a nearer counter in the same unit, and names any part whose life is in
another unit that no counter ages yet ("Gear leg 1 has a life in landings: add
a landings counter too").

Each part's **Summary** then shows its age under **Life model**, in its life's
unit and read on the counter that counts it ("Age now: 400 flight hours, from
Airframe flight hours on Survey aircraft"). A part with no counter of its own
says which of the asset's counters it's counted on. An item's own hour meter
(added on the forklift built from a product, say) ages the parts inside it the same
way, for as long as that item is the only one its place has held.

For later readings, or earlier ones from a logbook, press **Readings…** beside
the counter: give the value and the day it was read (today or any day before),
then **Add reading**. Its history is listed under it, newest first. A wrong
reading is never changed in place: **Correct…** or **Void** it from its **⋯**,
with a reason, and the original stays listed, struck out.

A position's hour meter (or any counter of use) can come in from Excel too: put its
unit in **Counter** (hours, cycles, km), the meter's **Reading** and the
day it was **Read on** (blank: the day you import). A position with no
counter in that unit gets one, read by hand, with that reading. A **Reading** later than its
counter's last goes on that counter; the same reading again changes nothing, and an
earlier one is left alone (the preview says so).

### Item classes

The Explorer's **Classes** arrangement goes by the class of the item fitted, not
the position's own class. Positions with nothing fitted, or an item with no
class, are under **No item class**; its Summary lists the position classes they
have, each a link to that class's page.

An import makes the item classes the file names, and an Excel export has a Classes sheet.
An item class nobody uses any more (one an import made by mistake, say) can be
retired: on the Explorer's **Classes** tab switch on **Show all classes**, then
under **Item classes** choose **Retire…** from the class's **⋯**. It's greyed,
with the reason, while items, parts or classes inside it still use it. A
position class needs nothing: it goes when no position has it.

### More on a position

- The Explorer's **Models** tab (**Life models**): life models on positions.
- The Explorer's **RCM** tab: decide what to do about each way a position can
  fail.
- **Maintenance → Orders**: the work raised on your positions. With work management on, a
  **Replace…** is recorded as a work order closed with a replace action, and a new item starts
  the position's tasks again too.

## Where to go next

- [Score failure modes as an FMEA or FMECA](/guides/fmea-on-your-asset-tree): say how
  each position can fail, and rank what matters.
- The Explorer's **Failure reports** tab: record what failed, and what was done about it.
- [Fit your first model](/guides/fit-your-first-model): turn the lives in your records
  into a life model.
