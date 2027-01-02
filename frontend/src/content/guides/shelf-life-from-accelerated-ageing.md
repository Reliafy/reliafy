---
title: "Shelf life from an accelerated ageing test"
task: "We aged parts hot. With the rate doubling every 10 °C, what's the life at room temperature?"
category: "Life data modelling"
prerequisites: "The lives from one ageing temperature (or a saved model of them), the temperature in use, and the factor your standard lets you assume."
related_href: "/models/new?mode=data"
related_label: "Fit to data"
order: 7
---

An ageing test at one temperature gives a life at that temperature. To carry it
to the temperature in use you need an **acceleration factor**: how many times as
long a part lasts there. With only one temperature tested the data can't give
you that, so it's assumed. The usual assumption is that the rate doubles for
every 10 °C (Q10 = 2).

The example: 30 bottles of wood glue aged at 60 °C and tipped once a week to see
whether the glue still runs. 27 had gone too thick and 3 hadn't by day 84. In the
shop they're kept at 20 °C.

## Fit the lives at the test temperature

1. Go to **Modelling → Models → Non-repairable**, press **New model** and choose
   **Fit to data**.
2. Upload the file. With weekly inspections, the last day a part passed and the
   first day it had failed are the two ends of its range:
   [Censored data](/guides/censored-data) shows how to say so.
3. Fit a **Weibull** and save it.

The bottles give β 2.79 and η 61.0 days, with a B10 of 27.2 days (at least 22.2,
90% one-sided).

## Carry it to the temperature in use

1. On the saved model, press **Use this model** and choose **Adjust for other
   conditions** (it's in the **⋯** menu too).
2. Choose **Temperature**. Type 60 °C for **Tested at** and 20 °C for **Used
   at**. The rate multiplies by 2 for every 10 °C already; change either if your
   standard says otherwise.
3. It says **Every life is 16 times as long here**: 2 × 2 × 2 × 2, for four steps
   of 10 °C. The table shows the B10 and mean life before and after. Under **Where the
   factor comes from**, add the protocol or standard: it's kept beside the
   temperatures, not in place of them.
4. Press **Save the adjusted model**. The one you fitted is unchanged.

If you already have the factor, choose **How long it lasts** and type it.

At 20 °C the bottles have η 975 days, the same β, and a B10 of 435 days (at least
355). The new model says **Life factor ×16, assumed** beside its parameters,
with the temperatures it came from. They're on a shared page, in a report and in
the Python download too, so whoever reads the figure sees the assumption.

The bounds are the test's own, times 16. They allow for how few parts were tested,
not for the factor being wrong: at a factor of 12 the B10 would be 326 days.

## How long must the test run to stand for three years?

Divide the claim by the factor. Three years is 1,096 days, and 1,096 ÷ 16 is 68.5
days at 60 °C.

How many parts to run for that long, with how many failures allowed, is a
demonstration test: [Check a requirement and plan a
test](/guides/check-a-requirement-and-plan-a-test) sizes it.

For the share still good after three years, open the adjusted model's **Calculator**
and type 1,096: 25% here, so this glue wouldn't support the claim.

## Measure the factor instead

Age parts at two or more temperatures and fit them together as an
[accelerated life model](/guides/accelerated-life-testing). It estimates the
factor from your own data, with a range, instead of assuming it.
