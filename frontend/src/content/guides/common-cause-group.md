---
title: "Add a common-cause group"
task: "How do I couple redundant components that share a failure cause?"
category: "Reliability block diagrams"
prerequisites: "An RBD with two or more redundant components that share a cause."
related_href: "/systems/b"
related_label: "Open the RBD builder"
order: 31
---

Put two pumps in parallel and the arithmetic rewards you handsomely: if each
has a 10% chance of failing, the pair has a 1% chance. That's the promise of
redundancy, and it rests entirely on an assumption — that the two failures are
**independent**.

Often they aren't. The pumps came from the same batch, share a power supply,
sit in the same flood zone, or were commissioned by the same technician on the
same afternoon. Any one of those is a *common cause*: a single event that takes
out both units together, which no amount of parallelism can protect against. A
common-cause group tells Reliafy to account for it, so your reliability number
stops being optimistic in exactly the situations where optimism is expensive.

It works in both kinds of diagram. In a **non-repairable** diagram it lowers
the reliability curve and the MTTF. In a **repairable** diagram it is followed
over time: the long-run availability, A(t), the expected failures and costs,
the simulation, the cheapest design and *What to improve*, where each group's β
becomes a lever of its own.

## Select the components that share a cause

In the builder, click one redundant component and then **shift-click** the
others. Once two or more components are selected, a **Common-cause group**
button appears at the top of the canvas.

![Two redundant pump blocks selected, with the Common-cause group button showing](/guides/img/ccf-01-select.png)

The button shows only for blocks on parallel paths: a shared cause between blocks
in series changes nothing. A block can be in only one group: select blocks
already in a group and the button opens that group to edit, with any newly
selected blocks added to it (blocks in two groups are joined into one), and the
dialog says so before you save. A **Parallel (n identical)** block can't join a
group, as its units fail independently; right-click it and choose **Split into n
blocks** to get its units as blocks of their own, selected, ready to group.

Group only components that genuinely share something — the same design, batch,
environment, utility, or maintenance crew. Two pumps from different vendors on
separate power feeds are much closer to genuinely independent, and grouping them
would understate your system for no reason.

## Set the β-factor

The dialog asks for one number: **β**, the fraction of each component's
failures attributable to the shared cause.

![The common-cause dialog with a beta-factor slider set to 0.10](/guides/img/ccf-02-beta.png)

The split works like this. Of each component's failures, `1 − β` are
independent — those still enjoy the full benefit of redundancy. The remaining
`β` are common-cause: when one happens it fails *every* member of the group at
once, so that portion behaves like a single series element the redundancy can't
touch. That's why even a small β puts a floor under the system's failure
probability.

Typical values run from about **1% to 20%**, depending on how much the units
share. You rarely have a clean estimate from your own fleet — common-cause
events are, by design, rare — so practitioners lean on industry data for the
equipment class and on an honest assessment of the defences in place
(diversity, separation, staggered maintenance). The useful discipline is to
pick a plausible β and check whether the design still meets its target. A
redundant system that only passes at β = 0 is trusting its redundancy further
than the physics allows.

β splits each component's failure *rate* by default, which holds over the
whole life. The dialog also offers the failure-probability split of PRA basic
events; keep that for short missions, since over a lifetime it overstates the
group's reliability (and the MTTF isn't given with it).

In a repairable diagram β always splits the failure rate, and the group is
followed in every figure when its members have exponential lives, no scheduled
maintenance, and a repair crew for every repair. Failures found at once need
exponential repair times; proof-tested members' repairs may take no time, a
fixed time or an exponential one (a 1oo2 with a mean repair time of 8 hours,
say). Where that doesn't hold, the group is left out of every figure rather
than just some of them, and the check says why. A safety function's PFDavg
still takes the group in wherever its long-run value can: with proof tests
that themselves take time, for one, the PFDavg includes the group while the
other figures leave it out for now.

A note on symmetry: the β-factor model assumes the grouped units are
*identical*. If their non-repairable models differ, Reliafy flags it when you validate —
give them the same model for a result that means anything.

