---
title: "Build a reliability block diagram"
task: "How do I model a system of components and get its overall reliability?"
category: "Reliability block diagrams"
prerequisites: "Non-repairable models for the components — either saved fits or parameters you can type in."
related_href: "/systems/b"
related_label: "Open the RBD builder"
order: 10
---

A non-repairable model tells you about one component. A reliability block diagram tells you
about the **system** those components make up — and the answer is frequently not
what people expect, because reliability composes in ways intuition handles badly.
Ten components in series, each 99% reliable, gives a system that's 90% reliable.
Two in parallel, each 90%, gives 99%. An RBD makes those interactions explicit.

The important thing to understand up front: an RBD is about **logical
dependency, not physical layout**. Blocks go in series if *both* are needed for
the system to work, and in parallel if *either one* is enough. Two escalators
next to each other in a station are in series on the diagram if you need them
both, and in parallel if one alone can carry everyone. Draw the logic, not the
building.

## Laying out the diagram

Open **Modelling → System models → RBDs → New diagram**. Every diagram runs from an **input** node to an
**output** node, and the system works whenever there's a complete path between
them.

Everything for laying out the diagram is in the one toolbar above the canvas.
A new diagram first asks what its times are in, just above the canvas: hours
unless you pick another unit (days, years, cycles…). You can change it any time
in the diagram's settings (below).

**+ Add block** at its left (the blue button) adds a component, a junction, a
voting node or one of the other block types, and wires it in for you, whatever
the type: on a new diagram between Input and Output, after the block you've
selected, on the connection you've selected, or otherwise last in series,
just before Output. A new component opens straight away for its name and its life;
press `Esc` to leave it empty and fill it in later. (A right-click on the canvas
offers the same list and drops the block where you clicked, unconnected.)

There are three ways to connect blocks yourself. Drag from one block's dot to
another's; select two blocks and press `C` (below); or right-click a block and
choose **Connect to**, then the block to draw the line to. On a phone or tablet,
tap one block's dot, then the other's. While any block isn't connected, a line
under the canvas says so and names these ways. Series is a straight chain;
parallel is two blocks that both branch from the same predecessor and both
feed the same successor.

**+ Add block** can do more of the wiring for you. Select a block first and its
menu starts with four choices, next to that block:

- **New block after it (in series)** puts a new block between that block and
  whatever it fed.
- **New block beside it (in parallel)** puts a new, empty block beside it: fed
  by what feeds it and merged with it through a junction, so one of them is
  enough. Give it its own model. This is how you build two different trains
  side by side.
- **Copy of it beside it (a separate unit, in parallel)** does the same with a
  copy of the selected block (its model and settings, named "Pump 2"), for
  another of the same. The copy is a separate unit that fails on its own. Beside a
  block that feeds a vote, the copy joins the vote: a spare forklift turns 4 of 5
  into 4 of 6.
- **Repeat it elsewhere (the same unit)** draws the same unit again, marked ↺,
  for you to wire in where it appears again: one power supply feeding two
  pump trains is drawn once in each train. It works or fails in every place at
  once, so the supply is counted once. A copy there would count two supplies
  and make the system look more reliable than it is. The check asks when two
  blocks with the same model and the same name (or the name and a number, as in
  "Power supply 2") sit on parallel paths, with **Make it a Repeat block** and
  **They're separate units** buttons. Names that differ by a unit letter or
  number ("Pump A", "Pump B") are taken as two units and never asked about.

**Like blocks in series:** when blocks named as units of one item ("Pump 1",
"Pump 2") or one labelled duty, standby or spare sit one after another, the
check asks whether all of them are needed. If either one can do the job, put
them in parallel (or use a standby or voting node). If both must work, press
**Both needed** (**All needed** for three or more) beside the warning: they
stay in series and the check doesn't ask about them again.

Select a line of blocks joined one after another and **New block beside them**
bypasses the whole line. Select a connection and **Insert on this line** splits
it. A connection never fails, so there's nothing to put beside one.

