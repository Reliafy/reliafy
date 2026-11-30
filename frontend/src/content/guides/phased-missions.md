---
title: "Model a mission in phases"
task: "My system needs different equipment at different stages of a mission: how likely is the whole mission to succeed?"
category: "Reliability block diagrams"
prerequisites: "A non-repairable diagram with non-repairable models on its blocks, and the mission's stages with their durations."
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

Phases belong to a non-repairable diagram. Open it from **Modelling → System models → RBDs**, open the
**⋯** menu at the right of the toolbar and choose **Phased mission…**.

For each phase, give a **Name** and a **Duration** in the diagram's unit.
When some blocks have lives counted in something other than time (landings,
starts, cycles), each phase also has a box for each of those measures: how
many the phase uses. A block whose life is in landings wears only by the
landings the phases count (none in a phase that counts none, whatever usage
rate the block has for the Calculator); every other block wears by the
phases' durations. A phase of landings alone can last no time: a spray drone's
day is *Spraying* for 10 hours, then *Landings* for 0 hours with 50 landings.
Each part's age from **As of now** is in its own measure too (a leg's
landings since it was fitted).
**Add phase** adds the next one, and the arrows reorder them. Open a phase's
summary line to say what it needs:

- **Each block in this phase**: **Working** (the default), **Standby** (idle
  until the phase needs it, then running; set how fast it ages while idle and
  its chance of starting on a mission's phase on the Explorer's **Models** tab), **Guaranteed
  working** (it runs and ages but can't fail in the phase) or **Not needed**
  (struck through).
- **Covariate values in this phase**: one for each covariate the diagram's life
  models take (a proportional-hazards, accelerated life or covariate model).
  Leave one blank to use the diagram's value or the model's default, or choose
  **Schedule** for a value that changes during the phase (t counts from the
  phase's start). These are the same values the Explorer's **Models** tab shows
  under each phase.
- **Working inputs needed** for each voting node: how many of its inputs
  must work in this phase. Leave it blank to use the node's own setting.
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
**Phased mission… ✓**. **Remove the phases** in the same dialog takes them
off again.

## Read the result

Validate the diagram and press **Calculate** on the **Calculator** tab. The
diagram's usual results come first. The **Phased mission** section follows
them.

![The phased mission: 98.9% overall, with landing the riskiest phase](/guides/img/phases-02-result.png)

The flight succeeds with probability **98.9%**, worked out exactly. The
riskiest phase is **landing**: 0.919% of flights fail in it, 83% of all the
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
answer says so and gives a 90% interval. **Edit phases** reopens the editor.

## Limits

- Phases apply to non-repairable diagrams only. In a repairable diagram
  failed blocks are repaired, which a phased mission doesn't model, and the
  menu item isn't offered.
- Each block keeps one non-repairable model for the whole mission. A higher stress in
  one phase (a harder take-off, say) isn't modelled.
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
