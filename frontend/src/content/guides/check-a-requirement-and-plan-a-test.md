---
title: "Check a requirement and plan a test"
task: "Does my model meet B10 ≥ 500 hours at 90% confidence, and if not, what test would show it?"
category: "Maintenance strategy"
prerequisites: "A B-life requirement and, ideally, a fitted non-repairable model of the item."
related_href: "/strategy/test-planning"
related_label: "Open test planning"
order: 21
---

Requirements usually arrive as one line in a specification: *B10 of at least 500
hours, at 90% confidence*. That's two questions. Do the data you have already
show it? And if they don't, how many units do you have to test, for how long,
to show it?

Reliafy answers the first from a fitted non-repairable model's **Calculator**
and the second on the **Test planning** page, and the model leads straight into
the plan. This guide
uses the sample bearing model (a Weibull fit to 30 failure times) and the
requirement B10 ≥ 500 hours at 90% confidence.

## Check the requirement against the model

Open the model and choose the **Calculator** tab. In its inputs, choose **Time
at reliability** and click **B10** (reliability 90%). Keep **Confidence bound**
at **Lower** and **Confidence level %** at **90**, the requirement's
confidence. The answer is the B10 life with its lower bound:

> Time when reliability falls to 90% (the B10 life): **582 hours** — at least
> 467 hours (90% one-sided)

![The calculator's B10 life and its 90% lower bound](/guides/img/blife-02-calculator.png)

Judge the requirement on the **lower bound**, not the estimate, so a pass holds
at that confidence: the requirement is met when the bound is at or above the
life required. Here the bound, 467 hours, is below the 500 required, so these
data **don't show** B10 ≥ 500 hours at 90% confidence.

This is the common, frustrating case: the bearings probably *are* good enough
(the best estimate, 582, is above 500), but 30 failures can't prove it at 90%
yet. More data or a demonstration test could. Against 450 hours the same
answer passes: 467 is at or above 450.

A lower confidence would pass sooner, but the confidence is part of the
requirement, so change it only if the specification allows. To see how the
bounds move with confidence, read [B-lives and confidence bounds](/guides/b-lives-and-confidence-bounds).

## Plan a test to demonstrate it

When the bound falls short, plan a test. On the model's page, press **Use this
model** and choose **Plan a demonstration test**: it opens
[Test planning](/strategy/test-planning) on its **Demonstration** tab with the
model's unit and its Weibull shape, *β from Bearing life — Weibull:
2.5, 90% interval 1.96–3.17*. Set **Requirement** to **B-life (e.g. B10 ≥ a
life)**, then the **B-life (% failed)** to **10**, the **Life required** to
**500** and the **Confidence (%)** to **90**: a pass/fail test of **B10 ≥ 500
hours at 90%**, solving for the number of units to test.

Press **Calculate** with **Failures allowed** at **0** and a **Test length per
unit** of **1** (× the life):

> **Units:** 22 · **Time each:** 500 hours · **Failures allowed:** 0

That's the classic success run: if 22 units all survive 500 hours, B10 ≥ 500 is
shown at 90% confidence. It needs no assumption about the distribution, which is
its strength and its cost.

## Make it shorter or smaller with a known shape

If you're willing to assume the Weibull shape, each unit can be tested for
**longer than the requirement**, and one long survivor counts for more than one
short one (the extended success run, or Weibayes). Choose **Lower bound 1.96
(conservative)** for β, set the **Test length per unit** to **2** (× the life),
and compute:

> **Units:** 6 · **Time each:** 1,000 hours · **Failures allowed:** 0

Six units instead of 22, at the price of 1,000 hours on test each. Use the lower
bound of β rather than the estimate: if the true shape is lower than assumed,
the test demonstrates less than it claims, and the plan's **Assumptions** say
so.

## Keep a good design from failing the test

A zero-failure test sized only for the consumer's risk has a catch: a design
that is genuinely good can still fail it by bad luck. The result gives the
pass chance for a design exactly at the target (it passes 8.5% of the time),
but not for a better one.

Fill in **Design's true reliability** (the reliability you expect the design
really has at 500 hours, say **97%**) and a **Producer's risk** (the chance you
accept of failing that good design, say **20%**). The plan now chooses the
failures allowed as well:

> **Units:** 18 · **Time each:** 1,000 hours · **Failures allowed:** 3 ·
> **Pass chance at the target:** 9.6%
>
> Fail chance at 97% reliability: 13.5%

![The demonstration test plan: 18 units for 1,000 hours, pass if 3 or fewer fail](/guides/img/req-02-plan.png)

More units, but a test a good design will pass 87% of the time instead of being
a gamble.

## Weigh the trade-off

The chart under the plan is the whole trade-off: the units to test against the
test length per unit, one line for each number of failures allowed, with this
plan marked. **Details** gives the same as a table, test lengths from 1× to 3×
the life: at 1× and 0 failures it's 22 units; at 3× it's 3. The **Operating
characteristic** chart below plots the chance of passing against the design's
true reliability, with the target and the good design marked: the two risks of
the test, in one picture.

**Save analysis** keeps the plan under **Strategy**, so the
reasoning behind the test is on record when someone asks why it's 18 units.

**Open in Test planning**, on the saved plan, puts its inputs back in the form, to
change one and calculate again.

