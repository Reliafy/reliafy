---
title: "Model a network: will two points stay connected?"
task: "How reliable is the connection between two points, or all the points, of a pipeline, grid or communications network, where flow can go either way?"
category: "Reliability block diagrams"
prerequisites: "A sketch of the network: the points that can fail, how they link up, and a non-repairable model for each."
related_href: "/systems/b"
related_label: "Open the RBD builder"
order: 39
---

A block diagram has a direction: from input to output, through series and
parallel paths. Many real systems don't. A water main, a power grid or a
communications network is a mesh, and what matters is whether two points (a
plant and a town, a substation and a feeder) stay **connected by some path of
working elements**, whichever way it runs.

Some meshes can't be drawn as series and parallel at all. The classic is the
**bridge**: two routes with a tie across the middle that can carry flow either
way. A **Network** diagram handles these directly.

## When to use a network

Use a network when:

- links can carry flow in either direction, and
- the question is "are these two points still connected?", or "is every point still connected to the rest?"

Use an ordinary block diagram when the logic has a direction, or needs voting
(*k*-of-*n*), common-cause groups, repair or a safety function. A network
supports none of those, and it isn't repairable.

## Build it

Open **Modelling → System models → RBDs** and choose **New network** from the **⋯** menu
([start one now](/systems/b?kind=network)). On any diagram you can also press the settings button in the toolbar (it reads something like "Hours · Non-repairable")
and set **Kind** to **Network**. The RBD list marks each one **Network**. The canvas works as usual, with three
differences in meaning:

- Each **block** is a point that can fail, with a non-repairable model. A pipe segment or
  a line that can fail is drawn as a block between the points it joins.
- Each **connection** is a link that works both ways and never fails. Its
  direction on the canvas is ignored: wire it whichever way is easier.
- The two **terminals** are the points whose connection you care about: the
  input and output by default, which never fail. You can choose any two blocks
  or junctions instead (a junction never fails either, so it stands for a
  substation or a switching point).

A network's connections are drawn as straight lines between what they join. To have the points and lines placed
for you, right-click the canvas and choose **Auto-arrange**: points sit about as far apart as the lines between
them are long, and each block sits on its own line.

If the lines are already in a spreadsheet, import it instead of drawing it: one row per line, with its **Name**,
**From** and **To** (the points it joins, by any name), its distribution and its parameters. Press **Import** on
the RBDs page. The points are made from the names in From and To, and a ring is fine.

Add blocks with **+ Add block** or a right-click on the canvas, and set each
block's non-repairable model by double-clicking it, as in any diagram.

