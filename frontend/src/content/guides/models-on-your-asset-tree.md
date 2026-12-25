---
title: "Put life models on your asset tree"
task: "How do I attach a life model to a position, fit one from its history (or its class's), with a prior when failures are few, and use it in the RCM?"
category: "Maintenance strategy"
prerequisites: "A position in your asset tree (or a product's design), and a saved model or some failure history."
order: 27
# Reliafy Maintenance is operators-only for now: this guide is linked from the
# Explorer's Models tab itself and stays out of the index until Maintenance opens.
hidden: true
---

A life model on a position says how that functional location fails over time:
how long it usually lasts, whether it wears out, and how sure we are. In
Reliafy it's the Explorer's **Models** tab. Each position can carry
several models, for example one for every failure there and one for a single
failure mode.

A model on a position is a **link**, not a copy. The model stays in
[Models](/models), so a refit or a rename there shows on every position that
uses it, and one model can sit on many positions.

## See the models on your tree

Open **Assets → Explorer**, pick a position and choose the **Models** tab (on a narrow
screen it may be under **⋯** at the end of the tabs). It's one tree-table: the
tree stays in the first column; under each position are the models attached to
it (RBDs and predictions included), before the positions inside it, and under a
model the missions flown on it, with their phases under them (the guide
**Missions and phases** covers them). **Add a mission…** is on the **⋯** menu
of every RBD, life model and covariate model, in use or not; on a life model
with no covariates a mission is just a length from a starting age, so several
missions of different lengths sit side by side under it. Each model row shows:

- **Kind**: Weibull, exponential, lognormal, repairable, degradation, or
  condition and life.
- **Source**: where it came from, such as "Fitted from this position's
  history: 7 failures, 12 suspensions", "From the class Centrifugal pump" or
  "Assigned: Bearing life".
- **Headline**: the main numbers in the model's unit, with their bounds. For a
  Weibull that's the characteristic life and the shape; for an exponential the
  MTBF; for a repairable model the failure rate now and whether it's getting
  worse.
- **Mean life** (or **B10 life**, from **Columns…**).
- **Data behind it**: how much data is behind it, in one word (Rough, Fair, Good;
  for typed-in numbers, where they came from: Supplier's figure, Handbook or
  Our estimate, or Assumed when no source was given; Stale when failures have been recorded since
  it was fitted).
- **Used by**: the RCM decisions that link it as evidence, and RBD blocks on it.

A position's own row sums up its models ("3 models · 1 stale"). Click a model
to see its details beside the table; double-click to spread them across it:
the reliability (or hazard) plot with its bounds, the parameters, the data
behind it and where its time starts, and what uses it. **Open in Models** goes
to the model's own page.

## Attach a model

The quickest way: pick the position and press **Add a life model…**. It's on
the Models tab beside the table when the position has no model of its own
(on a phone, on the position's row once you pick it), and in the **Life
model** section of its **Summary** (which says which model it has, once it
has one). It opens the parameters form beside the table, not in a dialog: the
distribution, the unit (a measure of use or calendar time), then the numbers.
A Weibull asks for its **Scale η**, the characteristic life, and its
**Shape β**. An exponential takes one figure, its **MTBF**, and shows the
failure rate it means under it; **Give a failure rate instead** takes the rate
the other way round. Until the numbers are in, a line under **Save and attach**
says what's still missing. The model is named after the position (Motor 5);
rename it there or later in Models. **Where the numbers come from** (optional:
**Supplier's figure**, **Handbook** or **Our estimate**, with a reference such as
the data sheet) is kept with the model and shown as its **Source** in the table.
**Fit one from it instead** in the form, or **Fit from failure history…** beside
it, fits one from the position's history.

Once it's saved, the message at the top offers **Use it on other positions
too…**: the same model on the other motors, typed once. Attached to the wrong
position? **Unlink…** in the Summary's **Life model** section (or on the
model's row) takes it off; the model stays in Models.

The heading's **…** (and a position's **⋯**) has three groups, **Life
model**, **RBD** and **Prediction**; point at one (or press →) to see its
items. Under **Life model**:

