---
title: "Lives that move together, such as left and right brakes"
task: "How do I model two or more lives of one unit that tend to last long, or fail early, together?"
category: "Life data"
prerequisites: "A dataset with one row per unit and a column for each life (its time to failure, or how long it has run if it hasn't failed), and optionally a status column for each life. The same time unit in every life's column."
related_href: "/models/new"
related_label: "Fit a model"
order: 48
---

Some units have more than one life, and those lives move together. The left and
right brakes of one vehicle, the two bearings of one shaft, the pump and the
seal on one skid: they share the duty, the site and the operator, so when one
lasts long the other tends to as well.

Fitting each life on its own gets each one's reliability right. But the chance
that **both** survive a time is then not the product of the two: that product
assumes the lives are unrelated. A **correlated lives** model keeps each life's
own distribution and adds a **copula**, which says how the lives move
together. From the two it gives the **joint reliability**: the chance every
life survives its own time.

## What your data needs

One dataset, one row per unit, with:

- a column for each life: the time it failed, or how long it has run if it
  hasn't failed yet;
- optionally, a status column for each life (0 = failed, 1 = still running),
  read the same way as the first life's status (words such as "Failed" and
  "Running", or 1 = failed flipped, work if they work for the first life).

The lives are columns of the same rows. Reliafy never pairs two datasets up.
Rows with a blank in any life's column are left out, and the result says how
many.

## Fit it

1. In **Models › Non-repairable**, choose **New model** and pick the dataset. Its
   reading's time column (and status column) is **Life 1**.
2. Under **Model**, choose **Correlated lives (copula)** from **More models**.
3. Choose the **Life 2** column and its **Status column (optional)**. **Add a
   life** adds more, up to six.
4. Pick each life's **Distribution** (Weibull to begin with; **Best (lowest
   AIC)** tries every one on that life alone) and the **Copula**. **Best (lowest AIC)** fits every copula that can take this many
   lives and keeps the one with the lowest AIC. **Frank**, **Clayton**,
   **Gumbel** and **Joe**, and **Survival Gumbel**, **Survival Clayton** and
   **Survival Joe**, join two lives only; **Gaussian** and **Student-t** take
   any number.
5. Choose **Fit Correlated lives (copula)**, then **Save this model**. It's
   listed with your non-repairable models.

## What you get

**Joint reliability** has a time for each life, beside the chart: type them (the
same time for both, or one each) and choose **Calculate**. They start on each
life's own B10. You get:

- **Both survive to** those times (**All survive** for three or more lives),
  with its 90% one-sided lower bound, and **if unrelated**, the lives' own
  reliabilities multiplied together;
- **Both fail by** those times, the chance every life has failed, with its 90%
  one-sided upper bound, and **if unrelated** the same way;
- each life **on its own** at its time;
- **In the data**, how many units had both lives past those times and how many
  had both failed by them, to set beside the model's chances. A unit whose life
  stopped being watched before its time is counted as not known;
- **The link between them**: the copula, where it ties the lives together most
  (early failures, long lives, or evenly) and Kendall's τ.

The times stay with the model when you save it, and in the page's address: copy
it to send a colleague the same answer.

The chart shows one of three things:

- **Both survive**: every life surviving to the same time, with its bound;
- **Both fail**: every life failed by the same time, with its bound;
- **Each unit**: one life against the other, a dot for each unit. For two lives,
  the solid outlines hold 50% and 90% of units by the fitted model. A unit with
  a life still running is an open circle, at how long that life had run. With
  three or more lives, choose which two to draw.

The times you asked for are marked on each. The dashed line is what you'd have if the lives were unrelated.

**Model characteristics** lists:

- the copula's dependence parameter (θ for Frank, Clayton, Gumbel and Joe and the Survival families; ρ
  for Gaussian and Student-t, one per pair of lives) with its 90% two-sided
  interval;
- **Kendall's τ** for two lives, the same dependence on a scale from −1 to 1
  (0 means no relation), with its 90% two-sided interval;
- each life's distribution, its parameters with their 90% two-sided intervals,
  and its B10 and B50 lives with the B10's 90% one-sided lower bound;
- both chances with every life at its own B10 life, and at its own median;
- the copulas compared by AIC, with a row for **None: lives unrelated**, each
  life's own fit and no copula. **Best** lists every copula; a copula you chose
  is listed beside that row.

## Reading it

- **Both survive above "if unrelated"**: the lives tend to fail together, so
  both surviving is likelier than for unrelated lives. Both failing is likelier
  too, which matters for redundancy: two "independent" brakes, pumps or seals
  give less protection than the product suggests.
- The copula families differ in **where** the lives move together most:
  Clayton in early failures (one fails early, the other tends to), Gumbel and
  Joe in long lives, Frank, Gaussian and Student-t evenly (Student-t with more
  weight in both tails). The **Survival** families are the same three turned
  round: Survival Gumbel and Survival Joe in early failures, Survival Clayton
  in long lives. Clayton, Gumbel and Joe (and their Survival turns) model
  positive dependence only; Frank, Gaussian and Student-t take either sign.
- Kendall's τ near 0, a Gaussian ρ whose interval includes 0, or **None: lives
  unrelated** with the lowest AIC, means the data show little relation: the
  "if unrelated" figures are then a fair answer.

## How it's fitted

Each life's distribution is fitted on its own first, then the copula on the
fitted lives: the two-stage (IFM) maximum-likelihood method, with every
censored life in the likelihood. Intervals are Wald intervals on a scale where
each parameter's range is the whole line, from the two-stage covariance. Every
number comes from SurPyval's copula models. The tools take the same fit:
`analyse fit` and `change model_fit` with `distribution` `correlated_lives`,
`lives` and `copula` (see [Use the API and CLI](/guides/use-the-api-and-cli)).

**Download as Python** (in the model's **⋯** menu) gives a script that fits
each life and the copula with SurPyval from the data, and prints the same
figures: each life's parameters, the copula's parameter and Kendall's τ with
their intervals, and at each life's B10 and median the joint reliability and
the chance every life has failed, with their bounds and products. It answers the
times you last asked for on the page too; for others, add to the script's
`ASKED` line. From the API or the command line,
`analyse reliability_at` with the saved model takes `times` (every life at each
of them), or one time per life with `each_life`.
