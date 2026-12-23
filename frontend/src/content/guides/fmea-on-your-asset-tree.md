---
title: "Score failure modes as an FMEA or FMECA on your asset tree"
task: "How do I build an FMEA or FMECA on my equipment: score severity, occurrence and detection for each failure mode, get an action priority and RPN, and work out criticality?"
category: "Maintenance strategy"
prerequisites: "An asset with at least one position in it."
related_href: "/asset-register"
related_label: "Open Assets"
order: 26
# FME(C)A scoring is open to every account (22 Dec 2026). The RCM tab isn't yet: whatever needs
# it goes in "If you also have the RCM tab", at the end, never in the steps.
---

A failure mode effects analysis (FMEA) asks three questions about every
failure mode: *how bad is it, how often does it happen, and would we catch it
first?* Each answer is a score from 1 to 10. Together they rank the modes, so
the design or maintenance effort goes where it matters. An FMECA adds the
*C*, criticality: a number built from the failure rate, so modes can be ranked
by how much loss they are expected to cause, not only by opinion.

In Reliafy, the FMEA sits on your asset tree, so each failure mode belongs to
the fan, motor or damper it happens to.

## Open the FME(C)A tab

Open **Assets**, open an asset, and pick the **FME(C)A** tab (on a narrow screen it
may be under **⋯** at the end of the tabs). If you have no assets yet, add one, or
bring your hierarchy in with **Import from Excel**.

The tree of positions is the first column. Under each
position sit its functions, and under each function its failure modes, one
row each, the way an FMEA worksheet reads.

## Add a function, then its failure modes

1. Open the row menu of a position (**⋯** on the row, or right-click) and choose
   **Add function**. Say what the position must do: *Move 2 cubic metres of air a second
   through the greenhouse*.
2. In the function's row menu choose **Add failure mode**, and say what goes wrong:
   *Belt slips*, *Blade cracks*. The function's **Details** lists its failure modes
   too, with an add row at the end of the list.
3. Open a failure mode to fill in the rest beside the table, or click a cell of the row
   you've picked (or double-click any cell) to edit it in place. **Tab** keeps what you
   typed and moves to the next cell, so a row can be filled in like a spreadsheet, and
   cells copied from one row of a sheet paste across it: 8, 5 and 3 into **S**, **O** and
   **D**. Writing over a score or a text says what it was, with **Undo**.

The columns beside the tree are the worksheet:

- **Cause** — what brings the failure mode about: *bearing wear from dust
  ingress*.
- **Local effect**, **Next higher effect**, **End effect** — what happens at the
  position itself, at the assembly above it, and to the whole system or
  mission.
- **Detection method** — how the failure, or its cause, would be noticed before
  it matters: a check, a telemetry alarm, a self-test.
- **S**, **O**, **D** — severity, occurrence and detection, each 1 to 10.
- **RPN** and **AP** — the risk priority number and the action priority, worked
  out from S, O and D (below).
- **Criticality (Cm)** — the mode criticality and the operating time it is for,
  such as *0.004 in 100 hours* (below). A mode missing one of the figures shows
  a dash; point at it to see which figure is missing.
- **Recommended action**, with its **Owner**, **Due** date and **Status**
  (Open, In progress, Done).

**Columns…**, in the **⋯** menu at the top right of the panel, adds the figures behind the criticality (failure rate, mode ratio, loss
probability, operating time, severity class). Click a row to open its **Details** beside the table, where the same fields
sit in two groups, **FME(C)A** and **Criticality**, and the RPN and action
priority update as you type.

## Score a failure mode

Each score is a whole number from 1 to 10. The hints beside each field say
what the ends of the scale mean:

- **Severity**: 1 is no noticeable effect; 10 is a hazard with no warning.
  Score the end effect, not the local one.
- **Occurrence**: 1 is almost never; 10 is almost certain over the life of the
  item. If you have failure data, let it set the score rather than a feeling.
- **Detection**: 1 means the current controls are almost certain to catch the
  cause or the failure before it matters; 10 means nothing would.

Two rankings come from the three scores:

- **RPN**, the risk priority number, is simply S × O × D, from 1 to 1,000. It
  is the classic FMEA number, and it is easy to misread: a 10 × 2 × 5 and a 2 ×
  10 × 5 score the same 100, though one is a rare catastrophe and the other a
  common nuisance.
- **AP**, the action priority, answers that weakness. It looks the three scores
  up in a table that puts severity first, then occurrence, then detection, and
  answers **High**, **Medium** or **Low**: *High* means act, *Medium* means act
  or write down why not, *Low* means you may. Reliafy's table follows the
  published AIAG-VDA (2019) action priority rule in its own words; the
  Details show the band each score fell in.