- **Fit a life model…** fits a life distribution to history. It opens in
  the table's place, the tree still beside it; **×** or Esc takes you back
  to the table. Choose the
  **data**: this position's own history (each item's days in service, ended
  by a failure or still running), its class's pooled history (every position
  of the class: it says how many, with their failures and
  suspensions), or **both**: this position's history, with the class's other
  positions' history as a prior. Choose the **method**: a plain fit (the
  numbers that make the data most likely, with 90% confidence bounds) or
  **with a prior** (what you already believed, moved by the data, with 90%
  credible intervals). The prior can be the class's history, a saved model,
  numbers you know or a B10 you believe, and you say how much to trust it
  (the class's history then counts as all, half or a fifth of its
  evidence). The class's history can't be both the data and the prior. Tick
  the failure modes it's for; failures by other modes count as still running.
- **Assign a saved model…** links a model from your library, or a sample:
  non-repairable, repairable, degradation, accelerated life, or condition and
  life (fitted to failures and readings). The list shows this product's or
  asset's models first (**On Drone X**, with the positions they're on), then
  models **Used elsewhere** (saying where), then those **Not on any position
  yet**, then the samples.
- **From the class…** links the model fitted to the position's class.
  A class's model counts lives in days, or in a counter's unit when its
  positions have one (their own, or one above them: a belt's flight hours are
  its air vehicle's). Pick it with **Count lives in** on the class's panel
  (the Explorer's **Classes** tab). Each life is then what the counter went
  up by while the item was fitted. A failure between two readings is fitted
  as a range, from the least to the most use it can have had; a life the
  readings can't bound (no reading after the failure, say) is left out, and
  the panel says how many and why. Its proposals are for tasks by that use
  (every 50 hours), and **What the plan costs** turns its cost per hour into
  a cost a year through each position's operating plan, or its counter's
  recent rate.
- **Enter parameters…** saves a model from numbers you have (a data sheet, a
  handbook) and attaches it. Its unit is a measure of use (hours, flight
  hours, landings, starts, cycles, km) or calendar time (days to years); a
  life in a measure of use is aged on a counter in the same unit, so the
  counters offer the same list. An exponential takes its MTBF first (what
  handbooks give), with the failure rate it means shown under it, or a failure
  rate if you choose; a figure that means an MTBF under about an hour says so,
  with one click to take it the other way. The same form is on Models › New
  model › Enter parameters, and wherever a tool takes typed parameters. A
  model entered this way has **Edit unit and parameters…** on its row's
  **⋯**: saving makes a new version, used wherever the model is, and the
  earlier one is kept. The row then says which version it is and what the
  last one was, a forecast that uses it names the version, and a mission
  worked out on the earlier version keeps its figure marked **model edited**
  until you calculate it again. If a life's unit isn't one any counter
  ageing the position counts (an engine's life in running hours on an
  aircraft whose counters count flight hours and landings), its row shows
  **Check unit**, also when the counter is added later. **Wear process** in the
  distribution list is for a part that fails when its wear reaches a limit (a
  liner worn to 12 mm): **Only grows (gamma)** takes a shape per hour and a
  rate per mm of wear, **Can dip (Wiener)** a drift and a spread, then the
  limit and the wear unit. It's saved as a degradation model and attached. If
  the name you type is already a model in Models, the form says so and offers
  **Use it here**, so the same supplier's figure isn't saved twice.
- **Use on several positions…** on a life model's row puts the same model on
  other positions too: tick them, or type a name such as `Motor *` and tick
  every match. Attaching a life to one position offers it at once, as **Use it
  on other positions too…**. It's one model, kept once, so a supplier's figure is typed once
  for eight motors. A life model belongs to the position (the job), not the
  item fitted there; an item's page says so and links to it.
- **From the data library…** attaches a published record (Models ›
  Library). Every input a record needs before it gives a rate is one of its
  **covariates**, and they open in **Fix covariates** beside the tree: a
  pipe's length, the clock (calendar hours or hours of running, and the
  running hours a year to change it), the demands a year for a probability
  per demand, a handbook part's environment and quality grade. Fix them all
  and it's an exponential at the record's rate under them, with the source's
  5–95% range as its interval; leave some open and they're set in an RBD
  built from the tree. The row's source reads, for example, "Library: NRC/INL
  2020, Motor-operated valve spurious operation (INL/EXT-21-65055, Table 1,
  p. 6)", and the record stays cited. A library life model of your own is
  attached as it is.

A row's **⋯** has **Refit…** (a fitted model), **Replace with…** and
**Unlink…**. Unlinking takes it off the position; the model stays in Models.

A product's design carries models too. An item built from the product takes
its design's models when it's built, as it takes the RCM.

### Adjust a model for the conditions here

A model row's **⋯ → Adjust for conditions…** opens in the table area: give a hazard ratio
(1.5 is 1.5 times the hazard, harsher), how many times as long it lasts here, or the
temperatures it was tested and is used at. It shows the B10 and mean life now and adjusted,
then saves a new model with the factor
and either uses it here in place of the row's model (the default) or adds it beside it. The
original model, and every other position and RBD that uses it, is unchanged. Adding a record
from the data library takes the same hazard ratio as an option (with every covariate fixed,
for a record that has them). The [Fit your first model](/guides/fit-your-first-model)
guide says more.

A part that never fails (a base frame, a bracket) needs no model. On its **Models** tab,
choose **Doesn't fail (always works)**: the tab and its Summary then say so instead of
"No model yet", and an RBD built from what it sits in draws it as a block that's always
working. **It can fail** takes the mark off.

What a failure and a planned replacement cost is on the position's class, so like
positions share it. Open **Failure and replacement costs** under a position's facts on
its **Summary**, or under **Costs** in a life model's details, to see or change them. A
position with no class gets one right there (pick one or type a new name, such as Escalator
handrail), or in **Fit an item**. A
failure mode's own costs, on the RCM tab, win over the class's.

## Accelerated-life and covariate models

An accelerated-life model (how life shortens with temperature, voltage or
load) or a covariate model such as proportional hazards attaches like any
saved model: pick it under **Accelerated life** or **Non-repairable** in
**Assign a saved model…**. Its row shows the model as it was fitted: the life
at its lowest tested stress, or at the average covariates of its data. The
stress at this position isn't set here: it's set where the model is used, in
an RBD block, a mission's phases or a calculation. A covariate model fitted
from readings that change over time (start and stop rows per unit) is a
covariate model like any other: its row says it was fitted from readings that
change over time, and it flies missions and drives blocks the same way.

## Predict the failure rate from the parts list

Reliability predictions live here, on the position they're for.
**Covariate models at a position.** A data library record or an NSWC-11
covariate model (from **Life model › From the data library…**), an
accelerated life model or a proportional-hazards model opens **Fix
covariates** beside the tree. Each covariate is grouped Design, Use or
Environment, with **Fix at this position** and a value. Design inputs start
ticked for a library record (a pipe's length, a part's quality grade); an accelerated
life model's stresses and a covariate model's covariates start open, and you
say what each one is. What you leave open is set where the model is used: in
an RBD built from the tree, on each block, or once for the whole diagram under
the calculator's **Covariates…** (its Use and Environment values, which every
block with a covariate of that name and unit takes unless it sets its own).
Until every block has its values, the calculator says which blocks need what.
An accelerated life model's temperature was fitted in kelvin, so its field has a
unit beside it: type the number and pick **°C**, **K** or **°F**. A new value
starts in the unit the test data were in. A number below absolute zero is
refused, and so is a bare number below 200 K (colder than −73 °C), which is
almost surely °C typed without its unit.
Fix every covariate and it's a constant-rate model at that position. Change
them later with **Fix covariates at this position…** on the row's ⋯ menu.