Where several lines meet (a switching point, a busbar, a pipe tee), add a
**Junction** from **+ Add block** and connect each line to it. A junction never
fails and joins every line connected to it, so four lines meeting at a point
take four connections, not one between every pair. Right-click a junction and
choose **Rename…** (or select it and press F2) to name it ("A", "Substation 2"):
the name shows under its dot. An unnamed junction is listed in **Connect to**,
**From** and **To** by its number and the blocks wired to it ("Junction 1,
joining Line 1, Line 3, Tie line"), so you can tell them apart. **Voting node** isn't
offered in a network: any working path joins the terminals, so a vote has no
meaning there. The two ends, **In** and **Out**, can be renamed the same way ("Plant", "Town").

![A water main as a network: a plant and a town joined by four lines, with a tie line across the middle](/guides/img/network-01-builder.png)

The example is a water main. The plant (input) feeds the town (output) through
two routes, Line 1 then Line 3, or Line 2 then Line 4. A tie line joins the two
routes halfway, at the junctions North and South, so water can cross from either route to the other. Each line
has a Weibull life with a scale of 40 years and a shape of 1.2; the tie line,
30 years.

## Read the result

Open the **Calculator** tab. Choose what must **Stay connected**:

- **Two points**: the two you pick under **From** and **To**.
- **Every point**: every junction, with the input and output if lines are wired to them. This is the
  question for a ring that feeds several substations: is every one of them still joined to the others?
- **Some points**: the ones you tick.

Then give a time under **At t**. Left blank, the time is chosen where the connection is
about 90% reliable. The time is kept with the diagram. Nothing is repaired: a block that has failed stays
failed. With repairs the chance of staying connected would be higher.

![The network's result: reliability at 10 years 93.17%, Plant to Town connected](/guides/img/network-02-result.png)

The result is a row of figures, with how it was worked out (exactly, or
simulated) under them:

- **Reliability at** the time you chose: the chance the terminals are still
  connected then. For Plant and Town at 10 years, **93.17%**.
- **Mean time until they part**: the expected time until no working path joins
  them, here **32.2 years**.
- **Most to gain**: the block that would add the most if it never failed, and how many percentage points. It
  can differ from the most important one below, because a block that rarely fails has little left to improve. It's the block to
  spend on first.
- **Most important block(s)**: the blocks with the highest Birnbaum importance: the largest difference in the
  connection's reliability between that block working and that block failed, in percentage points. It's the
  block you can least afford to have out.

The curve shows the chance of staying connected over time.

What did the tie line buy? Take it out and the same network is two independent
routes, an ordinary parallel system: 90.1% at 10 years and a mean of
30.4 years. The tie line adds about three points of reliability at 10 years,
even though it's the least reliable element in the network.

**Importance and details** lists every block at the chosen time, the most to gain first:

- **Points gained**: how many percentage points the connection's reliability would rise by if the block never
  failed. In the example each of the four lines would add 3.27 points and the tie line 0.958, so perfecting any
  one line is worth about three and a half times as much as perfecting the tie.
- **Birnbaum**: the connection's reliability with the block working, less its reliability with the block failed
  (0.189 for each line, 0.0408 for the tie).
- **Criticality**: of the times the points are parted, the share where mending that block alone would join them
  again.
- **Its own reliability** at that time.

**What parts them** lists the smallest groups of blocks whose failing together is enough to part the points.
In the example: Line 1 with Line 2, Line 3 with Line 4, and two groups of three that include the tie. When no
block alone parts them, the first line says so: **One block alone (N-1): none**. Every size of group is looked
for on a network of up to 12 blocks. On a larger one the heading says how many together were looked for (three
at 30 blocks).

With three or more points, **Each two points** lists the chance each two of them are connected, the lowest first,
so you can see which places are worst off (up to 12 points).

A link you share, or a report with the network in it, shows the diagram and this same result, at the time you
chose. In a report you can set another time for that page.

### Two points, or all of them

The two questions have different answers, and the chance for every point is always the lower one. Six
villages on a ring of paths, A-B-C-D-E-F-A, each path flooded out 0.1 times a year, with a footbridge from B to E
lost 0.15 times a year, and nothing mended in the year: after it A and C are still connected with a chance of
**96.22%**, and all six with a chance of **94.21%**. The mean time falls from 6.2 years to 4.3. The worst-placed
two are A and D, and C and F, at **96.12%**.

## How it's worked out

The network's reliability is worked out **exactly**, with a decision diagram
built link by link, so a network with many paths costs no more than one with
few. A very large network is simulated instead (20,000 networks, with a fixed
seed so the figures repeat), and the note under the figures says so.

The **Fault tree**, **Design** and **Targets** tabs are for block diagrams. On a
network they point you back to the Calculator.

## Where to go next

For directed systems with redundancy, voting or repair, see
[build a reliability block diagram](/guides/build-an-rbd). To check what a
redundant system really gains when its parts share a cause, see
[common-cause groups](/guides/common-cause-group).

The analysis comes from [RePyability](https://github.com/derrynknife/RePyability),
an open-source Python library, whose
[documentation](https://derrynknife.github.io/RePyability/) covers its
analyses in code.