**A vote over several blocks:** select the blocks (`Shift`-click each, or drag a
box round them), then choose **+ Add block → Voting node over the 3 selected…**
and set how many must work. The selected blocks become its branches, side by
side, each fed by what fed them, and the vote feeds what came after them. That
works on blocks + Add block laid in series too: three transmitters in a row
become a 2 of 3 vote in one step. **Junction joining the selected** does the same
with any one branch enough.

Dragging every link gets tedious once a diagram grows, so there's a shortcut:
**select two or more blocks and press `C`**. Blocks are grouped into columns by
position and consecutive columns are wired together — so a block and the two
stacked to its right become a fan-out into a redundant stage, and box-selecting
a whole region wires its stages in one press. Links that already exist are left
alone, so pressing `C` twice does nothing the second time.

When several branches converge and then fan out again, wiring every branch to
every successor gets messy. **+ Add block → Junction** drops in a dot that
merges them: everything feeds the junction, and the junction feeds what comes
next. A junction is perfectly reliable and changes no number in the results — it
only tidies the wiring. (It's the voting node with n = 1, so any one branch is
enough.)

![A pump station diagram: input, controller, redundant pumps, output](/guides/img/rbd-01-builder.png)

The diagram's own settings are behind the button beside **Undo** and **Redo**,
which shows them at a glance (for example "Hours · Non-repairable"). Open it to
set the **Time unit**: pick one from its list or type your own. Everything in
the diagram should share one time base. A block whose model was fitted in
another unit of time (days in an hours diagram) shows its figures in that unit
and is converted for the results. A model in a measure of use rather than time
(cycles, landings or starts in an hours diagram) is counted by phase: give the
diagram a phased mission and type each phase's landings or starts in its box (see
[phased missions](/guides/phased-missions)). For answers over time on the
Calculator, a block can instead have a **usage rate** as a fallback (open the
block: for example "Cycles per hour: 30", so 3,000 cycles at 30 an hour is 100
hours). Until one of these is set, the block is flagged ("! count cycles on
phases") and no number is worked out: Reliafy never reads cycles as hours. A new diagram asks its unit, and whether a block that fails **Stays failed** or **Is
repaired**, above the canvas. **Kind** says what the diagram is: **Non-repairable** (reliability over
time, this guide), **Repairable** (availability) or **Network**. The **Safety
function** switch is there too. The **⋯** menu at the right of the
toolbar holds the rest: costs, crews, phases, downloads, and **Auto-arrange** to tidy the
layout. (The **⋯** beside the page's title has other actions: rename, download, delete.)

To change several blocks at once, select them (Shift-click, or `Ctrl+A`, `⌘A`
on a Mac, for all) and press **Edit … together**. Right-click one block and
choose **Edit all … like it together** for every block with the same model.
Each block keeps its name.

Six or more identical blocks wired the same way are drawn as one box ("Taxi 1 to Taxi 20, × 20"), so 17 of 20
reads as a small diagram. What you do to the box is done to all of them, and right-click adds one more or takes
one out. **Show all 20**, on its right-click menu or in **⋯**, draws each block again, to give one its own model
or settings; **Show the 20 as one** goes back. Only the drawing changes: every block is still in the diagram,
saved and calculated on its own.

## Saving and undoing

Press **Save…** once to name a new diagram. From then on it **saves itself** a
moment after each change, and the toolbar says **Saving…**, then **Saved**. If a
save doesn't go through (you're offline, say), it says **Couldn't save** with a
**Retry**; your changes stay on the canvas. A half-built diagram saves as it is:
the check (below) says what's left to do, but never stops a save.

Because every change is kept, **Undo** (`Ctrl+Z`, `⌘Z` on a Mac) and **Redo**
(`Ctrl+Shift+Z`) are the way back, from the buttons beside **+ Add block** or
the keys. They step through every edit you've made since you opened the diagram
(they don't go back past that, and a reload starts afresh). An undo is saved too.
**⋯ → Save as new…** makes a copy under another name and opens it. Do that before
a change to keep this diagram as it was.

Autosave starts once a diagram has been saved and named: until then the menu
reads **Autosave ✓ (starts after the first save)**, and **Save…** is the way to
keep it. Prefer to save by hand? Turn off **⋯ → Autosave** (or **Settings → Editing**;
it's one setting for all your diagrams). The toolbar then shows **Save** and
**Unsaved changes**, and Reliafy asks before you leave with changes not saved. A
sample or shared diagram never saves itself: **Save a copy…** makes it yours.

To delete a diagram, use **Delete…** in the **⋯** menu at the top right of its
page (beside **Rename…** and **Share**), or the same entry on its row in the RBDs
list. It asks first, in the page. A mission's own RBD, kept after its position
was deleted (so an undo can bring it back) and no longer on the RBDs list, can be
deleted this way too. A shared diagram or a sample reads **Remove from my
view…** instead.

For a big diagram, press the **Full screen** arrows near the toolbar's right end
(or press `F`). The toolbar and canvas then fill the screen, and everything
works as it does on the page, block dialogs included. The diagram's name and
whether it's saved stay in the toolbar. **Exit full screen** (or Escape) takes
you back, with the diagram just as you left it. The results tabs stay on the
page.

## Giving blocks their non-repairable models

Double-click a block to open it. **Name** comes first: call the block what your
report will call it (a tag, or "Feed pump A"), because every result names the
block by it. To rename without opening the block, select it on the canvas and
press F2, or right-click it and choose **Rename**.

Then set its non-repairable model, as a **Mean** life, as **Type parameters** or as a **Saved
model**. The two sources are both legitimate:

- **A saved model** — a fit from your own data. Best when you have it.
- **Type parameters** — type a distribution and its parameters directly. This is how
  you use a handbook value, a vendor figure, or a researched estimate, and it
  means you can build a useful diagram before you have failure data for
  everything in it.

You don't need data for every block to get value out of a diagram. A model built
from typical values still tells you where the weak points are.

### Wear blocks: a measured wear to a limit

A part that fails when its wear reaches a limit (a floor coating worn by 3 mm, a brake
lining) can be a **Wear** block. Choose how it wears: **Only grows** (a gamma
process: shape per unit of time α and rate per unit of wear β; its mean wear is
α ÷ β a unit of time) or **Can dip** (a Wiener process: drift μ and spread σ).
Give the wear limit and, if you like, its unit and a new part's wear. Under
**As of now**, choose **Measured wear** and type today's reading: its life is
then the time its wear takes to climb from that reading to the limit, whatever
its age. Fitted the wear already? **From a saved model** takes a gamma or
Wiener process saved on the [Degradation page](/guides/degradation-modelling):
its numbers fill the fields, and the block follows the model when it is
refitted (change a number to use your own instead). A workshop floor's coating with 2.1 mm of its 3 mm worn away, wearing 0.25 mm a year on average,
has a 98.7% chance of the next year; by its 10 years alone it would
look worse than it is. A wear block in a unit of use (tonnes) runs in a phased
mission whose phases count that unit, so a busy month wears it faster.

### Degrading blocks: stages of lower output

Some parts don't go from working to failed in one step. A pump runs at full
output, then at half output once it's worn, then fails. In the block's dialog,
tick **Degrades in stages**. Each stage gets its **Capacity in this stage** (100
for full, 50 for half, or the real output) and **How long it stays in this
stage**, picked like any block's life: a mean, parameters or a saved fit.
**Add a stage** adds another, up to six. The block fails when its last stage
ends.

The Calculator's reliability, MTTF and B-lives count the whole path, worked
out exactly. A pump at full output for a Weibull time (scale 1,000 hours,
shape 2) and then at half output for a mean of 500 hours has an MTTF of 1,386
hours, and a 68.5% chance of still running at 1,000 hours. The **Production**
section counts each stage at its own capacity: at 1,000 hours that pump is at
full output with chance 36.8%, at half with 31.7%, and failed with 31.5%. The
stages give the block its capacity, so the dialog hides the block's own
capacity. In a repairable diagram a repair puts it back to stage 1.

A part that can also recover (half output back to full after a clean) isn't
a degrading block: its stages only go one way.

### One-shot blocks: a chance per demand

Some parts don't wear out with time: they work or fail each time they're called
on. An igniter, a squib, a parachute, a relay. Others come with a reliability for the
mission and no life behind it ("98%", from a supplier). Choose **Fixed reliability** in the block's
model and give its **Chance it works** as a percentage (99.8 for 99.8%;
a value of 1 or less asks "Did you mean 99.8%?" and waits for your answer), or pick a per-demand
model fitted from test counts (see [one-shot devices](/guides/one-shot-devices)). If your
figure is a chance of failing (a PFD of 0.05%), choose **Fails** and type it as it is.
Then say how often it's **Called on**:

- **Once, or for the mission** (the default);
- **A number of times**: it must work every time, so its chance is raised to that
  power (99.9% at each of 30 openings is 97.04%);
- **At a rate**: 12 a day, say, so over *t* its chance is 0.998^(12 t / 24 h);
- **Once per…** landing, start or cycle: in a phased mission, each phase's count
  of it is the block's demands there. A boiler's light-up (97% a time) called on
  once per start takes the 5 starts a week's phase counts: 0.97⁵ = 85.9%. A phase
  can still set its own demands for the block, and with nothing counting starts
  it is called on once.

When every block is one-shot there is no running time to set: the Calculator
gives one reliability, with no chart and no mean life.

A one-shot block's chance doesn't change with the mission's length, so it is
never turned into a failure rate. A block in series with a one-shot never fails
for ever, so the Calculator shows no mean life (MTTF) for a system that could
keep working once its demands are past.

A per-demand model keeps its bound: the Calculator's answer adds **At least …
(90% one-sided lower bound)**, with each fitted one-shot at its own upper chance
of failing from the test counts and every other block at its point values.

A changeover switch that only acts when a standby spare is switched in belongs
in the standby group's **Chance a spare starts** (multiply the spare's chance by
the switch's), not as a block in series: in series it is charged on every
mission, even when no changeover happens, and the check says so.

One-shot blocks are for non-repairable diagrams. In an availability diagram a
demand that fails is a standby spare's chance of starting.

## Beyond series and parallel

Plain series/parallel covers a lot, but real systems need more, and the canvas
has block types for the common cases:

- **Voting node (MooN)** — k-out-of-n voting: the system needs at least *k* of the *n* branches
  feeding the gate. Three sensors where any two must agree is a 2-of-3. You set only *k*
  (it starts at 1); *n* is the branches you wire into it. A node that needs more than are wired in
  can't be calculated, and one that needs all of them (2 of 2) adds no redundancy, so it says so
  and offers **Make it 1 of 2**: on the node, in its dialog, and beside the warning on the
  Calculator. An unnamed node reads "2oo3" with "2 of 3 must work" under it. A node
  that needs only 1 is drawn as a small dot, a **junction**: point at it to see "any 1 of 3 must
  work", and double-click it to set how many must work.
- **Standby group** — spares that sit dormant (cold, the default) or lightly
  loaded (warm), or run all the time (hot), until switched in. The risk here is the *switching*: the
  **Chance a spare starts** is 1 (every spare starts) until you set it, and 0.95–0.99 is
  typical for generators and pumps. A spare that fails to start is skipped and
  the next one is tried, on cold, warm and hot standby alike.

  Two pumps already drawn? Select them and choose **+ Add block → Standby group
  of the 2 selected**: they become one standby block in their place, wired as
  they were, the first one clicked on duty and the rest its spares, each with
  its own life (on a repairable diagram, all on the duty unit's life and repair
  time).

  Set it up the way the plant runs it. **Units running** is how many must run
  at once (2 running and 1 spare is a 2-of-3 duty/standby train), and a warm
  spare's **Dormancy factor** is how fast it ages while it waits (0.3: at 30%
  of the running rate). The dialog says the arrangement back in words, such as
  "2 running, 1 warm spare ageing at 30% while waiting". Under **Units that
  differ** you can give any unit its own model: an older duty pump, or a
  smaller spare. Spares are switched in in the order listed.

  The dialog also says how the block is worked out. Nearly every arrangement
  is worked out without simulating, free: cold, warm or hot spares, any number
  running, and units that differ. The exception is a block with many units
  that all differ, for example four running with six spares that each have
  their own wear-out model. The dialog says so in plain words
  and offers **Simulate this block** (Pro). Calculate then estimates the
  block's reliability from 200,000 simulated lifetimes. The result says which
  blocks were simulated and how close the estimate is.
- **Series (n identical)** and **Parallel (n identical)** — a shorthand for *n* identical units, so you
  don't draw twenty identical blocks by hand. Adding one asks how many units (*n*, 2 to start
  with); change it later under **Identical units (n)** in the block's dialog (double-click it), or
  right-click › **Set count (n)…**. The block shows ×*n*. To give one unit its own model, or to put
  the units in a common-cause group, right-click › **Split into n blocks**: the units become blocks
  of their own, wired the same way, so the answer doesn't change. A parallel block's units then
  meet at a junction dot: for a 2-of-3, double-click that dot and set it to need 2.

  For a 2-of-3 of identical units from the start, add **Parallel (n identical)** and set **How many
  must work** to 2. The three units go in as blocks of their own, joined at a vote, and you type
  their name and model once for all three. Double-click the vote to change either number later:
  **units needed**, and **units in all**. More units go in as copies wired the same way; with
  fewer, the last ones come out.
- **Sub-system** — embeds another saved RBD as a single block, so you can build
  a diagram of pumping stations where each station is its own diagram. On a repairable
  diagram the sub-system must be repairable too ([how it's worked out](/guides/repairable-availability)). **Select a saved RBD**
  lists your diagrams newest first (or by name), each with its **Kind** (Repairable or
  Non-repairable); type to filter, then pick with the mouse, or with ↑ ↓ and Enter. On a
  repairable diagram the non-repairable ones are greyed out, with the reason under the name.
- **Load-sharing** — units that split a common load, where survivors get
  stressed as others fail. Covered in its own [guide](/guides/load-sharing).

There's also **common-cause grouping**, for redundant units that can fail
together from a shared cause — the correction that stops parallel redundancy from
flattering you. That has [its own guide](/guides/common-cause-group), and it's
worth reading if you're relying on redundancy for anything that matters. When
you select two or more redundant blocks (or split a parallel block), a
**Common-cause group** button appears above the canvas; its **?** says what it
does. It's optional: nothing changes until you make a group.

## Check before you calculate

The diagram is checked by itself a moment after each change, and the answer
sits at the right of the toolbar: **✓ Valid**, or the number of problems or
warnings. Click it for the full check. This is a genuine structural check, not a
formality: it will tell you if the diagram has a loop, if blocks aren't wired to
anything, if a component is missing its non-repairable model, or if a k-of-n
setting leaves no path through the system at all. It also tells you whether the
diagram can be solved in closed form or needs simulation. **Check again** in the
list runs it on demand.

Blocks with no life model are listed together, **These blocks need a life
model**, each name a link that opens its model. Nothing is calculated until
each has one: Reliafy never invents a life for a block. A block that never
fails (a frame, a pipe) can be marked **Working** under **Status** instead.
A block that uses a saved model always takes the model as it is now, so
refitting the model updates every diagram that uses it.

Fix anything it reports, then switch to the **Calculator** tab and press
**Calculate**. For the sample pump station (a controller in series with two
redundant pumps) the MTTF is 849 hours and the B10 life 318 hours.

## Start from today: As of now

By default every block starts new, so the results describe new equipment. For
a system already in service, tick **As of now** (*from today's ages*) beside
**Calculate**. A table lists the blocks, each with a **State now**: **New**,
**Running** with its age (in the diagram's unit), or **Failed**. Press
**Calculate** and the curves, MTTF, B-lives and importance run from now: the
remaining life of the system as it stands today.

On a diagram built from the asset tree, each block's age is read from the item
fitted where it stands, and the source is written under the block's name (its
hours counter, its duty, or the time since it was fitted). A block with no age
says why (*No age: this block stands for no position on the tree. Enter its
age.*), so nothing is quietly taken as new. An age you type yourself is never
overwritten.

The result says what it assumed, block by block. Blocks still left as **New**
are named (*Taken as new (no age given): …*), and if every block was left new
the result says these are the figures for new equipment, not an answer from
today's ages.

For the whole job (the chance the system lasts the next season as it stands,
compared with new, and with a part failed), see [the chance a system lasts from
the equipment you have today](/guides/rbd-as-it-is-today).

## Reading the results

You get the system reliability curve over time, the **MTTF**, and system
**B-lives** (B10 is the time by which 10% of systems have failed) — the same
quantities you'd get from a single fitted model, but for the whole assembly.
Up to four of them lead as tiles (the reliability over the time in **Running
time** first); the rest, with the failure probability and the block count, are
under **Details** below the chart.
The B-lives are solved exactly, so B10 is also the design life at 90%
reliability; at that default target it's shown once, as B10.
Under the tiles, a line says how the figures were found: **Exact** and free
for most diagrams, or **Simulated** with the standby blocks that had no exact
answer named, the lifetimes simulated, and Pro.

Two things are worth more attention than they usually get:

**Importance measures** rank the components by how much each one actually
matters to system reliability. This is not the same as which component is least
reliable — a weak component behind good redundancy may matter far less than a
mediocre one sitting alone in series. Importance tells you where an improvement
would actually move the system, which is the question you're usually trying to
answer. The block with the most to gain is named under the chart; open
**Importance** there for every measure. The ranking can change with time — wear-out blocks overtake
constant-rate ones later on — so it's worked out at the time you type in
**Running time** (a one-year mission, say), or, with none typed, where the
system reliability falls to 90%. The line says which. When the
time in **Running time** isn't the one the table is at (you changed it, or
the box holds the automatic time), a note above the table says so, with a
**Rank at** button that ranks the components at the time in the box.

A saved diagram's shared pages and report sections show it at one time, kept
with the diagram. The first time you calculate at a typed **Running time**
sets it, and a line under the result says which time that is and who kept it
("If you share this diagram or put it in a report, it shows at 1,550 hours").

Once the diagram has a public link, or is in a report, somebody may already be
reading it, so calculating or saving never changes that time. A note beside
**Running time** says so before you press Calculate: "On 1 public link and 2
reports. Shared pages and reports show this diagram at 1,550 hours." To move
it, calculate at the time you want, then press **Show … on shared pages** in
that note. **Share** shows the same time, and changes it there too, before or
after you make a link. A report's section with a time of its own keeps its own.

With a target for that time on the **Targets** or **Design** tab, the answer
says whether it's met and by how many percentage points, and the chart has a
line at it.

With **Confidence band** on, the MTTF, B-lives and design life each get a
one-sided lower bound under the value ("≥ 1,880 hours · 90% one-sided": at
least that long, 90% sure), as on a model's page. So does the reliability
over the time in **Running time**, a chance of surviving: the **Reliability over
the first 1,550 hours** tile shows 95.553% with "≥ 92.264% · 90% one-sided" under
it, and **Details** gives the failure probability with its upper bound
("≤ 7.7% · 90% one-sided", the cautious side of a chance of failing). The shaded band on the curve is
two-sided 90%, and its legend says so. Say a drive train is a bearing and a motor, each fitted to
its own lives, and a coupling from a supplier's MTBF: its B10 life is 2,657
hours, and the B10 tile adds "≥ 1,880 hours · 90% one-sided", because the
bearing and motor fits are uncertain. The coupling, typed in by hand, is held
fixed, and the note under the chart says so.

Blocks on a saved regression model (proportional hazards, accelerated failure
time) and **load-sharing** groups carry their fit's uncertainty too: each draw
takes the regression's coefficients and baseline from its fit, evaluated at the
block's own covariates or the group's load. Blocks on one regression share each
draw. A diagram with a load-sharing group uses 200 draws, as each draw rebuilds
the group. A **condition and life** block is held at its unit's prediction (drawing
a joint model would take too long), and so is a regression with no parameter
covariance (a Cox model); the note under the chart names each block held fixed
and why. **B-lives and reliability with
intervals** under the chart gives the same bounds for any B-lives you type (B1,
B10, B50 by default) and for the reliability at chosen times, which gets a
one-sided lower bound too (at least this likely to survive).

The values themselves are exact. Each bound is read off 1,000 draws of the
fitted models' parameters, each draw worked out exactly, so a bound can move a
little from run to run with another seed. A block on a constant rate
(exponential) fit is drawn from the exact bounds its model page gives, so on its
own it has the same bounds in the diagram as there. Like the band, it's free. The band starts on
when every block uses a saved model (a fit, a Bayesian update or a library
record) and the diagram has 20 blocks or fewer; otherwise it starts off. Either
way, every result says in one line under the answer which bounds it has, or why
it has none (the band is off, or the blocks' models were entered by hand, so
there is no fit uncertainty to carry through).

A failure rate typed into the λ box that looks like an MTBF (1,250 per hour,
a mean life of 0.0008 hours) is pointed out as you type, and **Save block**
asks once before keeping it. Closing the block's window with Escape, **Cancel**
or the ✕ after typing in it asks **Discard the changes to this block?** first:
**Keep editing** goes back to it. It isn't refused: a rate above 1 is right in
days or years. A block on a Bayesian update follows its model page's curve and
adds its own range of plausible parameters, so the band is then a *credible*
band (or "confidence and credible" when the diagram has both kinds of block),
and the note under the chart says so.

**Parts in series**, under the chart, is the working behind the answer: each
block every path goes through, or group of blocks side by side, with how many of
it must work and its reliability at your **Running time**. Where the group's units are alike,
**One unit alone** is the reliability of one of them by itself, so you can see what the
redundancy adds. The parts multiply to the system's: 90.48% × 84.52% × 91.33% = 69.85%. It isn't shown where they wouldn't: a
block drawn in two of the parts, or a common-cause group across them.

**Compare with other designs**, under the results, puts this diagram beside
other saved non-repairable designs. Choose one and it's compared at once: the
reliability at your **Running time**, MTTF, B10, B50 and single points of failure
for each, the blocks that differ, and the reliability curves on one chart. With a
target for that time on the **Targets** tab, each design says whether it's met and
by how many percentage points.

**Path sets and cut sets**, under the chart, says how many there are and names
any single point of failure; open it for the lists. **Minimal cut sets** are the smallest groups of components whose combined failure
takes the system down. A cut set of size one is a single point of failure, and
seeing them listed explicitly is often the most immediately useful output of the
whole exercise. A block drawn with copies (×2 in parallel, a standby block, a
load-sharing group) is one node of the diagram, so it can make a cut set of one
on its own. The list names it with the failures it takes (for example "Fan (needs
2 failures)") and orders the sets by that count, and it isn't counted as a single
point of failure, since one copy failing doesn't take the system down.

![System reliability results with importance measures and cut sets](/guides/img/rbd-02-results.png)

### How much of the time is it up?

Reliability answers "will it last the mission?". If you repair what fails, the
question is usually how much of the time the system is running. **Availability
with repairs**, under the results, answers that for the diagram as drawn (a
mission's diagram, or one built from the asset tree, too): click **Calculate
availability** and it shows the availability over the period (98.7% over a
year, say), the long-run figure and the downtime over the period (about 114
hours), with the blocks that drive the downtime listed under them.

Each block needs a **mean time to repair**. The **Repair times** table shows
where each one came from: the block's own repair time, the outages in the
diagram's outage history, or the maintainability prediction of the position the
block stands for. A block with none says **None yet**, and nothing is worked
out until you type one (in hours) — a repair time is never guessed. Type over
any of them to try another figure; **Keep them on the blocks** saves what you
typed with the diagram. Redundancy stays as drawn: parallel paths, k-of-n
votes and standby groups each keep their spare running while one is repaired.
Where the positions have planned work on their tasks, the answer is the
achieved availability, with repairs alone (the inherent figure) beside it.
**Over** sets the period (a mission's length, or a year, by default).

The other tabs ask other questions of the same diagram: **Fault tree** draws it
as a fault tree (a Series or Parallel (n identical) block is drawn as its *n*
units under an OR or AND gate) and saves the picture (PNG or SVG) and the cut sets (CSV), with
nothing saved first, **Design** works out how many copies of each block give the most
reliability within a budget (the total cost of the whole design; it shows what
the diagram as drawn costs and how much more the budget allows) or reach a
target at the least cost, **Targets** sets a reliability target for the
whole system and works out what each block needs to meet it, and **Outage
history** checks the diagram against the outages it really had (see
[checking a diagram against its outage history](/guides/outage-history)).

## Take it with you: a picture, or Python

**⋯ → Download picture** saves the diagram as it's drawn, every block whether in
view or not, on white under its name: PNG for a report or slides, SVG to print
or edit (in the toolbar's ⋯). It works before the diagram is saved too.

Once a diagram is saved, **⋯ → Download as Python** gives you a
standalone script that rebuilds the same diagram with the open-source
[SurPyval](https://github.com/derrynknife/SurPyval) and
[RePyability](https://github.com/derrynknife/RePyability) libraries and runs the
same calculation on your own machine — reliability, MTTF and importance for a
non-repairable diagram, steady-state availability and the availability
simulation for a repairable one. It's free on every plan, works for samples and
diagrams shared with you, and appears on public links too. Each block is one
commented variable, so the script doubles as a readable record of the model for
a report, a thesis appendix or a colleague without an account.

Install the two libraries (RePyability goes in with `--no-deps`, so pip can't
swap in a different SurPyval) and run the file. The script's header
lists the exact commands for the versions Reliafy runs:

```
pip install "surpyval==0.36"
pip install networkx tqdm
pip install --no-deps "git+https://github.com/derrynknife/RePyability.git@v0.23"
python my_diagram.py
```

The script downloads the last saved version of the diagram. A block the script
can't rebuild on its own — one using a fitted proportional-hazards,
non-parametric or load-sharing model — is left as a clearly marked placeholder
that stops with an explanation until you set its parameters.

To change the diagram in code, RePyability's guide to
[building an RBD](https://derrynknife.github.io/RePyability/guide/building/)
covers its structure, and the rest of
[its documentation](https://derrynknife.github.io/RePyability/) every analysis
it runs.

## Where to go next

If your system is repaired and returned to service rather than replaced, build it
as a repairable diagram instead and you'll get uptime rather than a survival
curve — see [modelling system availability](/guides/repairable-availability).

If the diagram is a safety instrumented function, switch on **Safety function**
in the toolbar and the results lead with the PFDavg and the SIL instead — see
[verifying a safety function](/guides/verify-a-safety-function).

If the diagram already exists in another tool, you don't have to redraw it:
[import it](/guides/import-a-diagram) from BlockSim, Open-PSA, Galileo or an
Excel workbook. For a network, where the question is whether two points stay
connected, see [modelling a network](/guides/network-reliability).

You can also build diagrams from Claude or another AI agent: connect it to
Reliafy over [MCP](/api-docs/mcp) and it can create, edit and analyse diagrams in
your workspace.