**Prediction › Add a prediction (parts count)…** works
out a parts count from the position's parts list and those of the positions
inside it. On a product's design it also counts the parts of the bill of
materials that aren't on a parts list, so a part you add never takes the
other lines away; a part on both is counted once, from the parts lists. Set the environment once, the place the equipment works; the next
prediction below it starts from the same one. Give each part a handbook part
type (and a quality factor where the handbook has one): each part's rate is
its base rate times the factors, and the rates add up as if every part were
needed. A mechanical part (a bearing, a seal, a pump) takes an NSWC-11 part
type and its **Conditions…**, the conditions it works in, in place of a
quality factor. Tick **Not electronic** on a part neither handbook has (an
airframe) to leave it out, and give a part they don't have (a battery) a rate
of your own. It opens in the table area
beside the tree, the parts table across it, and the result beside the parts
updates as you go: the failure rate per million hours, the MTBF, the chance of
getting through the mission time with no failure (when you give one), and the
parts left out. **×** or Esc goes back to the table.

Saved, it's a row of kind **Prediction**, an exponential model at the
predicted rate, so the RCM, the calculators and RBDs can use it, and it's on
the **Reliability prediction** page too, with **Open on the asset** back to
the position. **Refresh the prediction…** works it out again from the parts
list as it is now, keeping the part types. An item built from a product takes
its design's prediction. A parts count compares designs early: it doesn't say
how the item will fail in service, so replace it with a fitted model once
there are failures.

