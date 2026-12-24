---
title: "Model a mission in phases"
task: "My system needs different equipment at different stages of a mission: how likely is the whole mission to succeed?"
category: "Reliability block diagrams"
prerequisites: "A block diagram (non-repairable, or repairable for its next mission) with life models on its blocks, and the mission's stages with their durations."
related_href: "/systems/rbds"
related_label: "Open your RBDs"
order: 35
---

Many missions don't need everything all the time. An aircraft needs its
landing gear to take off and land, but not in the cruise. A batch reactor
needs its heater only to warm up. A standby generator needs its starter only
to start.

A phased mission splits the mission into stages, each with its own duration
and its own idea of "working". The catch is that the equipment carries its
history from one phase to the next. A unit that fails while it isn't needed
is still broken when the next phase needs it. So you can't just multiply the
phases' reliabilities together: Reliafy works the mission through in order.

This guide uses a short flight: an engine, two hydraulic pumps and the
landing gear.

## Set up the phases

Phases belong to a non-repairable diagram, or to a repairable one as its
**next mission**: nothing is repaired during it, so each block runs on its life
to its next failure and one that fails stays failed to the mission's end. A
block whose model is a repairable process (Crow-AMSAA and the like) has no
single life to its next failure and is refused until it has a life model. Open it from **Modelling → System models → RBDs**, open the
**⋯** menu at the right of the toolbar and choose **Phased mission…**. The
phases open in a pane beside the diagram, so you can see the blocks while you
choose what each phase needs; on a phone they take the screen, with **‹ Back**.

For each phase, give a **Name** and a **Duration** in the diagram's unit.
When some blocks have lives counted in something other than time (landings,
starts, cycles), each phase also has a box for each of those measures: how
many the phase uses. A block whose life is in landings wears only by the
landings the phases count (none in a phase that counts none, whatever usage
rate the block has for the Calculator); every other block wears by the
phases' durations. A phase of landings alone can last no time: a training plane's
day is *Flying* for 6 hours, then *Landings* for 0 hours with 24 landings.
Each part's age from **As of now** is in its own measure too (a tyre's
landings since it was fitted).

A block on a life on two clocks (hours and starts, say) is counted the same
way: each phase has a **Starts** box (or Landings, Cycles: the model's second
clock), and the block wears by the phase's hours plus what its starts are
worth. Eight starts a day in a 9-day festival is 72 starts; three a day over the next
50 days is 150. Its wear is followed on its combined clock, so the starts of
the busy phase are still in its age when the quiet one begins. One average rate
for the whole mission gives a different, wrong answer. The block needs no usage
rate: a rate on the block only fills in a phase that counts none. With no
rate, every phase needs its count (type 0 for a phase with no starts), and the
mission asks for any that's missing. From today, give such a block its
hours and its starts so far: **As of now** on the Calculator takes one age per
block, and no page asks for the starts. An assistant or a script can give both:
`current_state` `{age, count}` for that block, in `analyse rbd_mission`.

## Fly it from today, and what one renewal would do

With **As of now** ticked on the Calculator, the mission flies from each part's
age (in its own measure) and a part marked failed or down stays failed. The
result then adds **If renewed before the mission**: the mission's chance with
each aged or failed part renewed on its own and the rest as they are, best
first. It answers "which one replacement gets us back above the target?": on a
touring coach at 60.4%, new brake pads bring it to 91.5%, a new battery to
only 64.4%.

An aged block's past is taken at the first phase's values. Where the phases
set a block's covariates (a temperature, a load), the **Phased mission**
section has **Stress so far** under its heading: for each aged block, what it
ran at over its age (a temperature typed with its unit, "45 °C"; blank keeps
the first phase's). It matters to a block whose covariates count as wear (an
accelerated failure time model), whose wear at one stress counts at the next: a
drive belt with 1,200 hours at 45 °C is more worn than one with 1,200 at 20 °C. A proportional-hazards block's answer doesn't
change, because its past cancels out. The notes under **Each phase** say what
was used.

## The phases, one by one

**Add phase** adds the next one, and the arrows reorder them. Open a phase's
**In this phase** line to say what it needs:

