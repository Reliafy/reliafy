---
title: "Products and the items built from them"
task: "How do I keep a product's design (its structure, FME(C)A and parts list) and see what happens to every item built from it?"
category: "Maintenance strategy"
prerequisites: "Reliafy Maintenance."
order: 28
# Reliafy Maintenance is operators-only for now: this guide is linked from the
# Products page and stays out of the index until Maintenance opens.
hidden: true
---

A **product** is something you design and build: a packing machine, a gearbox, a
control panel. In Reliafy a product is its design: the **functional
structure** (what each part of it does, with its FME(C)A and RCM) and the
**part** it is, whose bill of materials is the product's parts list.

An **item** is one serial-numbered thing built from a product. Building an
item copies the product's functional structure into the item's own tree and
fits the item at its top, so each item keeps its own fitments, readings and
failure reports.

An item also gets its product's **life models**, **redundancy sets** (any 7
of 8 motors, a standby pump) and **missions** (a spraying day, with the
blocks each phase doesn't need). Each built item's mission starts **As
today**, so it answers for that item at its own ages: open the mission on
serial 0007 and you get 0007's chance of tomorrow, not the brochure figure.
They follow the design: change a set or a mission on the product and every
item gets the change, unless you've edited that set or mission on the item.
Your edits on an item are never overwritten, and a mission you delete there
stays deleted. A product's mission lists the items built from it, and each
item's mission links back to the product's.

## Make a product

On **Products**, press **New product**: give it a name and, if you have one,
its part number (a new part in the catalogue) or a part already there. Then
build its functional structure under it, one position at a time, as on the
asset tree. A top-level tree with no items fitted can become a product too.

## A product's page

A product's page is its design's tree, laid out like the asset tree on
**Assets**: the tree on the left, the panel about the row you pick on the
right. A design is not an operated thing, so nothing is done to it: its rows
have no signals, stock, work or due dates, and no failure report is filed on
the design itself. Its tabs (on a narrow screen, the ones that don't fit are
under **⋯** at the end of the row):

- **Summary**: on the product's own row (the top of the tree), its facts
  (revision, part, positions, items built, open failure reports), then:
  - **Built items**: the items built from it, with **Build an item…**: give
    the serial, the revision and the day it was built (or tick **Date
    unknown**; until you do, **Check** stays greyed and says so beside it),
    check the positions it will make, then build. For several built on the
    same day, give their serials one per line, or a run such as *ET4-001 to
    ET4-004* (up to 50 at a time). The item is
    fitted new on that day, so its age and its tasks count from it. The
    list says **build date unknown** for one built with Date unknown, until
    you correct the date on its tree.
    A serial opens the item's own tree, with its hours and missions; **Its
    details** opens its nameplate, notes and documents.
    To fit its parts, open the built item and use **Fit every empty
    position…** on its Summary: a new item in every empty position, on the
    date they went in (the build date to start with).
  - **Meters**: what each item counts, such as an hour meter on the whole
    item or one on its engine. **Add a meter…** asks where it goes and what it
    counts. Every item built from then on has it, with no reading yet. An item
    built already gets the counter with the first reading you type for it below.
    **Remove…** in a meter's **⋯** takes it off the design; the items built keep theirs.
  - **Readings**: every built item's meters in one table, the items down and
    the meters across. Type what each one reads and the day it was **Read on**,
    or paste a block from a spreadsheet: each row goes by serial when its first
    column has them, and each column by part when its first row names them, in
    any order; otherwise it fills right and down from the box you paste in. **Save
    readings** records them all, or none while one needs putting right. The
    whole item's meter ages every part with no counter of its own.
  - **Failure reports on the built items**: every report on the items built
    from it, with the item and the place in the design. A report is filed on
    an item's own tree, not on the design.
  - **Bill of materials**: the parts list: the product's part and what it's
    made of, as designed, with the quantities rolled up (no stock: stock is
    kept for assets). **Change it…** opens the part's page. **Export CSV**
    gives every part with its level, how many go into one, its cost and what
    the design's tasks use of it in a year: the start of a provisioning list.
  - **Analyses of this design**: the product's RBDs, **Make an RBD from this
    structure**, and a reliability prediction from its parts list. The RBD's
    blocks take each position's model in use (or its class's, or its
    parts-count rate; a part made of others becomes a sub-system). Where
    there's nothing to go on, the block has no model, and the diagram isn't
    calculated until you give it one (no life is invented for it). When a
    position's model in use changes, **Make a new copy** and **Rebuild** take
    the new one, inside sub-systems too. Parts that look alike
    (names that differ only by a number or letter at the end, such as
    Controller and Controller 2 or Pump set 1 and Pump set 2, the same class,
    or the same part fitted) and aren't marked as backing each other up are
    asked about first: **Every one needed**, **Fewer will do** or **Duty and
    standby**. The same question comes before **Make a new copy** and
    **Rebuild**. Every answer is saved on the tree as a redundancy set
    (**Every one needed** as one where all are needed), so the tree and later
    builds agree and you aren't asked again. To add a backup to a part, use
    **Add a backup…** on its row menu: it copies the part beside it (with what's
    inside it, its class and its life models) and saves the set in one go, with
    **Undo**. A part added next to one that looks like it gets a line under its
    row in the tree: **Backs up Controller?** with **Either will do**,
    **Standby** or **No, both needed**.