## An RBD for a position made of others

Every position can have a life model, an RBD or a prediction. For a system
made of the positions inside it, **RBD › Build from what's inside…** makes a
reliability block diagram (under Design › Systems) whose blocks are the
positions one level down. Each block takes the position's life model in use;
with none, its class's fitted model; with neither but positions inside it (a
sub-assembly such as Propulsion, whose lives are its motors' and propellers'),
its own RBD, built from what's inside it the same way and brought in as a
sub-system (a position with its own RBD in use comes in as a sub-system too).
Only a position with none of these gets a block with no model: no life is
invented for it, the diagram isn't calculated until each block has one, and a
block inside a sub-system is named with its path (Propulsion › ESC 1). Each block's tooltip, and the RBD row's panel,
say where its model came from. They're wired by their connections and
redundancy sets (below), in series where there are none. A repairable diagram can't
take sub-systems: its **Maintenance plan** names them and offers **Expand
sub-systems**, which puts each one's blocks into the diagram wired as they
were inside it, so the tasks on those positions reach the plan. The diagram
opens in the RBD builder, filling the table area beside the tree, with the
whole diagram in view (a long chain is folded into rows); edit its blocks and
connections there and **Save**, just as on the diagram's own page. **×** or Esc
goes back to the table (it asks first if there are changes you haven't saved).
**RBD › Link an existing RBD…** links one you've already drawn, and opens it
the same way.

A position has one diagram built this way. Once it has one, the menu reads
**RBD › Open the RBD**, which opens it, so using the menu again never makes a
second diagram.

**RBD › New blank RBD…** starts a diagram of the position's own, on any
position, a leaf included. Choose **Non-repairable** (the default) or
**Repairable**, and start either with **one block for the position itself**
(its life model in use, or no model until it has one) or **empty**. It's
saved in your RBDs, linked to the position as its RBD, and opens beside the
tree.

### Maintenance in a repairable RBD comes from the tree

In a repairable RBD linked to a position, each block that stands for a
position takes its planned work from that position's tasks on the
**Maintenance** tab (its **Tasks** view): what the task does (from its RCM decision: replace,
inspect on condition or proof test), how often, how long it takes the block
off-line (its LSA), what it costs each time and its work package. The tasks
are read each time the diagram is shown or calculated; nothing is copied into
the diagram. In the builder's **Maintenance plan** those rows are read only,
with **Edit in the tree**; a position with no tasks runs to failure, with
**Add a task in the tree**. A task due by use on a running-hours or flight-hours
counter is counted in running hours on the diagram, a replacement or a proof
test alike, and put on the calendar through the block's **Runs**. The diagram keeps only its own settings: how much of the time a block runs (**Runs**), crew
priority, and under **More** what a task can't say (an on-condition
replacement's threshold, cost and time off-line). What nothing says (a cost, a
repair time) is left blank and flagged. A saved simulation run before a task
changed says it's out of date, and isn't rerun until you ask. The position's
**Maintenance › Tasks** shows the RBDs that use a task when you open it. Blocks drawn by hand keep
their own plan.

### Positions that back each other up

