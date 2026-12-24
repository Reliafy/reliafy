---
title: "Build RCM on your asset tree, every decision backed by evidence"
task: "How do I record a position's functions, functional failures and failure modes, choose a maintenance task for each, and show the analysis behind it?"
category: "Maintenance strategy"
prerequisites: "A position in your asset tree. Fitted models or saved strategy analyses to cite help, but you can start without them."
order: 25
# Reliafy Maintenance is operators-only for now: this guide is linked from the
# Explorer's RCM tab itself and stays out of the index until Maintenance opens.
# The public guide to RCM is rcm-study.md.
hidden: true
---

Reliability-centred maintenance (RCM) asks one question per failure mode: *what
should we do about this?* The answer might be a scheduled replacement, a
condition check, a proof test, a redesign, or nothing at all. The trouble with
most RCM worksheets is that the answer is an opinion in a cell. Nobody can see
the analysis behind it, and nobody notices when the data change.

In Reliafy, RCM lives on your asset tree. Each position carries its functions,
the ways each function fails, and the failure modes that cause each failure.
Each failure mode gets a decision, and each decision can link to the analysis
that justifies it: a non-repairable model, a degradation model or a saved
strategy analysis. Reliafy checks the link every time you open the tree, and
marks each decision **Supported**, **Contradicted** or **Inconclusive**.

## Find your way around the RCM tab

Open **Assets → Explorer** and pick the **RCM** tab (on a narrow screen it may be
under **⋯** at the end of the tabs). The tree of
positions is the first column, and under each position sit its functions,
their performance standards, functional failures and failure modes, with the
RCM's columns beside every row. If your tree is empty, add a position, or
bring your hierarchy in with **Import from Excel**. A product's
**Functional structure** has the same tab: the same Explorer, scoped to the
design.

The five levels under a position are the ones classic RCM uses, and the tasks
that answer them:

- **Function** — what the position must do: *Carry passengers up to the
  platform*.
- **Performance standard** — how well it must do it, one parameter and one
  limit each: *At least 0.5 m/s*. A function may have several; each is a row
  under the function. A function with none has its functional
  failures right under it.
- **Functional failure** — how it fails to do it, nested under the performance standard
  it is the loss of: *Slower than 0.5 m/s*. A total loss, or a failure
  not tied to one performance standard yet, sits under a grey **No performance standard** row.
- **Failure mode** — what causes that failure: *Step chain stretched*.
- **Task** — what's done about it, one row for each task of the failure mode's
  decision: *Measure the chain's stretch*, its kind (*On condition*) in
  the Decision column and how often (*every 3 months*) in the Task column. A task
  that serves several failure modes has a row under each of them, marked
  **Serves N here** (N failure modes on this position or inside it); one done on a work package's visits is marked **In:** and
  the package's name. A check's row says quietly after its name what's done
  when it finds something. Run to failure, accept and redesign have no task
  rows: the failure mode's own row says the decision.

The columns beside the tree are the worksheet: **Failure effects**,
**Consequence**, **Decision**, **Task** and, once any decision has evidence
linked, **Evidence check**. On a narrower screen the interval folds into the
Task cell (*every 3 months*). A position, function or functional failure row
counts what's inside it, for example *1 to decide*, so you can close it and
still see what needs doing; press it to go to the first one. A position counts the positions inside it too: a
closed *Pump set* row shows its pumps' contradicted evidence. On a wide screen the tree
column widens to fit the names on show; drag its edge to set your own width
(double-click the edge to let it fit again). Click a row to open its **Details** beside the
table (**Failure effects** and **Consequence** step aside until you close them, as the
details say them): for a failure mode, that's its effects, consequence, notes, the decision,
its tasks and the link to the evidence with one line saying what it shows, for
example *Optimal interval ≈ 132 hours (73% saving vs run-to-failure)*. Move up
and down the tree with the arrow keys and the Details follow.

Double-click a row's name (or choose **Open…**, first in its row menu, or
**Expand** in the Details) to spread the Details across the table, with the
tree still on the left so you keep your place: pick another row there and the
Details show that one. **Back to table** (or **Esc**) puts the columns back.
Double-clicking a cell in the columns still edits that cell in place.

To find your way around a big tree:

- The **⋯** beside the tree's search box opens the tree to a level (**Open to
  level 1**, **2**, **3**, **Open everything**) and filters it with **Show
  only**: **Needs a decision**, **Hidden failures**, **Evidence to look at**
  and **Not analysed** (positions with no RCM yet). **Reset to the usual view**
  puts it all back.
- **Positions** / **Locations**, above the tree, switches how it's arranged:
  by what each position is inside, or by where things are. The RCM tab is
  always by position.
- To add a position at the top of the tree, press **+ New position**, the last
  row of the tree. To add one inside another, choose **New position inside**
  in that row's menu.
- The search box filters the tree and its RCM: descriptions, effects, tasks
  and notes, keeping the rows each match sits inside.
- **Focus ›** in any row's menu (a position at any level, function, performance
  standard, functional failure, failure mode or task) closes every other branch
  of the tree. Under **What**, pick what to see inside that row: **Focus
  functions**, **Focus failure modes** or **Focus tasks** opens the way down to
  them, or **Focus on incomplete rows**. Under **Depth**, pick **1 level**,
  **2 levels** and so on, as deep as that row goes (up to 5 on the RCM tab):
  from a position, **4 levels** shows its failure modes' tasks. The other rows
  stay on show, closed, so you can still see where you are; open and close rows
  by hand after as usual.
- **Pin this branch** in a position's row menu shows that position and what's
  inside it on its own; **Show whole tree** brings the rest back.
- **Delete…** in a position's or location's menu (on the Summary tab, and a
  position's on the RCM and FME(C)A tabs too; or press **Delete** on the row)
  deletes it. Everything inside it goes too: the
  positions inside, their tasks and their RCM; open work orders are cancelled.
  Items fitted there are taken out and retired with it; their fitments and age
  stay in the history. Deleting a location does the same for an item kept there
  that has positions of its own (a truck at the depot): its positions go and it
  retires with the items fitted to them. Spares and items fitted elsewhere aren't touched. An item
  that can't be retired yet (positions on it still in use, or an open work order
  on it) is taken out and kept instead. The dialog counts what will go and names
  the items it retires before you confirm. Its history stays, and **Undo** in the
  message that follows (or Ctrl+Z, Cmd+Z on a Mac) brings it all back, the
  retired items fitted again where they were.