A failure mode with all three scores shows its RPN and AP; one with fewer
shows neither. Function and position rows add up what is inside them: *1 high ·
2 medium*, the highest RPN, and *3 of 5 scored*. The **⋯** beside the tree's
search box filters with **Show only**: **High priority**, **Medium priority**, **Not scored** and
**Has an action open**, each with the number of failure modes it keeps beside it. **RPN at least**,
under them, keeps only the failure modes whose RPN is that number or more: type *200* to see every
mode at 200 and above. The rows stay in the tree's order, with the functions and positions they sit
under, so you can still see where each one belongs. Clear the box, or choose **Reset to the usual
view**, to see everything again. Click a column header to sort the rows under each
function by that column (RPN, AP, severity, criticality or the due date),
highest first; the tree stays as it is.

## Criticality (the C in FMECA)

Scores rank modes by judgement. Criticality ranks them by expected loss, in
the way MIL-STD-1629A describes. In plain words: *how often does the item
fail, what share of those failures is this mode, how likely is it that this
mode causes the loss we are worried about, and over how long?* Multiply the
four and you have the mode criticality number.

The fields, in the **Criticality** group of a failure mode's Details:

- **Failure rate** (λ): the item's failure rate, in failures per hour (or
  whichever unit you set). Say where it came from: entered by hand, read from a
  model, or from your own failure data.
- **Mode ratio** (α): the share of the item's failures that are this mode,
  from 0 to 1. The ratios of an item's modes should add up to about 1.
- **Loss probability** (β): the chance that, when this mode happens, the effect
  is the loss named by its severity class: 1 for certain, 0.5 for probable,
  0.1 for possible, 0 for none.
- **Operating time** (t): the hours the criticality is figured over, such as a
  mission, a year or the design life.
- **Severity class**: I Catastrophic, II Critical, III Marginal, IV Minor.

The formula is C<sub>m</sub> = β × α × λ × t. For a fan's cracked blade,
with a loss probability of 1.0, a mode ratio of 0.5, a failure rate of 0.00008 per
hour and 1,000 running hours, that is 1.0 × 0.5 × 0.00008 × 1,000 = 0.04: roughly
the chance, over those 1,000 hours, of losing the fan to that one mode. The **item
criticality** C<sub>r</sub> of a position is the sum of its modes'
C<sub>m</sub>, shown on the position's row and in its Details, with the sum
per severity class.

Pick a position row on the FME(C)A tab and its Details show the **criticality
matrix**: severity across, occurrence down, and in each cell how many of the
position's failure modes (and those of the positions inside it) fall there,
shaded by the worst action priority among them. Under it, **Highest first**
lists the scored modes by action priority, then RPN: where to start. The modes
with a criticality are then listed by it, highest first.

If a mode has no failure rate, or is
missing its mode ratio, loss probability or operating time, the
**Criticality** cell shows a dash and names the missing figure. Reliafy never
fills in a figure for you.

## Delete a row

**Delete…** is last in every row's menu on the FME(C)A tab, and it deletes the
row with everything under it. A position takes the positions inside it and
their failure modes (as it does on the Summary tab; items fitted there are kept).
A function takes its failure modes. The dialog counts what will go
before you confirm, and **Undo** in the message that follows (or Ctrl+Z, Cmd+Z
on a Mac) brings it all back as it was, scores and all.

## Take the worksheet out

**Export CSV** and **Export Excel**, in the panel's **⋯** menu, write the position's worksheet (it and
everything inside it) one row per failure mode, with every column above.
**Print view** opens the same worksheet as one plain page for printing or a PDF.

## If you also have the RCM tab

Accounts with all of Reliafy Maintenance have an **RCM** tab beside this one. The two
are views of one set of records: a failure mode, a score or an effect written on
either is on the other at once, and nothing is copied.

- **More levels.** An RCM puts two levels between a function and its failure modes: the
  performance standard the function is held to, and the functional failure that is the
  loss of it. A mode added on the FME(C)A tab shows there in a grey **No functional failure
  yet** row. When you're ready, add the functional failure on the RCM tab, then pick
  **Assign to a functional failure…** in the grey row's menu to move every mode under
  it at once. Scores, effects and any decision stay with each mode, and this tab names
  the functional failure in a column of its own.
- **Decisions and tasks.** What to do about each failure mode is decided on the RCM tab.
  The Consequence, Decision and Task columns can be added here with **Columns…**, and
  deleting a failure mode deletes the tasks that serve it alone.
- **The position's own failure rate.** Leave a mode's failure rate blank and its criticality
  uses the position's: its model in use when that has a constant rate, or else its parts
  count. **Rate source** says which. A rate typed on the mode replaces it for that mode.
- **Bringing a worksheet in.** **Import worksheet…** in a position's row menu reads an FMEA
  worksheet, one row per failure mode. A score outside 1 to 10 stops the import with the row
  named. An **RPN** column is only checked: a value that isn't S × O × D is reported, and
  Reliafy's own is used. Both exports read back in.
- **Product designs.** Everything here works the same on a product's design (its
  **Functional structure** tab is the same Explorer).

## Where to go next

An occurrence score that should come
from data starts with [fitting a model](/guides/fit-your-first-model); a
detection score that depends on an inspection interval leads to the
[failure-finding interval](/guides/failure-finding-interval).
