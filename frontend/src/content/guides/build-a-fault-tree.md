---
title: "Build a fault tree"
task: "How do I work out how likely something bad is, from the failures that cause it?"
category: "Reliability block diagrams"
prerequisites: "A list of the failures that can cause the event, with a failure rate, a saved model or a probability for each. A guess is fine to start with, if you mark it."
related_href: "/systems/fault-trees"
related_label: "Open Fault trees"
order: 12
---

A fault tree starts from the thing that must not happen, the **top event**
("loss of cooling to the reactor", "no water to the tank"), and works down to its
causes. The answer it gives first is **how likely the top event is**. Then it
tells you **which combinations of failures cause it** and **which failures
matter most**.

A fault tree and a [reliability block diagram](/systems/rbds) describe the same
system from opposite sides: the diagram says when the system works, the tree
when it fails. Use whichever matches how you think about the system. You can
turn a tree into a diagram at any time.

## The pieces

- **Basic events** are the failures at the bottom of the tree: "Motor 1 fails",
  "Pump seal leaks". Each one needs its failure data.
- **Gates** combine them:
  - an **OR** gate occurs when **any** of its inputs occurs (the pump stops if
    its motor fails or its seal leaks);
  - an **AND** gate occurs only when **all** of its inputs occur (both pumps
    must fail before there's no flow);
  - a **vote** gate occurs when **at least k** of its inputs occur (two of
    three sensors failing, say). Switching a gate to vote starts k at a
    majority of its inputs (2 of 3), or at what its name says ("2 of 3 pumps
    down"); a vote of 1 is an OR, and the editor says so. A name that states
    the vote follows k when you change it;
  - a **NOT** gate occurs while its one input has **not** occurred ("the
    relief valve works"). A tree with a NOT gate is *non-coherent*: a failure
    can make the top event less likely.
- **Dynamic gates** care about the **order** failures happen in:
  - a **PAND** (priority AND) gate occurs when all its inputs occur **in order**,
    first to last (the controller fails before the motor it protects);
  - a **SPARE** gate is a primary (its first input, an event or a gate) and its
    spares (basic events), each switched in when the one working fails. It
    occurs when all have failed. Its **Dormancy** says how a spare ages while it
    waits: 0 is a **cold** spare (it can't fail in reserve), 1 a **hot** one
    (it ages as if working), anything between a **warm** one;
  - a **SEQ** gate's inputs (basic events) can only occur in order: each starts
    to age when the one before it occurs.
- The **top event** is the gate at the very top.

A basic event can sit under more than one gate: a shared power supply that
feeds two pumps, for example. It's a **repeated event**, and Reliafy counts it
once, so the shared cause isn't hidden. Two events that only share a name are
two events, and the page says so.

## Build the tree

Open [Fault trees](/systems/fault-trees) under System models and press
**New fault tree**. The tree shows as an outline: the top event first, and each
gate's inputs indented beneath it.

1. Select the top event and give it a name that says what must not happen
   ("No water to the tank"). Choose its gate in **Gate type**: OR, AND, vote or
   NOT, or a dynamic gate (PAND, SPARE, SEQ) from the list's second part.
2. Use **Add gate** and **Add basic event** to build the tree downwards. Every
   row has a **⋯** menu (or right-click the row) to add, rename, change the
   gate (to OR, AND, vote or NOT; dynamic gates are chosen in **Gate type**),
   move a row up or down, move it into the gate above or out of its
   gate, or delete it. Deleting a gate deletes its whole branch.
   To put an event under a second gate, select that gate and pick it in **Add
   an event already in the tree**.
3. Select a basic event to give it its **failure data**:
   - **Life model**: a model you've saved under Models, a failure rate or a
     mean life (MTBF), or Weibull parameters, just as an RBD block takes. Each
     row shows its rate, all in one unit: per million hours when the tree is in
     hours and any rate is below 0.001 an hour, otherwise per hour;
   - **Fixed probability**: a probability that doesn't change with time, such
     as a failure on demand or an unavailability (q);
   - **Not yet**: you can save a tree that isn't finished.
4. If a number is a guess, tick **This is a guess (placeholder)**. Every result
   then says which events are guesses, so nobody mistakes them for data.
5. Set the **Time unit** your rates and models are in, and press **Save**. The
   first save asks for the tree's name, starting from the top event's.

## Read the results

The results appear under the tree as soon as every gate has inputs and every
basic event has data: the figures first, as tiles (the top event probability,
the reliability, the number of minimal cut sets and the largest cut set's share).

- **Top event probability**: the chance the top event has happened by the
  time shown, with the **reliability** (the chance it hasn't) beside it.
  Reliafy picks the time where it reaches about 10% (reliability about 90%);
  type another time in **Running time** and press **Evaluate**. The time you
  type is saved with the tree when you **Save**, so it opens at that time next
  time; clear the box to go back to the 10% time. When every
  event is a fixed probability, time doesn't matter and there's one number.
- **Top event probability over time**: the same, as a curve.
- **The tree, drawn**: the gates and events with each one's probability. **PNG**
  and **SVG** save it as a picture for a report, as it's drawn (folded gates stay
  folded). **CSV** beside the cut sets saves that table.
- **Cut sets**: each smallest group of basic events that, failing together,
  cause the top event. A cut set of one event is a single point of failure.
  They're listed most likely first, with each one's share of the top event.
  Cut sets overlap, so the shares can add to more than 100%, and the cut sets
  added up come to a little more than the top event. Both figures are under the
  table.
- **Importance**: how much each basic event matters. **Criticality** is the
  share of the top event it accounts for; it's the place to start improving.
  Birnbaum, Fussell–Vesely, RAW and RRW are the standard measures, explained
  on each column's heading.

Every figure is exact, worked out by the same engine as an RBD's fault tree
view. It's free on every plan. The line under the tiles says how the numbers
were found.

### With a NOT gate

The top event probability is still exact, from the tree's decision diagram.
Minimal cut sets don't exist when an event *not* happening can cause the top
event, so the table lists **prime implicants** instead: the smallest groups of
events happening **and of events not happening** ("not Relief valve fails")
that cause the top event. The tile counts them.

Importance shows **Birnbaum** (negative when an event happening makes the top
event *less* likely) with **P(top | occurred)** and **P(top | not occurred)**.
Criticality, Fussell–Vesely, RAW and RRW assume no NOT gates, so they aren't
shown.

### With dynamic gates

The top event probability is worked out by **numerical integration** of each
dynamic gate over its inputs' distributions (to about one part in a billion),
with the rest of the tree exact. Because the order of failures matters, there
are **no cut sets and no importance measures**; the curve, the drawn tree and
each gate's probability are shown.

That exact answer needs each dynamic gate to be an independent part of the
tree: nothing under it is used anywhere else.

### Dynamic gates that share basic events (Pro)

When a dynamic gate shares a basic event with the rest of the tree (or with
another dynamic gate), the tree can only be **simulated**. Simulating it is
part of Pro; without Pro the results show what Pro adds instead, and an exact
tree (each dynamic gate with inputs of its own) stays free.

The simulation runs 200,000 histories, in 20 batches of 10,000, of the parts
of the tree that hold the shared dynamic gates, and keeps the rest exact. The
result says **Simulated** and shows:

- the top event probability, the mean of the batches;
- its **90% range** (two-sided), from the spread between batches: how far
  chance in the simulation could have moved the number from the exact answer;
- the **seed**: the same tree, time and seed give the same numbers again;
- the curve over time with its 90% range as a band, and each gate's
  probability (simulated, without a range, where it can't be worked out
  exactly).

As with any dynamic tree, there are no cut sets or importance measures. Over
the API and from an AI agent, `analyse fault_tree` answers the same way and
takes a `seed` to repeat a run.

## Turn it into an RBD, or export it

- **Open as RBD** (OR, AND, vote and SPARE gates) saves the tree as a new
  block diagram: an OR gate becomes
  blocks in series, an AND gate blocks in parallel, and a vote gate a *k*-of-*n*
  block. A SPARE gate becomes one standby block with the gate's dormancy (0
  cold, 1 hot, between them warm) and its units in the gate's order, but only
  where that is exact: its primary and spares must be basic events with a
  failure model, used nowhere else in the tree. Otherwise Open as RBD says why
  and you analyse the tree here. NOT, PAND and SEQ gates have no block-diagram
  form. Its numbers match the tree's. A fixed-probability event becomes a
  block with no model (a block needs a life), and a note says so: set its model
  in the builder before you calculate. The RBD doesn't follow later edits to
  the tree.
- **Export Open-PSA XML** (in the **⋯** menu) writes the tree in the Open-PSA
  format other fault-tree tools read. Exponential and Weibull events keep their
  models; any other model is written as its probability at the time shown, and
  the file says which. NOT gates are written as Open-PSA `not`; Open-PSA has no
  dynamic gates, so a tree with them can't be exported.
- **Import** on the Fault trees page reads Open-PSA XML and Galileo `.dft`
  files as fault trees. An Open-PSA `not` comes in as a NOT gate (an RBD
  import still refuses it). A Galileo file's spare gates (`csp`, `wsp`, `hsp`) come
  in as SPARE gates, and `pand` and `seq` as PAND and SEQ. See
  [Import a diagram](/guides/import-a-diagram).

## Limits

- **XOR, NAND, NOR and INHIBIT gates aren't gates here**: build XOR, NAND and
  NOR from AND, OR and NOT, and INHIBIT as an AND with its condition as a basic
  event. **Priority-OR and functional dependency (FDEP) gates aren't
  supported** yet: a file that uses them is refused with a note.
- A tree can't hold both NOT gates and dynamic gates.
- A SPARE gate's spares and a SEQ gate's inputs are basic events, each held by
  one such gate only.
- A tree holds up to **500 gates and basic events**. For a bigger system,
  build an RBD with sub-systems.
- Basic events are independent apart from repeated events. Common-cause groups
  are in RBDs, not fault trees yet.
- Repair isn't modelled: a fixed probability can stand for a steady-state
  unavailability.