- **Columns…**, in the **⋯** menu at the top right of the panel, shows or hides columns, such as **Evidence**, **What the evidence shows** and **Decision notes** (the failure mode's notes and rationale). Drag a
  column's edge to resize it. The Explorer remembers these choices on this
  device.

A decision whose linked evidence disagrees with it shows red. Say a plan runs
a pump's bearings to failure on the grounds that bearing failures are random,
and the linked bearing model says otherwise: *β = 2.50 [1.88, 3.32] — the CI
excludes 1: this is wear-out.* That's the point of linking evidence. The
worksheet says what was decided; the check says whether the data still agree
(see *Read the evidence check*, below).

## Build the RCM on a position

Pick a position in the tree on the RCM tab. Every row's menu starts with what
you can add inside it, then **Open…** and the rest. Build from the top down:

1. **Add function** in the position's row menu (right-click the row, press
   its **⋯** button, or Shift+F10). Type
   what the position must do and press **Add function**. If you know them
   already, type its performance standard, how it fails to do it and what causes
   that in the same dialog: they are all written together, and the row to go on
   from opens.
2. For more of them, in the function's row menu, **Add a performance standard…** adds a performance
   standard (one parameter and one limit), and **Add functional failure**
   adds a way it can fail. In a performance standard's row menu, **Add a functional
   failure…** adds one that breaches that performance standard, nested under it.
3. In the functional failure's row menu, **Add failure mode** adds a cause.
   Add one per cause.

Each of these opens the row's **Details** on the list you're adding to. The
list ends in a dashed **+ Add …** row; press it (or the row menu's item) and
it becomes a new row of the list: type the words and press Enter (or click
away) to keep it, Esc to drop it. The add row comes back under it, ready for
the next one, so you can type several in a row. If the app can't keep one, the
reason shows under it with your words still there. Open a new row from its
link in the list.

In a row's **Details**, its title is its description: click it to
change it. Under it, every level starts with what's inside it, then its own
fields, then the quieter things at the foot:

- a function: its **Performance standards**, then its **Functional failures**;
- a performance standard: its **Functional failures**, then its checkable
  limit;
- a functional failure: its **Failure modes** (with its state in words at
  the top), then what it is **Caused by** and what it **Causes**, each with
  the position it is on;
- a failure mode: three numbered steps. **1. Failure effects** is what
  happens when it occurs. **2. Failure consequences** is whether it's hidden
  and its consequence category (one tap on a choice each). **3. Proactive task
  or default action** is edited the same way. **Which task is worth doing?**
  offers only the tasks the decision diagram allows for your step 2 answers,
  then **No task is worth doing**; one tap saves the decision, and a second tap
  on the chosen one clears it. With **No task is worth doing**, a second row
  offers what's done instead (**Run to failure**, **Accept**, **Redesign**, as
  allowed), and run to failure asks why. Until step 2 is answered the choices
  wait, greyed out. Below them is the list of the decision's tasks, one line
  each (*Weekly water level check · On condition · every week*); each name
  is a link that picks the task's own row in the tree, where it's changed (see
  the task, below). Run to failure shows **When it fails:** with what's done on
  failure; accept **Accepted:** and redesign **Change:**, each with the first
  line of the notes and rationale. A task kind with no task yet shows a small
  form: the task's name and how often (and, for a check, what's done when it
  finds it), or an existing task. **+ Add a task** adds another (see below);
  the new task's row is picked once it's saved. At the foot, its
  **Rationale**: the evidence it's based on (**Link…** or **Change…** picks
  it), whether that backs the decision, and your notes on why. Evidence that
  contradicts the decision also says why at the top, under the name. Beside the
  table, the steps you've answered fold to one line each once it's decided,
  with the answer on it; press one to open it.
- a task: its title is its name (click it to change it; a task that serves
  several failure modes changes for all of them). Its rows read like a failure
  mode's, one line each: **Kind** (a chip, offering only the kinds the
  decision diagram allows); **Interval**, how often in words, with
  **Change…** to set it: every so many hours, days, weeks or months, a second
  limit (*whichever comes first*), a calendar pattern (*the first Monday of
  September, every year*), planned shutdowns, or only part of the year. A task
  by use also says what it counts, and with nothing to count it, has no due date
  until you **Add an hours counter…** there; **Interval based on**, what the interval rests on in one
  line (*Check every 60 hours · from a P-F interval of 120 hours*) with its
  evidence's status and **Calculate…** or **Change…**, which opens the
  calculation in place (see Working out the interval); **Then, if found**
  (**Then, if failed** for failure finding), what's done when the check finds
  something; for a check, **Outcome**: pass or fail unless you **Add a
  measurement…** (the measuring point it reads, picked or made there, one
  line: *Reads: Belt deflection, mm*); **Serves**, the failure modes it serves here, each a link
  with **Remove** at its right, and **Link to another failure mode…**; and
  **Cost and needs**: its **Labour**, **Parts**, **Tools, permits and method**
  and **Cost**, the same fold-outs and fields as its details on the Maintenance
  tab, filled in here and kept as you leave each box. A spare typed by name has no price: **Give
  it one…** makes it a part. The step-by-step instructions are on the
  Maintenance tab. Raising a task on an event is set
  on the Maintenance tab. At its foot, **Retire the task** (when it serves only this failure
  mode) or **Remove from this failure mode** (when it serves others too).

Every row, whatever its level, opens its details with **Notes and rationale**,
a section of its own directly below its title and status line and above
everything else: the long description beside
its title, where you write why it's there and what it rests on (why a
performance standard is set where it is, the history behind a failure mode).
Press **Edit** (or **+ Add notes** beside the heading when there are none yet) to
write in a box in place, with a count up to 4,000 characters (25,000 on a
function, whose notes also hold the working behind its performance standards:
see below), then **Save** or **Cancel**. Line breaks are kept. A row with notes
shows a small note mark after its name in the table; hover over it to read the
first line. On a phone the same section is in the Details sheet, and the
FME(C)A tab's Details show a failure mode's notes the same way.

**Rename…** in a row's menu changes its text (a description, or a performance
standard's text) in the table itself. **Delete…**, last in a row's menu, or
**Delete this …** at the foot of its Details,
deletes the row and everything under it. A function takes its performance
standards, functional failures and failure modes; a performance standard takes
the functional failures that breach it; a functional failure takes its failure
modes. Their tasks go too, except a task that also serves a failure mode
elsewhere: that one stays with it. The dialog counts what will go before you
confirm (*Delete “Pump water” and everything under it? 2 functional failures,
5 failure modes, 3 tasks.*), and **Undo** in the message that follows (or
Ctrl+Z, Cmd+Z on a Mac) brings it all back as it was. Failures already recorded
against a failure mode keep it in their history.