When each unit runs for longer than the life, **Details** also has **If the shape
is different**: what this plan shows, and the units it would need, if the true
shape is a quarter lower or higher than the one you assumed.

## Read a finished test

A test rarely ends exactly as planned. On the **Demonstration** tab, set **The
test** to **Read a finished test** and give what happened: the units tested and
the failures seen, or for an **MTBF (constant rate)** test the total test time and
the failures. Say a test of 45 units, each run for one mission, ended with one
failure, against a target of 95% at 90% confidence:

> **Reliability shown:** ≥ 91.6% · **Best estimate:** 97.8% · **Confidence in the
> target:** 66.5% · **Target at 90% confidence:** Not met

The best estimate is the share of units that survived. The reliability shown is
the lower bound the evidence supports, so it's the figure to quote. The chart
gives it at every other confidence. Leave the target empty to see only what the
test shows.

When the target is missed, a line under the figures gives **More units to reach it,
none failing**: 32 here, 77 in all, or the extra test time for an MTBF test. It's the
size one test would need with that many failures. Agree the longer test before you go
on: adding units after a failure gives a weak design a second chance to pass.

If the units ran for different lengths of time, use an MTBF test when the failure
rate is constant, or [fit their times as a model](/guides/fit-your-first-model).

## Without a model

The planner works without a fitted model too: open **Decisions → Strategy → Test planning**
and type the requirement on the **Demonstration** tab. Choose **Reliability over a mission**
for a requirement written as a reliability ("R ≥ 95% over 2,000 hours"), or the
**MTBF (constant rate)** test type for an MTBF requirement. **Solve for** can
also give the test time per unit for a number of units you already have.

## Run the plan in Python

Each test plan has a **Download as Python** button under its answer: a script that works the plan out with
SurPyval's test-planning functions from the inputs you gave, and prints the same numbers.

## Other kinds of test

A demonstration test answers one question: *does it meet the target?* The other
tabs on **Test planning** answer the questions that come before and after it.
Each opens with a worked example: press **Calculate** to see it, then put in your
own numbers. Every plan is free.

- **Demonstration**: show a design meets a reliability, B-life or MTBF target.
  Use it when a specification or a customer sets a pass mark.
- **[Sequential test](/strategy/test-planning/sequential)**: the same question, but you check after every failure and
  stop as soon as the answer is clear. Use it when test time is dear. The
  example (show an MTBF of 1,000 hours, where a good design has 2,000) decides a
  good design after about 12,800 hours of testing on average, against 20,100
  for a fixed-length test with the same risks. The line under the figures gives
  the risks as run: the lines are drawn so that stopping at the longest
  test still keeps the confidence you asked for. The accept and reject lines tell
  you, failure by failure, whether to stop. **Save analysis** keeps the agreed
  rule under **Strategy** before the data comes in; give the failures and test
  time so far and save again to keep each verdict on record.
- **[Life test](/strategy/test-planning/life)**: how precisely a test will *estimate* a B-life or the mean life,
  rather than pass or fail it. Use it to size a test before you fit a model to
  its results. In the example, 30 units stopped at 500 hours give about 6.6
  failures, enough to pin B10 down to within a factor of 1.5. **Solve for**
  turns it round: the units or the test length a precision needs.
- **Accelerated test**: which stresses to test at, and how many units at each,
  to estimate life at normal use. Use it before a high-stress test. See
  [accelerated life testing](/guides/accelerated-life-testing) for planning one
  from a fitted model.
- **Comparison**: did a change work? The operating time (one fleet, before and
  after) or the units (old and new side by side) it takes to tell a real drop in
  the failure rate from luck. Use it before you claim a design change or a new
  maintenance task made a difference. **Confidence** says under it whether it's
  one-sided (tick **Only looking for an improvement**) or two-sided. With
  **Looks at the failures** above 1, **Also stop early for futility** needs a
  one-sided test: on a two-sided one it's greyed, with the reason beside it, and
  the plan has no futility boundary. **Save analysis** keeps the plan and its
  stopping boundaries under **Strategy**, on record before the first look.
- **[Reliability growth](/strategy/test-planning/growth)**: how long a test, analyse and fix
  programme takes to reach an MTBF. Give the first phase's test time, the average MTBF
  you expect over it, the growth rate and the target. The example (200 hours averaging
  120, growing at 0.35) reaches 500 hours after 3,450 hours of test. There's no **Calculate**: the
  answer follows what you type. **Save as a model** keeps the plan as a
  [repairable model](/guides/recurrent-events), and once the test has run its fitted
  curve can be drawn beside it.

Every **Confidence** on these tabs says whether it's one-sided (Demonstration,
Sequential test: a lower bound) or two-sided (Life test, Accelerated test: the
interval around the estimate). 100% reliability or confidence can't be shown
by any finite test, so a value below 100% is asked for.

![The Sequential test tab: decide as the failures come in](/guides/img/req-03-sequential.png)

The precision a life or accelerated plan quotes is an approximation that holds
for large tests. **Simulate this test** (Pro) checks it: Reliafy runs your exact
test hundreds of times, fits each result, and shows how far the estimates
spread: **Simulated tests**, **Too few failures to fit**, **Spread factor,
simulated** (against the planned factor) and **Within the planned factor**.
When more than one in ten simulated tests end with too few failures to fit, a
warning says so, however tight the others look.

Old links to the demonstration test page still work: they open the
**Demonstration** tab.