- **Each block in this phase**: **Working** (the default), **Standby** (idle
  until the phase needs it, then running; under it, its **Chance it starts**
  when called on, blank for always, and **Ages while idle**, 0% for a cold
  spare to 100% for a hot one), **Guaranteed working** (it runs and ages but
  can't fail in the phase) or **Not needed** (struck through).
- **Covariate values in this phase**: one for each covariate the diagram's life
  models take: a block whose **Saved model** is a non-repairable model with
  covariates (proportional hazards, accelerated failure time or another
  regression, see [covariates and regression](/guides/covariates-and-regression)).
  Leave one blank to use the diagram's value or the model's default, or choose
  **Schedule** for a value that changes during the phase (t counts from the
  phase's start).
- **Working inputs needed** for each voting node (*Hydraulics: working inputs
  needed*): how many of its inputs must work in this phase. Leave it blank to
  use the node's own setting.
- **One-shot blocks: times called on in this phase** (for blocks with a chance
  per demand, see [build an RBD](/guides/build-an-rbd)):
  how many times each is called on in the phase. A phase of no duration, a
  launch or a recovery, is where a one-shot usually belongs. Left blank in every
  phase, a one-shot is called on its own number of times in the first phase that
  needs it. Counted by phase, a demand can only fail in its own phase, so a part
  called on late in the mission is not lost early: a generator's starter at the
  start and again after refuelling is two demands in two phases.

![The phase editor: the cruise doesn't need the landing gear, and needs one hydraulic pump of two](/guides/img/phases-01-editor.png)

The flight has three phases:

| Phase | Duration | What it needs |
|---|---|---|
| Take-off | 0.2 hours | every block, and both hydraulic pumps |
| Cruise | 6 hours | not the landing gear; one hydraulic pump of two |
| Landing | 0.3 hours | every block, and both hydraulic pumps |

The two pumps feed a voting node called *Hydraulics*, drawn as one of two.
Take-off and landing set it to **2 of 2**.

Press **Save phases**, then save the diagram. The **⋯** menu now shows
**Phased mission… ✓**. **Remove the phases**, at the foot of the same pane, takes them
off again. **Cancel** (or ×, or Esc) closes the pane without saving, and asks
first if you changed anything.

## Read the result

Validate the diagram and press **Calculate** on the **Calculator** tab. The
diagram's usual results come first. The **Phased mission** section follows
them.

![The phased mission: mission reliability 98.9%, riskiest phase landing](/guides/img/phases-02-result.png)

**Mission reliability** is **98.9%**, worked out exactly (the note under the
figures says how it was worked out). **Riskiest phase** is the phase the most
missions fail in: **landing**, where 0.919% of flights fail, 83% of all the
failures, even though it is the shortest phase.

Under the answer, **Reliability through the mission** draws the whole
mission as one curve, a dashed line where each phase begins. **Each phase**
(folded under the chart) names the **Weakest block** in each phase: the one
whose failures end the most missions there, and the next ones that matter.

That's the history at work. A hydraulic pump that fails during the six-hour
cruise doesn't matter then, because one pump is enough. But the landing
needs both, so that failure shows up at landing. The chart, **Missions that
fail in the phase**, makes the point: put the effort where the failures
show up, which is not always where they happen.

**Each phase** gives, for every phase, the chance the mission fails in it
(**Fails in it**), the **Reliability at its end**, and **If reached, fails in
it**: of the missions that get that far, the share that fail there.

When the mission can't be worked out exactly, it is simulated, and the
answer says so and gives a 90% two-sided range: the simulation's own
precision, not the uncertainty in the blocks' models. A mission with blocks on
standby whose lives aren't constant rates can only be simulated, which needs
Pro; one too large to work out exactly is simulated for everyone. The
simulation is seeded, so the same mission gives the same figures every time.
**Edit phases** reopens the editor.

## Limits

- On a repairable diagram the mission is its next one: nothing is repaired
  during it.
- A block keeps its model through the mission unless a phase changes it: its
  covariate values in the phase (a hotter or harder phase, from **Covariate
  values in this phase**), its starts in the phase (a two-clock block), or a
  life model of the phase's own (set through `change rbd_mission`; this pane
  has no control for it). The note under **Each phase** says the same.
- A higher stress in one phase is a covariate value in that phase, on a block
  whose saved model is a regression with the stress as a covariate. Fitted as
  an accelerated failure time model, its wear stays with the block for the rest
  of the mission. An accelerated life model (from **Modelling → Models → Accelerated life**)
  isn't offered as a block's saved model, so for a stress by phase, fit the
  same test data as a non-repairable model with covariates, the stress a
  covariate column.
- A condition-and-life block (one unit given its readings) can be in the
  diagram and its phases; it is already as of now, so **As of now** gives it
  no age. See [condition-based risk](/guides/condition-based-risk).
- **Download as Python** leaves out a mission whose phases count starts,
  landings or demands, and says so in the script.
- A network diagram ignores its phases.

## How it works

For each phase, Reliafy builds the structure that phase needs and asks:
given the blocks' states at the end of the last phase, what is the chance
the system works throughout this one? Because failures carry forward, the
mission reliability is the probability that every phase's structure holds
at once, over its own time window. It is not the product of the phases'
own reliabilities.

## Where to go next

- [Build a reliability block diagram](/guides/build-an-rbd) covers voting
  nodes and the other block types.
- [Set a system target and design to meet it](/guides/rbd-targets-and-design)
  works out what each block needs for a target.