Every change is saved as you make it: there is no Save button. A field says
**✓ Saved** by its label once it is; if a change can't be kept, it stays as you
typed it with the reason under it. What you see is what everyone in the
workspace sees.

## Make a decision for each failure mode

Answer steps 2 and 3 in a failure mode's Details, one tap at a time (see
above). Or click **To decide** in its **Decision** column, or choose **Decide…**
(**Change the decision…** once it has one) in its row menu, for a dialog that
walks the RCM decision diagram one step at a time, with every hint written out.

### How the decision is made

Reliafy follows the decision diagram of SAE JA1011 and RCM II (Moubray).

- **Two questions, in order.** First: would the crew notice the failure on
  its own, in normal operation? If not, it's **Hidden**, like a trip that
  won't trip until it's needed. Then the consequence, the first that applies:
  **Safety**, **Environmental**, **Operational**, **Non-operational**. For a
  hidden failure, it's what the *multiple failure* would do: the hidden
  failure plus the one it was there to protect against.
- **Tasks, in order.** An on condition task first, then a replace at age task
  (scheduled restoration or discard), then, for a hidden failure only, a
  failure finding task. For safety or environmental, a task is worth doing
  only if it makes the risk tolerable; cost isn't the test. For operational or
  non-operational, it must cost less over time than the failures it prevents.
  Several tasks together (a combination) when no single task is good enough.
- **If no task is worth doing.** Evident and safety or environmental: redesign
  is compulsory, never run to failure. Evident and operational or
  non-operational: no scheduled maintenance (run to failure); a redesign may
  pay. Hidden and safety or environmental: failure finding, else redesign is
  compulsory. Hidden and operational or non-operational: failure finding if it
  pays, else no scheduled maintenance.

The Details and the dialog offer only what the diagram allows, and the dialog
names the default action. A decision saved before these rules (or
imported) that they'd refuse is kept, with a note asking you to look again:
the Decision cell reads *Needs review*, the Details say why under the chips,
and the rows above it count it as *1 to review*, not *All decided*. The same
goes for a decision saved before its consequence was answered, and for run to
failure or accept with a task still serving the failure mode. A failure mode
with failure reports against it says so under its chips (*2 failure reports ·
Open*).

**1. Would the crew notice the failure on its own?** Choose **Evident** or
**Hidden**.

**2. Consequence.** Choose **Safety**, **Environmental**, **Operational** or
**Non-operational**. For a hidden failure the question reads "What would the
multiple failure do?". Each choice says what makes a task worth doing.

**3. Which task is worth doing?** The tasks are listed in the diagram's order,
each with one line on what makes it worth doing here, then what's done if
none is:

| Decision | Evidence it expects |
|---|---|
| **On condition** | A degradation model that shows the failure develops measurably, or a saved check interval from the P-F calculator |
| **Replace at age** | A saved optimal-replacement analysis with a worthwhile interval |
| **Failure finding** (hidden failures only) | A saved failure-finding analysis, or a saved test interval |
| **Run to failure**, *failures are random* | A Weibull fit whose β interval contains 1, or an exponential fit |
| **Run to failure**, *prevention isn't economic* | A saved optimal-replacement analysis that finds no worthwhile interval |
| **Accept** (no scheduled maintenance) | None. Write the reason in **Notes** |
| **Redesign** | None. Write the reason in **Notes** |

For a scheduled task, describe it under **Task** and give the interval and its
unit. Use the same unit as the analysis you link. If the units disagree, the
decision is marked inconclusive rather than converted. A fixed-interval
replacement or a failure-finding task needs its interval. An on-condition
decision can go without one, when another task already covers it: no task is
made, so say in **Notes** what covers it. While **Apply** can't be pressed, the
dialog says beside it what's missing.

**4. Link the evidence (optional).** Pick the kind of evidence, then one item,
and press **Apply**. The decision is saved straight away.

- **Models** lists only what the decision expects: your non-repairable models
  with their β verdicts, your degradation models, or your saved analyses of the
  right kind. Reliafy checks these against the decision.
- **Reports** lists your [reports](/reports). Link one when the case for the
  decision is written up there.
- **Function notes** lists the functions on this position that have notes and
  rationale, the failure mode's own function first. Link one when the working
  written there is what justifies the decision.

A report or a function's notes can back any decision, a redesign or an accepted risk
too. Reliafy doesn't check them against the decision, it only links them.

A decision with an interval becomes a scheduled task on the position, shown in
the **Task** column. Change the decision and the task follows; a decision with
no schedule (run-to-failure, redesign, accept) retires it.

When the task is in a work package, or on an open work order, Reliafy says
what the change touches before it saves. An oil change moved from 500 to 1,000
hours in a 500 hour service is still visited every 500 hours, so it offers to
do it on every 2nd visit, move it to another package or take it out. Ask for
every 250 hours instead and the service doesn't come round often enough, so
moving it or taking it out is picked for you. A work
order that hasn't started can lose the task's line. One that has started keeps
it, and says why.

### Combine tasks in one decision

Sometimes no single task is good enough on its own. RCM II calls the answer a
*combination of tasks*: a regular inspection plus a fixed-time replacement,
say. One kind can come more than once: a weekly acid top-up and an annual deep
clean are both fixed-interval tasks, beside an on-condition shop test. In the
decision dialog, choose the first outcome, then pick under **Add another
task**: *On condition*, *Replace at age* or *Failure finding*
(failure finding only for a hidden failure). Each click adds a task with its
own name and interval, and each becomes its own scheduled task on the
position; **Remove** takes one back out. A **Redesign** can sit beside the
tasks, the tasks done until the change is made. Run-to-failure and accept stand
alone. The notes are once for the whole decision, and the **Decision** column
reads *On condition + 2 replace at age*.

Each task of a combination needs its own evidence. The evidence you link in
step 4 counts for every task it fits: a degradation model backs the
inspection, a replacement analysis backs the fixed-interval task, and a report
or a function's notes back any task. Where one piece can't cover them all,
open the other task's row and link its own under **Interval based on**. Until
every task has some, the check reads *Partly evidenced*, and the Evidence card
names the task that has none.

A worksheet import builds a combination too: a further row for the same
failure mode with another task (of any kind) joins its decision, in row order.
The export writes a combination the same way, one row per task, so a sheet you
export imports back as the same decisions.