- **Maintenance**: the design's maintenance programme. **Tasks** lists every
  task in the design; **What it needs** shows what each one needs to be done
  (labour, tools, spares, consumables, method), added up. Its tasks are
  packaged into visits on the items built from it, not on the design, so a
  design has no **Packages** or **Forecast**. An item built later carries
  copies of the tasks with what they need. Changing a design task's interval
  doesn't change the copies by itself: the page offers the new interval to
  them, naming each built item ("Apply to Plate heat exchanger on HX-0451"),
  or **Not now**.
- **RCM** and **FME(C)A**: the design's maintenance programme and its failure
  modes, with everything the RCM on **Assets** has: functions, functional
  failures, failure modes, decisions and their tasks. The items built from it
  carry the programme out.
- **Models**: the models on the design's positions, with the missions flown on
  each as rows under it.
- **Field reports**: on the product's row or any position in its design, the
  reports raised on the items built from it at that position and below, open
  ones first, each with the item's serial. Pick one to open it beside the tree.
  **Report a problem** asks which item (serial) it happened on, then files the
  report on that item's tree. If no items have been built yet, build one first
  with **Build an item…** on the product's Summary.

**Delete…** (in the product's row menu in its tree, or the bin on its row in
Products) deletes the design and everything inside it. Items built from it stay. Its
history stays, and **Undo** in the message that follows brings it back.

The items built from your products are on **Assets** too: open **Items of your
products** at the end of the list, or search for a serial. To delete one, choose
**Delete…** from the **⋯** menu on the item's page. An item still at the top of
its own tree takes the tree with it. One fitted anywhere else, or with open work
orders, can't be deleted until you take it out or close them; the dialog says
which. Nothing is erased: its history stays, and **Restore** on its page brings
it back with its tree.

## Physical layout

A product has a physical layout as well as a functional structure: where each
part of it sits (the motor end, the control cabinet). On the product's page,
switch the tree from **Positions** to **Locations** to see it.

- **New location inside** the product (the tree's last row) adds a place at the
  top of its layout; a location's row menu adds one inside it, renames, moves or
  deletes it.
- To place a position, open its full page (**Open the full page** in the
  **⋯** menu at the top right of its panel) and set its **Location** to one of
  the product's locations. The positions inside it are there too, unless they
  say otherwise. The ones not placed yet are listed last.
- Deleting a location keeps the positions placed there: they just have no
  place in the layout until you give them one.

A product's locations are part of its design, never assets: they don't show on
**Assets**. An item built from the product carries a copy of the layout, its
positions placed the same way. The copy is wherever the item is kept, and moves
with it.

## Items

Each item has its own page: open it from the product's **Items built** table,
or from the item's row in the **Explorer** under **Assets**.

## Not yet

Applying a change to the design to items already built, revisions beyond a
label, and variants come later.