Blocks built from the tree are in series unless the tree says otherwise.
Positions inside that look like units of one job (the same name but for a
number or letter, and the same class) with no set marked are asked about when
you build: **Every one needed**, **Fewer will do** (with how many are needed:
chosen for three or more, and said beside the choice for two, where 1 of 2 is
the only answer) or **Duty and standby**. The last two are saved as a set,
as below. To say
two or more positions inside one back each other up, open the position's
**⋯** menu on the **Models** tab and choose **RBD ›
Redundancy inside…**. It fills the table area beside the tree, with no dialog:
tick the positions, then say how they back each other up:

- **Any of them can do the job**: all run at once, and any *k* of them are
  enough (two pumps, either will do: 1 of 2).
- **Duty and standby**: *k* run and the others wait to take over. Say how they
  wait: **Cold** (off, not ageing), **Warm** (idling, ageing at the share of
  the running rate you give) or **Hot** (running). For cold standby, give the
  chance a waiting one starts when it's switched in (blank: it always does).

**Mark the set** saves it, and each member shows a small badge in the tree
where there's room for it ("1 of 2", or "Standby set"). Hover over the
position's name for the set. A position is in one set at most. **Edit** and **Remove…** change a set later; it stays in the history.

**Build from what's inside…** then wires each set as redundancy, never in
series: an "any of them" set as a k-of-n vote; a standby set of identical
single positions (one life model, nothing inside them) as one standby block,
with its switch-start chance and ageing while waiting; any other standby set
(pump sets with a pump and a motor inside each, say) as a vote whose members
each run their share of the time (two taking turns: **Runs** 50% each, in the
Maintenance plan). A diagram that's still in series as first built is rewired
from the sets by **Rebuild from what's inside…** (the pane offers it), each
block keeping what you set on it; one you've rewired by hand is left alone.
A mission built from the tree is wired the same way.

The Calculator may still note that like blocks ("Motor 1" to "Motor 4") are in
series. Several such notes fold into one line; open it to see each group, and
mark them as a set only if the system can run without one of them.

The RBD row shows the system's MTBF and B10, and its panel lists every block
with its model and the position it came from; type an age to see the
system's reliability there. Double-click the row (or **Open** in its menu) to
edit the diagram beside the tree; **Open full page** opens it on its own page.
**Rebuild from what's inside…** (on the row, or under **RBD ›**) opens the
diagram and asks first; **Rebuild** then adds the positions inside that have
no block yet, and gives a block still with no model the model its position
has now, keeping your other edits.

## The model in use

When a position has more than one row (say its own life model and an RBD), one
is marked **In use**: by default its own life model, else its RBD, else its
prediction. **Use this one** on a row's ⋯ changes it. The model in use is what
the position's row reports, what the RCM offers first as evidence, and what a
parent's RBD takes for its block.

## A few failures: fit with a prior

With one or two failures a position's own history says little. But there's
often something you'd trust beside it: the class's other positions, the
vendor's numbers, a handbook model, or a belief such as "the B10 is about
5,000 hours". In **Fit a life model…**, choose **With a prior** (or **Both**,
for the class's history as the prior) and the position's own failures and
running units move that prior.

1. Choose the **prior**: the class's history, a saved model, a library
   record, numbers you know, or a B10 you believe. A **library record** shows
   its covariates under it (a pipe's length, the clock and running hours, the
   demands a year): the prior is the record's under them, so a 200 ft pipe's
   prior is 200 times a foot's. Its gamma on the rate is the prior exactly for
   an exponential (the update is
   then exact, in closed form); for a Weibull or lognormal the rate becomes a
   prior on the mean life, with the shape between bounds you set (0.5 to 5
   unless you change them).