## Several tasks for one failure mode, one task for several

Sometimes one task isn't enough: an inspection catches the slow failures, and
a replacement at a hard life catches the ones it can't see. And sometimes one
act of work answers several failure modes: one monthly water sample covers
five chemistry failure modes. Both are in the failure mode's Details, in its
decision (**3. Proactive task or default action**), and in the tree: each task
is a row under each failure mode it serves, with its kind, how often and how
many other failure modes share it.

- **+ Add a task**, the dashed row under the list of tasks, adds a task to
  the decision, making it a combination of tasks. It asks its kind in place
  first (*On condition*, *Replace at age* or *Failure finding*, or a
  *Redesign* beside the tasks), then its name and how often, then Enter. The
  new task's row is picked (its instructions go in the LSA, from **Open in
  LSA**). One kind can come more than once (two fixed-interval tasks, each with
  its own interval); failure finding is offered only on a hidden failure, and
  one redesign at most. (**Add a task…** in the failure mode's row menu opens
  the same row, or the decision dialog when there's no decision yet.)
- **Existing task** in the same form picks a task that is already
  on the position, or on a position above it, so one task serves several
  failure modes. A task on a position can serve the failure modes on it and on
  the positions inside it, never the other way round.
- Tasks linked before a failure mode had a decision show under **Tasks linked
  before the decision** until you decide.
- Each task shows how many other failure modes share it. A shared task keeps
  one interval for all of them: change it on the task (its **Interval** row),
  not in the decision dialog, which shows it read-only.
- A task by use (hours, cycles, km) says what it counts under its **Interval**
  row, in one line (*Counted on: Engine hours on Truck 12*; with none, **Set one…**). **Change…** shows the
  latest reading and the reading when it was last done, and picks another in the same unit, on the position,
  above or below it, or on the item fitted there, and asks for the last-done
  reading on the new one (or works it out from the date, marked as an
  estimate); **Save what it counts** keeps it.
- **Retire the task** at the foot of a task's details (or **Retire…** last in its row's menu)
  retires a task that serves only this failure mode; **Remove from this
  failure mode** (or **Remove** beside a failure mode under **Serves**) unlinks
  one that serves others too, and it stays with them. Choosing a
  decision that schedules nothing (or clearing it) asks first, naming the
  tasks that would come off.

### Tasks raised by an event

A task first falls due one interval after you make it. For seasonal work, set
the date yourself: a 12-monthly "Raise the acid dose for summer" made in
November can first fall due next October. When you add a task, choose **Set
when it's first due…**; later, in the task's details, choose **Change…** beside
**First due** or **Next due** under **Interval**. It falls due on that date,
then every interval after.

Some work isn't done on a calendar: after 120 mm of rain in 24 hours, test and
re-dose the pool; after a lightning strike, inspect the chlorinator. On the
**Maintenance** tab, open the task and under **How often** › **More scheduling
options** set **When it falls due** to **When an event happens**, then choose
what happens: **A reading passes a limit** (pick a measuring point and
the limit, at or above 120 mm on the rain gauge) or **Someone logs an event**
(type its name, *Lightning strike*). The decision stays as it is; the
**Interval** column shows *on event: 120 mm on POOL-RAIN* for the task, and the
CSV and Excel exports write the same words in that column. A reading past the
limit raises the task's work order, dated the reading's day; a named event is
logged on the position, or one above it, from its **⋯** › **Log an event…**
(also at the foot of **Work** on the Summary tab). Each event raises one work
order: another while it's open raises nothing. The task waits for the event,
so it's never overdue; tick **Keep the interval too** if the interval should
run as well.

The **Task** column shows the decision's own task and *+1 task* when there are
more; its Details list them all. The evidence linked on a decision applies to
its own (first) task. Deleting a failure mode retires the tasks that served it
alone and unlinks the shared ones. In a worksheet, a second row for the same
failure mode with another task adds that task, and a task named on several
rows is one task linked to each; **Export CSV** writes one row per task.

If the evidence you need doesn't exist yet, the evidence picker says what to make, for
example *No saved failure-finding analyses (run the Strategy tool and save it)*.
Make it, then come back. A saved analysis comes from the Strategy tools: run
[optimal replacement](/guides/optimal-replacement-interval) or a
[failure-finding interval](/guides/failure-finding-interval), then press **Save
analysis**.

### Servicing and lubrication: tasks that keep it on its life

Greasing a bearing, changing the oil or cleaning a screen doesn't renew the
part. It keeps the part on the life its model describes, the life it had when
the data was collected with the servicing done. Mark such a task as
**supporting** so it reads *supports*, not *restores 0%*:

- In the RCM, a task's details have a **Keeps it on its life** row for each
  failure mode it serves: switch on **Supports this failure mode**. It saves at
  once.
- On the Maintenance tab, the task's details have a **Keeps it on its life**
  section: tick **Supporting**, then say what it supports (the failure modes
  it prevents, or none ticked for the part's whole life), the **reference
  interval** (the interval the life model assumes; the task's own when you
  mark it), and, if you know it, **If it isn't done: failure rate ×** (for
  example × 2: twice as likely to fail in any hour while it isn't done). Blank
  means *supports, no modelled impact*. **Grace** is how far overdue it may run,
  as a % of its interval, before the impact applies (0% by default). **Where
  the impact comes from** is *Assumed* (the default, shown as a chip wherever
  the number appears), *From the maker* or *Fitted*, with a note.
- Several supporting tasks on one part multiply: × 2 and × 1.5, both not
  done, give × 3. The task's details say so when there's more than one.
- In the Maintenance tasks table, a supporting task has a small marker beside
  its kind: *Supports × 2*, or *Supports* with no modelled impact.

Only routine work and replace-at-age tasks can be supporting; a check finds a
failure on its way rather than holding it off. A replace-at-age task marked
supporting restores none of the item's age. While the task is done as
planned, it changes nothing in the forecast but its own cost and hours. Its
impact counts when it isn't: in a forecast's **Supporting tasks: what if**
(stretched or not done), and in the forecast itself when the task's own
interval is longer than the reference interval its life assumes.

**Fit the impact from history…** (in the task's details, under **Keeps it on
its life**) estimates the impact from the records where the task holds the
life up: each item's time since it went in, cut into on time and overdue by
when the task was done (its closed work orders), and its failures. It gives
the failure rate × k while overdue with its **90% two-sided** range, from a
covariate fit (a Weibull with overdue as a time-varying covariate) and a plain
comparison of failures per hour beside it. A range that includes 1 is **not
shown to matter in this data**, offered as *supports, no modelled impact*. If
service timing barely varies (almost always on time, or never), or there are
fewer than five failures, it says the effect can't be estimated rather than
give a number. **Use** fills the fields with the source **Fitted** and keeps
the fit as the record's evidence; Save keeps it.

### Responses: what's done if it fails, or when it's found

Every failure mode can say what's done when it happens anyway, whatever its
decision (replace the spindle, swap in the spare pump), and, on one a check
serves, what's done when an inspection finds it early. Both are tasks on the
**Maintenance** tab, raised by the event, and are edited there with their
labour, parts, cost and the cost of the failure itself.

In the failure mode's details, under its consequence, **Responses** says each
in one line: *If it fails: Replace drive belt (1.5 h, $85) · Edit in
Maintenance ›*, or *No response if it fails · Add in Maintenance ›*. **Add
response if it fails…** and **Add follow-on…** in the failure mode's menu open
the same form on the Maintenance tab. The decision itself stays here.

The forecast takes their hours, spares and cost for each failure (or find) it
expects. With nothing recorded, the failures are still counted, and the
forecast lists the gap under **Not counted**, with **Add** opening the form. A
failure's cost comes from the response unless a cost of the failure is typed on
it; with no P-F interval on the check, the finds aren't counted (every failure
goes to the corrective line) and the forecast says **Add the P-F interval**.