## Or give alpha factors from your data

If your common-cause data comes as **alpha factors** — as most published
common-cause databases give it — pick **Alpha factors** as the group's model
instead of the beta factor. You give one number per member: α1 is the share of
the group's failure events that failed one member alone, α2 the share that
failed exactly two together, and so on up to all of them. They add up to 1;
a rounded table that adds up to within 1% of it is scaled, as RePyability
does. The dialog starts from a table of its own (95% one alone) for you to
replace.

Say what testing scheme the factors were counted under: **one after another
(staggered)**, which most tables use, or **all at once (non-staggered)**. The
two count a failure of several members differently, so the same factors mean a
different share of shared failures. The dialog shows that share as it goes,
and the group's chip keeps it as its β (4% for factors of 0.96, 0.025, 0.01 and
0.005, staggered).

For example, take a burglar alarm that sounds when any two of its four motion
sensors see someone, and each sensor misses 1% of the time. Independent, the
alarm misses 0.0004% of break-ins. With multiple Greek letter factors β 6%, γ 0.4
and δ 0.5 it misses 0.030%, and with alpha factors 0.96, 0.025, 0.01 and 0.005,
0.020%. Set the group to split each component's failure
probability for one demand like this.

The fault tree draws beta-factor groups only. A group with alpha factors (or
MGL letters) is worked out on the Calculator tab.

## Or shocks at a rate

Some common causes are outside events rather than a share of the blocks' own
failures: a lightning strike, a power surge, a flood. For those, pick
**Shocks** as the group's model and say how often one comes — **about once
every** so many hours (or whatever unit the diagram is in) — and the **chance
a shock fails each one** (100%: every shock fails every member). The shocks
add to each block's own failures, which keep their own lives and still enjoy
the redundancy, so the blocks in the group needn't be alike: a pump and its
standby of another make can share a supply that surges.

Two pumps in parallel, each failing at random about once every 1,000 hours,
with a surge about once every 10,000 hours that takes both, last 500 hours
with a chance of 0.845 × 0.951 = 0.804 (the pair's 0.845 alone).

Shocks are for non-repairable diagrams for now: a repairable diagram's
figures don't follow them yet, so its check says so and it won't calculate
with a shock group. The fault tree doesn't draw them either; the Calculator
works them out exactly, MTTF and bounds included.

## Read the impact

Grouped components carry a **⚭ β** chip with the group's β, and the toolbar
gains a **⚭ 1 common-cause group** chip. Click it for the list of groups, where
you can change a group's β or ungroup it.

![Grouped components showing their β chips, with the common-cause chip in the toolbar](/guides/img/ccf-03-grouped.png)

Validate and calculate. The first tile is the reliability over the **Running
time**, with the groups counted. The next two, side by side, are the system
reliability **with common cause** and **without common cause** over one stretch:
the time you typed in **Running time**, or, with none typed, the time the system
reliability falls to 90%. The MTTF beside them is **with common cause**.
**Details** under the chart gives the MTTF without it, the B-lives with it, and
the groups with their β. The minimal cut sets include each group's shared cause as an event of
its own, **Common cause of Pump A & Pump B**: one event that fails the whole
group, so in a 1-of-2 pair it is a cut set of one.

![The results showing the reliability with and without common cause as two tiles](/guides/img/ccf-04-impact.png)

In this example a β of 10% takes the reliability over the first 415 hours from
91.75% down to 90%. A repairable diagram says the same under its availability: the
figures include the groups, and the long-run availability without them is
alongside. That gap is the cost of the shared cause — the part of your redundancy
that was never really there. It's usually larger than people expect, and it's
the whole reason the feature exists.

## Where to go next

Try raising β and watching the curve: it's the quickest way to see how fast
common cause erodes redundancy, and a good sanity check on how much your design
depends on the units being truly independent.

The theory — the beta-factor decomposition, worked numbers, and when to reach
for the Multiple Greek Letter model instead — is in the Learn article on
[common-cause failure](/learn/common-cause-failure).
