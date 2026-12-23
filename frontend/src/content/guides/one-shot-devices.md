---
title: "Model a one-shot device (reliability per demand)"
task: "My relief valve has to open when called on. How reliable is it per demand?"
category: "Life data modelling"
prerequisites: "How many times the device was called on (demands) and how many times it failed, as one count or one row per batch."
related_href: "/models/new?mode=perdemand"
related_label: "Create a per-demand model"
order: 11
---

Some equipment isn't judged by how long it runs, but by whether it works when
called on. A relief valve must lift, a standby generator must start, a fire
pump must run, an airbag must fire. For these the useful figure is the
**reliability per demand**: the chance it works on any one demand.

A **check** that finds something or doesn't is the same sum: 150 inspections and
three leaks found give the chance of a leak per inspection. Read "demand" as "check" and
"failure" as "finding" below.

The data are counts: how many demands, and how many failures. Reliafy turns
them into a failure probability per demand with exact confidence bounds.

## Enter the counts

Go to **Modelling → Models → Non-repairable**, press **New model** and choose
**Count checks or demands**. Give the model a name.

Tests a set time apart, such as yearly proof tests, can give a failure rate per hour
instead: choose **Count failures in a running time**.

Life data with one failure or none gets here too: the Model step offers
**Chance per check** with its counts filled in, for data where each row is one check.

Under **Source**, choose **Enter counts** and type the **Checks or demands** and the
**Failures or findings**. If your counts come from several places (sites, lots, test
campaigns), press **+ Add a batch** for each and name them. The batches are
pooled into one failure probability.

To read the counts from a file instead, choose **From a dataset** and pick a
dataset with one row per batch, then its **Demands column**, **Failures
column** and an optional **Batch name**.

Set the **Confidence** for the bounds, as a percentage (90, not 0.9). The line under the form previews the
answer as you type.

![The per-demand form: three batches of demands and failures, at 90% confidence](/guides/img/demand-01-new.png)

Press **Create model**.

## Read the result

For a relief valve with three batches, 2 failures in 260 demands in all:

| | Value | 90% interval (two-sided) |
|---|---|---|
| Chance of a failure or finding, per check or demand | 0.77% | 0.14% to 2.40% |
| Reliability, per check or demand | 99.2% | 97.6% to 99.9% |
| Reliability, lower bound (90% one-sided) | ≥ 97.97% | |

![A per-demand model: the failure probability, the reliability and each batch](/guides/img/demand-02-result.png)

The **one-sided** figure ("Reliability, lower bound", 90% one-sided) is the
one to quote against a requirement: here the device works on at least 97.97%
of demands, at 90% confidence. The same bound on the chance of failing ("at most
2.03%, 90% one-sided") is under the chance of a failure, and the chart draws it with
its interval. The table lists each
batch's own rate, so a batch far from the pooled figure stands out. Here the
2025 proof tests (1 in 60) run worse than site B (0 in 80), but with so few
failures that isn't yet evidence of a real difference.

## Zero failures

With no failures at all, the estimate is 0%, which isn't useful on its own. The
lower bound is: it's the **success run** demonstration. *n* demands with no
failure show, at confidence C, that

R ≥ (1 − C)^(1/n)

So 76 successful demands show R ≥ 97% at 90% confidence, and 460 show R ≥ 99.5%.
The form says it as you type: *Success run — 76 demands, zero failures
demonstrates reliability ≥ 97.0% at 90% confidence.*

## How the bounds work

Each demand is a yes-or-no trial with the same chance of failure, so the count
of failures follows a binomial distribution. The bounds are exact
(Clopper-Pearson), not an approximation, so they stay honest with the handful
of failures one-shot devices usually have. That also means they are
conservative: the true coverage is at least the confidence you asked for.

Pooling assumes every batch shares one failure probability. If the batches
come from genuinely different designs or duties, model them separately.

## Use it in a system

In a block diagram, choose **Fixed reliability** for a block's model and pick this model
under **Chance from** (see
[build an RBD](/guides/build-an-rbd)). The
block uses the point chance, and the Calculator adds the system's 90% one-sided
lower bound with the block at its bound from your test counts. Two confetti
cannons fitted from 250 test shots with 3 misfires, either one enough, with two
hours of a control box (mean life 900 hours): 99.76%, at least 99.71%.

## Where to go next

- A protective device that fails *while idle* and is only found at a proof
  test needs a test interval rather than a per-demand figure: see
  [verify a safety function](/guides/verify-a-safety-function) and
  **Decisions → Strategy → Failure finding**.
- To plan how many demands a test needs to show a reliability, see
  [check a requirement and plan a test](/guides/check-a-requirement-and-plan-a-test).