## Working out the interval

Each scheduled task's details have **Interval based on**: **Calculate…** (or
**Change…** once there's a calculation) opens the calculator the kind of task
calls for in place, under the line, not in a dialog. It says in a sentence or
two what it works out, and starts from what
the failure mode already has: its linked model or analysis, and the failures
recorded at the position, or the calculation saved with the task, which it
works out again at once. Anything it assumed says so; change any input and
press **Calculate again**. **Use** saves the interval with the calculation,
which becomes (or replaces) the task's evidence.

- **On condition: the P-F calculator.** A failure often gives a warning first
  (a noise, a leak, a rise in temperature). The time from that first sign to
  the failure is the P-F interval, and it's all the calculator needs: check at
  least every half P-F interval. If acting on a warning takes a while (ordering
  the part, planning the shutdown), give the **time needed to act**: when the
  P-F interval less that time (the net P-F interval) is shorter, that's the
  limit. Costs only matter for whether the check pays for itself, not for the
  P-F interval: add how many failures a year to expect and what a check, a fix
  in time and a failure cost to see the cheapest interval too. On a safety or
  environmental failure the costs are tucked behind **Show costs**: the task
  must make the risk tolerable whatever it costs. A task done by use (cycles,
  flight hours) can give the P-F interval in its own unit: the answer is then
  in that unit, without costs. It says which unit the answer is in.
- **Failure finding: the test interval.** Give the protective device's failure
  rate (or pick its model) and the target: the most it may be failed when it's
  needed. 1% is filled in as a common starting point for safety, marked
  *assumed*. It finds the longest test interval that meets the target and
  shows yours beside it, for example *1 month → 0.42% unavailability*. Costs
  are optional: the test cost, the demand rate and what a demand on a failed
  device costs add the cheapest interval (clear the target to use that alone).
- **Replace at age: the replacement age.** The same calculation as
  [optimal replacement](/guides/optimal-replacement-interval), from a
  non-repairable model and the planned and unplanned costs, in the model's
  time unit.

**Use N months** writes the interval on the task, rounded down to hours, days,
weeks, months or years so the task is never later than the calculation, and
adds one paragraph to the failure mode's **Notes and rationale** saying what
went in and what came out. When the decision has no evidence yet, the
calculation is saved as a strategy analysis and linked as its evidence, so the
evidence check can read it: a task further apart than the P-F interval, or than
the longest that meets the target, shows as contradicted.

## Optimise a task from its model

How often a task is done rests on the life model of the failure it prevents,
so the task itself has **Optimise…**: on the Maintenance tab, in its row's ⋯
menu and beside **How often** in its details. It opens across the table, the
tree kept beside it, with one section for each failure mode the task prevents:

- **The model it rests on.** The one the interval was last optimised on, the
  decision's evidence, or the position's model for that failure mode, said
  which. A degradation model counts by its time to the limit. Pick another
  from the position's models or your own; with none linked, it says so and
  offers the same choice, or fitting one on the Modelling tab.