2. Choose **how much to trust it**:
   - *Trust it closely*: each number within about 10%, or all of the class's
     (or a fitted model's) evidence;
   - *Use it as a guide*: within about 30%, or half of it;
   - *Only a starting point*: within about 60%, or a fifth of it.
3. Check the history it will use, and untick anything that doesn't belong.

The result lists the data used and each number before and after, for example
"Data: 2 failures at 1,400 and 1,900 hours. Characteristic life: baseline 3,000
hours, posterior 2,650 hours", then the prior's B10 and the posterior B10 with
its 90% one-sided lower credible bound. Then the numbers before and after, each with
a **90% credible interval**: there's a 90% chance the value lies in it, given
the baseline and the data. The plot shows the baseline dashed and the update
with its band. **Save as this position's model** keeps it in Models and
attaches it; later, **Update with new failures…** on its row opens the same
fit with that model as the prior (its own prior and trust kept), adds the
failures recorded since, and saving replaces the row.

Use it when the data are sparse and the baseline is credible. With plenty of
failures, fit the history instead: the data then speak for themselves. With no
history at all the baseline stands as given.

## Life left for a class of equipment

A [condition and life model](/guides/condition-based-risk) attached to a
position gives that position's **risk now**: the chance its fitted item fails
in the next 30, 90 and 365 days, from the item's age and its own condition
readings.

To see it for every item of a kind, arrange the
Explorer by **Classes** (beside
**Positions** and **Locations**, above the tree) and choose an item class. It
opens on its one tab, **Monitoring**, at **Life left**. The table there lists every
position whose fitted item is of that class, or of a class inside it, highest
risk first: the position, its position class, the item and its serial, its
age, its last reading, the three chances and the **Median life left**. Choose
a row for that item's two charts: its survival from now and its reading's
path.

**Classes** covers one asset at a time: the one the row you have picked is in
(the place it's at, as on the **Assets** page, or else its top position), or
the asset's tree you have open. The classes, their counts and the table list
the positions inside that asset and nothing else.

A position has **Monitoring › Life left** too, however the tree is
arranged (**Positions**, **Locations** or **Classes**). On a position with
nothing inside it, it shows that one position's risk now: a line in words
(its age, its readings, the three chances and the median life left), then the
same two charts. A position with no condition and life model says so, with a
link to its **Models** tab; one whose model can't score it yet says
what is missing.

On a position with positions inside it, and on a place, **Life left** lists
every position there and below it, at any depth, that has condition
monitoring (a condition and life model, or a condition measurement point).
Each row says where it lives (its name, and what it sits in underneath), then
its item, age, last reading, the three chances and the **Median life left**
with its 90% lower bound. The position you picked comes first when it has
monitoring of its own; the rest are highest risk first, over the stretch that
tells them apart, which the table names. Choose a row for its two charts. The
chances are never added up: each is that position's own, and chances of
failing don't sum. With the Explorer opened on one asset, only that asset's
positions are listed.

The view stays picked as you go from a class to one of its positions, and
from one row to the next. An item has no such view: its risk is worked out
at the position it's fitted to. A product's design has none either: nothing
is fitted or read there.

Each position is scored with its own model: the condition and life model
attached to it, or else its position class's. So one class can hold positions
on different models, and positions with none. For a number, a position needs:

- **A model.** A position with none shows a dash. Attach one on its
  **Models** tab.
- **Readings.** A condition point on the position or its item, in the model's
  unit (mm/s for a model fitted on mm/s), with at least one reading since the
  item went into service. Readings taken on the position before that belonged
  to an earlier item and aren't used.
- **The model's covariates.** For each one, a value condition of the same name
  applied to the position (or above it), such as **Load** with the value 1.
- **A model in calendar time.** An item's age is counted in days from its
  in-service date (or the day it was first fitted), so the model's ages must
  be in days, weeks, months or years.

When one of these is missing the row says which, and what to do, in place of a
number.

## Use the models in the RCM

On the **RCM** tab, a failure mode's **Based
on: Link…** offers the position's models first, those attached for that
failure mode at the top (one attached for that mode is picked for you when
nothing is linked yet). The interval calculators on a task card start from the
decision's evidence, else from the position's model: a Weibull for a
replacement interval, a failure rate for failure finding, a degradation model
for the P-F interval.

A task's **Optimise…** (on the Maintenance tab) works its interval out from
the model of the failure mode it prevents. Once used, the model's row says
*Sets the interval of* that task, linked to its Optimise, in **Used by**; when
the model is refitted it says so, and the task can be re-optimised. The RCM
tab's guide says how, under *Optimise a task from its model*. A task that
prevents no failure mode yet says so, and offers **Open Optimal replacement
from this task**: the age-replacement tool filled in from the position's own
life model (the same as the row's **Open in › Optimise**), which doesn't
change the task.