- **What it works out, by the kind of task.** Replace at age: the replacement
  age with the lowest long-run cost, the planned cost being the task's own
  (its LSA's labour and parts, or the figure typed on it) and the unplanned
  cost what a failure costs (a figure saved before, its class's, or typed
  here). It shows the optimal replacement age and the cost rate against
  running to failure as labelled figures, with how far the best age moves
  across the model's 90% parameter bounds, then the cost curve. Check
  condition: half the P-F interval (**Check every**, the P-F figure, and the
  current interval against the P-F limit). Check a hidden function: the
  longest test interval that meets the target unavailability (**Test every**,
  the share of time failed when needed, **At the current interval**: that
  share on average over the task's interval now, against the target, and
  **Failed today**: the chance the device has failed since its last test, from
  the task's last-done date). With no interval found, the figure reads *None found* and the line
  under it says why. Routine work, a task that
  restores only part of the age, and run to failure have nothing to optimise,
  and say so.
- Change any input and press **Calculate again**.

**Use every 96 h** (or whatever it found) sets the task's interval in its own
unit (running hours meet the calendar at the position's duty), saves the
calculation as a strategy analysis, so it's listed under Strategy too, links
it as the failure mode's evidence, and adds one line to the notes. The
evidence check then reads it: *supported* when the task matches.

Both places show the link: the task's details say which model its interval
rests on, and the model's row on the Modelling tab (and the model's own page)
say *Sets the interval of: Replace spark plugs (every 96 h)*. When the model is
refitted, the task's evidence says its optimum may have moved and offers
**Re-optimise…**. The interval never changes by itself.

### Optimise a supporting task: its break-even

A supporting task with an impact (**If it isn't done: failure rate × k**) gets a
**break-even** in **Optimise…**, not an interval: it pays for itself if one
doing costs less than the failures one interval of it holds off. For an oil
change the engine's life assumes every 250 h, at × 2.5 if it isn't done, with
0.688 engine failures expected in 7,300 h at $180,000 each: $180,000 × (0.688 ÷
7,300 h) × 1.5 × 250 h = about **$6,360** a change (**Break-even, one
doing**), against its $562.50 (**It costs**, shown as a share of the
break-even): one doing costing less than the break-even pays for itself. With
an inspection finding some problems early, a problem costs the follow-on for
the share found and the corrective response for the share missed, so the
break-even is lower. A failure mode with no cost of a failure is left out and
listed. One number can't place an interval: that needs a curve of how the
failure rate changes with the interval, fitted from data on the time since
service, and Optimise says so.

## Read the evidence check

Each decision's **Evidence check** shows one of these:

- **Supported** — the evidence agrees with the decision.
- **Contradicted** — the evidence points the other way. A run-to-failure
  decision linked to a wear-out model is the common case. So is a check set
  further apart than its P-F interval (or than the longest that meets the
  target) allows: it can miss failures.
- **Shorter than its evidence** or **Longer than its evidence** — a
  task set at less than half, or more than twice, the interval its evidence
  supports (a fixed-interval task's cost-optimal interval, or half a P-F
  interval for an on-condition check). The line underneath gives both intervals: *set every
  25 hours … the cost-optimal interval its evidence supports, about 101
  hours: done about 4 times as often as the evidence needs*. It's not a
  verdict: a warranty, a shutdown plan or a safety margin can be good
  reasons. Whether the difference is worth it is your call; the check shows
  the numbers.
- **Inconclusive** — the evidence can't decide it. The line underneath says
  why: the wrong kind of analysis, mismatched units, or a fit with no
  confidence interval.
- **Stale link** — the linked analysis or report has been deleted, or the
  function's notes have been cleared.
- **Report linked** or **Notes linked** — a report or a function's notes and
  rationale are linked. Nothing is worked out from them, so it never says
  supported or contradicted. Click it to open the report, or the function's
  notes beside the table.
- **Model linked** — a fitted life model is linked to a fixed-interval (or
  uneconomic run-to-failure) decision. It shows how the item fails, but not
  which interval pays: run **Optimal replacement** on it and link the saved
  analysis to have the interval checked. The picker lists your life models
  after the saved analyses.

A decision with nothing linked yet shows **Not linked**, quietly: plenty of
decisions are made from judgement, and linking evidence is optional. Its
Details offer **Link evidence…** (under **Evidence** in step 3)
when you're ready. Redesign and accept-risk
decisions need no evidence, so they show no status unless you link a report
or a function's notes.

The picker opens on **Found here**: what's on record for the failure mode,
its position and the position's class, nearest first. That's the life models
attached there and the class's model, saved analyses run on them, the failure
history (the position's and the class's pooled one), condition readings and
failure reports. Search by name, date or failure mode, or pick one kind. A
model or a saved analysis is checked against the decision. A history,
readings or a failure report is linked, not checked. Nothing is linked until
you pick one and save.

To rest the decision on recent lives only, pick a failure history and fill in
**Only the lives fitted** (from and to). You can also open **Fit a life model
on part of the history…**: it fits a Weibull to the items that went in between
those dates and links it. Either way the rationale names the window it rests
on, such as *only 8 lives fitted since 1 Jan 2022 (2 failed)*. A fit on a
handful of failures has wide bounds, so read them before you change an
interval.

The chips beside the position's name, at the top of its panel, count the linked
statuses for that position (*3 supported, 1 contradicted*), and a function's row counts them for
everything inside it. A position with no red and no amber is one whose every
decision you can defend. **Show only → Evidence to look at** lists the
decisions that are contradicted, inconclusive or stale across the whole tree.
A linked report or function's notes are never one of them.

The check runs again every time the tree opens. Refit a linked non-repairable
model with new failures and the status follows the new fit. A decision that
was supported last quarter can turn red this quarter, and the tree tells you.
The **What changed** panel on Home lists the decisions whose evidence changed.

## Import an existing worksheet

If your FMEA or RCM worksheet already lives in a spreadsheet, choose **Import
worksheet…** in the position's row menu (or in the **⋯** menu at the top
right of its panel). Drop in the workbook or CSV, pick the
sheet and header row for a workbook, and map its columns: **Function**,
**Functional failure**, **Failure mode**, **Effects**, **Consequence**,
**Decision / task type**, **Task**, **Interval** and **Interval unit**, and
**Next one counts from** (*the day it was done*, or *the plan's dates*) for the
tasks it makes. A run-to-failure row needs its basis: give it in a **Run-to-failure basis**
column (*random* or *uneconomic*, as the export writes it) or pick it when
you map the decision values. Each
level's notes and rationale has its own column: **Function notes**,
**Standard notes** (for the performance standard on the same row),
**Functional failure notes** and **Notes** (or **Failure mode notes**) for
the failure mode. Only **Failure mode** is required; without a Function or
Functional failure column everything goes under *Imported*. Blank function and failure cells carry down
from the row above, as most worksheets expect.

When every column matched by its name (Reliafy's own export, say), the mapping is
one line, **Columns** · *All 46 matched by name*; open it to change one.

Reliafy lists the distinct values it finds in the consequence and decision
columns, guesses what each means, and lets you correct any guess. Other
columns, such as severity, occurrence and RPN, are kept in each failure mode's
notes. The preview counts what will be added, what the position has already,
and any rows it will skip, before you press **Add to “…”**.

The import only adds. A function or functional failure with the same text is
used as it is, and a failure mode already on the position is left alone, so
importing the same file again adds nothing. Two things fill a blank. A failure
mode already there with nothing decided takes the file's decision. And a
function, performance standard or functional failure already there with no
notes takes the file's; one with notes of its own keeps them. **Export CSV**, beside **Import
worksheet…**, downloads a position's RCM (and everything inside it) one row per
failure mode, with each decision's evidence and status and every row's notes,
in the same layout the import reads.

A **Position** column says which position each row is on, by name, tag or path
(*Escalator 3 › Drive unit › Step chain*), so one file covers an escalator, its drive and
its chain. The export writes it. The preview says how much goes on each
position, and a name it can't find there is a row to fix before anything is
added.

<a id="same-analysis"></a>

### Copy an RCM: the same analysis on like positions

Six escalators that fail the same way need the analysis written once:

1. On the escalator that has it, choose **Export CSV** in its row menu.
2. On the next escalator, choose **Import worksheet…** and pick that file.
3. Check the preview (*The sheet is for “Escalator 1”: each row goes
   on the same place in Escalator 2*), then press **Add to “…”**.

**What comes with it:** functions, performance standards, functional failures,
failure modes and their causes, effects, FME(C)A scores, decisions, notes, and
each task with its interval and how it's done (labour, trade, tools, spares,
consumables, permits, downtime and cost).

**What doesn't:** the evidence linked to a decision, life models, the measuring
point a check reads, counters and readings, when each task was last done, and
work packages. The preview lists the measuring points and the evidence under
**Not brought**. Once the rows are in, it offers this escalator's own measuring
points, each with a name, unit and alarm limits filled in from the file: change
what differs and press **Add**, or **Not now**. Link the rest yourself: a task
counted in hours needs an hours counter on the escalator it's on.

The file's last columns say what each check reads (**Measuring point**,
**Measuring unit**, **Alarm above**, **Alarm below**) and what its interval was
worked out from (**P-F interval**, **Time to act**). **Cost each time** holds a
cost you typed; one worked out from labour and parts is in **Cost worked out**,
and **Not in that cost** lists hours with no trade rate and parts with no price.
On the copy, **Interval
based on** says the same from the notes until you work it out there.

Each escalator then has its own copy. Changing one later doesn't change the others.

### Start from the plan you have

An existing maintenance plan, one task per row with no failure modes yet, is
imported on the **Maintenance** tab, not here: choose **Import maintenance
plan…** in the position's **⋯** menu there (under **More**). Each row becomes a
task on the position, with its interval, unit, task type, **Task ID**,
**Trade**, **Labour hours**, tools, spares and the rest of what it takes, matched
by Task ID (or name) so importing it again adds nothing. (A worksheet here with a row that
has a task and a blank **Failure mode** still adds that row as a task on the
position, as before.)

Then do the RCM and link each task to the failure modes it prevents: in a
failure mode's **Task(s) worth doing**, pick **Existing task** and **Link task**.
The chips beside the position's name count **tasks not linked to a failure
mode**: every task here and below that prevents none (tasks raised by a failure
or a find aren't counted). Click the chip to open the Maintenance tab filtered
to them. There, the **From** column's filter splits tasks added directly into
*Added directly: linked to a failure mode* and *Added directly: no failure
mode*. Beside the evidence chips (*supported*, *interval differs*), that's the
gap between the plan and its RCM: which tasks have a reason, which intervals
differ from their evidence, and which tasks have no failure mode recorded.

## Several performance standards on one function

A function is one job: one verb, one object. How well it must do that job is
often several numbers: flow and pressure; pH, total alkalinity and calcium
hardness. Each is its own performance standard, and losing any one of them is
its own functional failure. Keeping them as a list, rather than a sentence
with *and* in it, keeps the function's words short and lets each functional
failure say what it breaches.

Each performance standard is a row of the tree under its function, and the functional
failures that breach it are nested under it: *pH above 7.8* and *pH below
7.2* under *pH 7.2–7.8*. A performance standard with no functional failure yet says so
in grey at the end of its row (*no failure yet*): a hint, not a rule. From
the rows:

- In a function's row menu, **Add a performance standard…** adds one. In a performance standard's
  row menu, **Add a functional failure…** adds one that breaches it,
  **Edit text** changes its words in the table, and **Delete performance
  standard…** deletes it with the functional failures that breach it and their
  failure modes, after counting them (**Undo** brings them back). To keep the
  functional failures, move them under another performance standard (or **No
  performance standard**) first. Drag a performance standard above or below
  another to change the order (from the keyboard: **Move up** and **Move
  down** in its menu).
- Which performance standard a functional failure breaches is where it sits in
  the tree. Added from a function with one performance standard, it goes under
  that one; with several, under **No performance standard** until you say. To change it, drag it onto another performance standard (or onto
  **No performance standard**, for the whole function, as a total loss is), or
  use **Move to…** in its menu.
- A performance standard's Details have its text and the functional failures
  that breach it. At the foot, **Make this checkable…** opens the limit as data
  (parameter, comparator, value, unit), when it applies and its source, so
  readings can be checked against it later. Once any of it is set, that line
  says what it reads as, with **Edit…**. Each field is kept as you leave it.
- A function that still has its one performance standard as a sentence shows it as one
  performance standard row, with every functional failure under it (there is nothing
  else to breach). The row's menu edits or removes that text; to make it a
  list, pick the function and use **Add a performance standard** at the end of its list, or **Split into
  performance standards…**, as below.

Pick a function and look under **Performance standards** in its Details:

- Each performance standard is one line: one parameter and one limit, such as *pH
  7.2–7.8*. **Add a performance standard**, at the end of the list, adds
  another in place (the **?** by the heading says what makes a good one).
  Each one's **⋯** has **Edit…**, **Move up**,
  **Move down** and **Remove…**; on a computer you can also drag one by its grip
  to change the order. **Limit…** unfolds the
  structured fields in **Edit…** (parameter, comparator, value, unit), **when** it applies
  (a condition such as *while the filter pump runs*, which is never a
  performance standard on its own) and its **source** (*AS 1926.3*, *the E25 manual*).
  Keep the text as the thing people read; the structured limit is optional.
- A function that had one performance standard before shows it as the first item. The
  moment you add a second, that text becomes the first item of the list,
  as written. Nothing is split for you: if the old text was a list joined by
  semicolons, **Split into performance standards…** proposes one performance standard per part, lets
  you edit each line or drop it, and writes them when you confirm.
- Put each functional failure under the performance standard it breaches: *pH above
  7.8* under *pH 7.2–7.8*; *No flow* under **No performance standard** (the whole
  function). It is a hint for the reader, not a rule: in a function's Details each performance
  standard with none says *No functional failure yet*, so you can decide
  whether those are performance standards of this function at all.
- A performance standard that needs its own verb is another function: *produce chlorine*
  and *not raise the pH* are two jobs.

In a worksheet, every distinct performance standard cell under a function is one performance standard (a
row with the function and a performance standard alone lists one), and when a function
has a list, a functional failure's row names the one it breaches; **Export
CSV** writes them that way, so a sheet reads back with each failure under its
performance standard.

## Move things around: drag and drop, and Undo

In a workshop the analysis changes shape as people talk. On a wide screen you
can drag rows in the RCM table to rearrange it:

- **A function** onto another position (it takes its performance standards, functional
  failures, failure modes and tasks with it), or above or below another
  function to change the order.
- **A performance standard** onto another function, on any position. It takes
  everything under it: the functional failures that breach it, their failure
  modes, decisions and tasks. The label says what moves, for example "the
  performance standard “At least 0.5 m/s” and its 3 functional failures". Drop it above or
  below another performance standard to change the order.
- **A functional failure** onto another function, onto a performance standard (it then
  breaches that one) or onto **No performance standard**, or above or below another
  functional failure.
- **Failure modes** onto a functional failure, on this position or another. To
  move several at once, pick them with Ctrl-click (Cmd-click on a Mac) or
  Shift-click, then drag one of them; the label shows how many.
- **A task**: drag a failure mode's **Task** cell onto another failure mode. The
  task moves there and stops preventing the mode it came from.
- **A task's own row** (under its failure mode) is copied, never moved: drag it
  onto another failure mode on the task's position, or on a position inside it,
  and the label says **Link here** with a **+**. The task then prevents both
  (each row says **Serves 2 here**). It joins that mode's decision as another
  task, or becomes its task, or is listed under **Tasks linked before the
  decision** when the mode has none yet. Any other row refuses it. From the
  keyboard, the task row's menu has **Link to another failure mode…**.

While you drag, a line shows where it will go (above, below), or the row is
outlined (inside). If it can't go there, the pointer changes to a no-entry sign
and the label says why before you let go: for example, the other position
already has a failure mode with the same name, a task has work done on it,
or failures are recorded against a mode. A task's open work orders move with
it, and the note says which. Press **Esc** to cancel a drag.

A task by use keeps counting the same measurement when it moves, as long as
that measurement is on the new position, a position above or below it, or the
item fitted there. When it isn't (a task counting Truck 12's engine hours,
dropped on Truck 14), the drop asks what it should count there: a measurement
on the new position in the same unit (with its reading when the task was last
done, typed in or worked out from the date), the old one anyway, or calendar
time instead.

Each drop is done in one go, or not at all: if one failure mode under a
performance standard can't move, nothing does. A note at the bottom of the page
says what moved and has an **Undo** button (or press Ctrl+Z, Cmd+Z on a Mac,
while it shows). Undo puts everything back where it was, in the same order,
with each functional failure breaching the same performance standard as before. A link
between functional failures that a move took away (both ends must be on the
same tree) is named in the note and isn't put back by Undo: link them again if
you need to.

**Move to…, without dragging:** every function, performance standard,
functional failure and failure mode has **Move to…** in its row menu
(right-click, its **⋯**, or Shift+F10) and in the **⋯** at the top of its
Details; a failure mode with a task also has **Move a task…** (under **More ›**
in its row menu). It opens the
tree, with a search box: the places it can go can be picked, and the rest are
greyed, with the reason when you point at one or tap it (*A failure mode goes
under a functional failure*). A function goes on a position; a performance
standard under a function; a functional failure under a performance standard
or a function's **No performance standard**; a failure mode under a functional
failure or a position's **Not under a functional failure**; a task on a
failure mode or a position. Pick one and the dialog says what will happen,
with the same checks a drop has, then press **Move**: it's the same move, with
the same **Undo**, and the row is picked in its new place.

To change the order from the keyboard or on a phone, where there's no dragging,
the row's menu also has **Move up** / **Move down** (a performance standard's
too).

## Show the working behind a performance standard

Some performance standards come from sums, not a book: how much chlorine a pool needs from
its volume, its sunlight and its swimmers, or how many tonnes an hour a belt
must move to keep a silo filling. Write that working in the function's
**Notes and rationale**, the first section of its Details. The box says so:
*Why these limits: the working, the data and the sources behind the
performance standard.* There is one place for it, not two.

- Write in Markdown if you like: headings, lists, tables, bold, code and
  links. The notes show formatted. Images and raw HTML are not shown. A
  function's notes can be up to 25,000 characters.
- **Attach a PDF…**, at the end of the section, keeps a PDF of the working with
  the function, up to five, each up to 20 MB. Open one from its name; its
  **⋯** menu downloads, replaces or removes it.
- From one of the function's performance standards, open Details and choose
  **open them** to go to the function's notes.

A working written before November 2026, when it had a section of its own, now
shows inside the notes, under a **Working** line. Nothing is lost: the next
time you save the notes, both are kept as one text. Over a spreadsheet, the
function's notes travel in the **Function notes** column. A **Standard
working** column in a sheet you import is added to a new function's notes.
PDFs are not part of the file.

## Working top down or bottom up

Because the RCM sits on the tree, a functional failure can be caused by
functional failures elsewhere on the same tree: usually on the positions inside
it, but also on a position beside it or on the same position. Say a swimming
pool's *Free chlorine below 1 ppm* is caused by *No output* on the salt
chlorinator, a few levels down (or beside the pool water, at the same level).
Link them, and the failure modes and decisions for that cause are answered
once, on the chlorinator, not again on the pool. A pool shell that cracks
because the ground heaves links two functional failures on the same position.

- **From the effect:** right-click the functional failure and choose **Link
  to a cause…**. The list starts with its own position and the positions
  inside it, then the rest of the tree, branch by branch; type a name, a tag or
  a failure in the search box to search the whole tree. Tick the causes. If one
  isn't written yet, press the position it's on: type its function, how it
  fails to do it and, if you like, its failure mode. It is all written and
  linked together.
- **From the cause:** right-click the functional failure and choose **Link to
  an effect…**. The list starts with its own position and the positions above
  it, then the rest of the tree.
- Reliafy refuses only a failure causing itself, a loop (A caused by B caused
  by A) and a cause on another tree, and says why.
- Under the higher failure each cause shows as a row starting **↳**, with the
  position it is on. Click it to go to the real row. The lower failure shows
  **↑ 1** (or more) to say it causes another failure; click that to go to it.
- A failure explained by its causes needs no failure modes of its own. Its
  Decision cell reads **Explained below**, or says how many are still to
  decide.
  Add failure modes at the higher level only for causes that belong to that
  position itself.
- **Remove the link** (last in the row's menu), or **Unlink** in the failure's Details, takes a link
  off. If it was the only explanation of the higher failure, Reliafy asks first.
- The **Caused by (below)** column in the exported CSV holds the links, written
  as *Position › Functional failure*. Importing a worksheet with that column
  links failures that are already written on positions inside the one you
  import onto.

## What every account gets

RCM on the asset tree is part of every account, with the same evidence checks
on every plan. The tree, its RCM and the saved models and analyses it cites
all live in the same workspace, so in a
[team workspace](/guides/work-as-a-team) everyone in the team works on the same
tree.

## Where to go next

The two analyses most RCM decisions cite have their own guides:
[find the optimal replacement interval](/guides/optimal-replacement-interval)
and [set a failure-finding interval](/guides/failure-finding-interval).
On-condition decisions cite a degradation model; see
[predict failure from condition measurements](/guides/degradation-modelling).
