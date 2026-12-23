---
title: "Analyse repairable systems and reliability growth"
task: "How do I tell whether a fleet is getting better or worse over time?"
category: "Life data modelling"
prerequisites: "A long-format history of repair events: which system, when it failed."
related_href: "/models/recurrent/new"
related_label: "Open repairable models"
order: 16
---

Life-data analysis models **time to a single failure** — an item is born, it
lives, it dies, and that's the end of its story. That's the wrong frame for a
repairable system, which fails, gets fixed, goes back into service, and fails
again. A forklift truck that's been repaired eleven times doesn't have "a life"; it
has a *history*.

The questions change too. Not "how long will it last?" but: **is it getting
better or worse?** How often will it fail next year? Are the repairs actually
helping?

That's what repairable models are for, and it's the honest home for MTBF on
repairable equipment.

## What your data looks like

Long format: one row per event, saying which system failed and when.

```
truck,hours,test_end
FT-1,1150,5000
FT-1,2050,5000
FT-2,1400,5000
```

Each dataset keeps how its columns are read, set when it is saved, so the fit
asks no column questions: it shows that reading in one line at the top of the
**Model** step, with **Change** to read the columns differently. The key columns are **Item (i)**
(which item each row belongs to: this is what groups events into per-machine histories) and
**Time of each failure (x)** (counted from new: hours, cycles or
kilometres from that system's start, not a calendar date). With no item
column, because every row is an event of one stream (one fleet's replacements
against cumulative fleet hours, one system's failures), tick **No item column:
every row is one stream of events** under **Item (i)**: it fits as one system, with no
column to add. The dataset page shows the same reading, with **Change**. **Failed or still running (c)** (a failure, 0,
or the end of the record, 1), **How many failures (n)** (the row stands for) and
**Observed from (tl)** (start of record) are there if your data has them. There is no
inspection range: a repairable fit takes each failure's own value.

You should also give each system's end of record, **Observed up to (tr)** — how long you watched
it, whether or not it failed again. Without it the analysis
can't tell the difference between a machine that stopped failing and a machine
you stopped watching, and it will quietly read the gap as a fleet whose failures are slowing.
The upload guesses it from names like "observed to", "records end" or "end
of record", and the Model step says so while the reading has none. With no
such column, enter the time in **Where the record ends** when you set the
dataset's reading (under **Item (i)**), so the dataset itself carries it,
for example 216,000 fleet hours, and says so on its page. Every fit then
starts from it; **When did the record end?** on the Model step (as a number, or as a date where the data keeps its dates beside the days) can still give
another end for one fit. Either way it is one value for every system (a growth
test on one prototype that ran to 750 hours, say). Leave it empty only if
the test stopped at the last failure. The
result says which it is: *time-terminated at 750 hours*, or
*record ends at the last failure: failure-terminated*. A dataset
saved before it kept a reading starts from the columns and unit its last
repairable model used. With no **Item (i)** in the reading, the Model step says so and
offers **Change the reading** instead of fitting.

### Several parts, or lines, at once

The doors, motors and cables of a building's lifts in one log don't need three fits. Keep them in one dataset and
make the part the **Item (i)**: one repairable fit then lists every part under **Each part by itself** (it takes the
word from your column), with its own failure rate, the rate's exact 90% range, its failures in each half of its
record and its trend test. Where the names are words, or months, the chart opens on **Rate of each part**: every
rate with its range and a line at the average of them all; **All failures** draws them as one count. Where they were watched for different times (two doors on every lift, one motor), choose
**Each its own** under **When did the record end?** and type each one's end. The figures for a part are the same as
fitting it alone.

### A removal rate for each month, and an alert level

Make the month the **Item**, count its hours from nought, and give it an end-of-record row at the hours run in it.
The chart then shows each month's failure or removal rate with its range, and a line at the average. Reliafy has no
alert level of its own. To set one, fit the whole record, open **Calculator** and give a window of one
month's hours: it says how many failures that rate gives in a month, and the range they fall in nine times in
ten. The top of that range is one place to put the line.

### Units that never failed

A removals or failure log only has rows for the units that failed. Fitted as it is, 9 failures from the
6 lifts that had one read as 1.5 a lift, when the building has 25 and the rate is 0.36 a lift. Put the other 19 in
**Systems with no failures** on the Model step (it needs **When did the record end?**), or give each an
end-of-record row in the data. The rate per system, and what the model expects of each one, count them.

### One unit typed two ways

`Lift 7` and `LIFT-07` are different ids, so the fit counts two units and splits the failures between them. The result
says which ids look like one, with **Read them as one system** beside it: it fits again with them together. The
data keeps both spellings.

### Times between failures

The fit reads **Time of each failure (x)** as counted from the start, not the gap
since the one before. When that column is named like gaps (gap, interval, between,
TBF) and its values fall within a system, the Model step asks whether it holds
the times between failures. **Sum the gaps** saves a new dataset with the gaps
added up within each system, in row order, and fits from it; the dataset you
uploaded stays as it is. A column Reliafy made itself from the file's dates (*Days
since the failure before*) is added up without asking, and the step says so. Those times count from the first
failure on file, which is day 0. The step gives its date, and nine dates are fitted as
eight failures after the first. A fit on such a column also carries a warning.

### A test in phases

When a phase's clock starts again at 0, add the hours of the phases before it to each of its
times: after a first phase of 640 hours, a failure 75 hours into the second is at 715. Put
every phase's rows in one file, and set **Where the record ends** to the hours of all the
phases together.

### Counts at inspections

Sometimes you never see when each failure happened, only how many were found
at each inspection: a pump checked every few hundred hours, a fleet surveyed
each quarter. That's **panel-count data**. Lay it out one row per inspection:
the item (**i**), the time of the inspection (**x**) and how many failures it
found since the one before (**n**, with 0 when it found none: those rows count).

```
pump,hours,found
P01,250,0
P01,610,2
P02,180,1
```

On the Model step, **How the failures are recorded** starts at **Counts at
inspections** when the dataset's **How many failures (n)** has a 0 count or is named like counts
found (crashes, defects, found since the last one) and there's no status or end
of record; otherwise set it yourself. Each count then covers the time since that system's previous
inspection (from 0 at its first), and each system is watched to its last
inspection, so there's no end of record, status or gaps to give. Only the
**Minimal repair** models fit counts (and **Fit best** ranks only them): the
others need each failure's time. The chart's observed curve is the panel-count
MCF (maximum likelihood, Wellner and Zhang) with its 90% two-sided band from
resampling the systems.

#### Success or failure trials

Firings, launches or starts that either work or don't have their own way in: on
**Models > Repairable > New model**, choose [Success or failure trials](/models/recurrent/new?start=trials).
Each row is one block of trials (a version of the design, a lot, a day): its name, how many trials it
had and how many failed, or how many worked. Type the rows, paste them from a spreadsheet or
choose a CSV file. Six versions of a toaster's latch, each pushed down 25 to 50 times, with a failure
counted when it didn't hold:

```
version,trials,failures
1,25,9
2,25,6
3,40,7
4,40,5
5,50,4
6,50,3
```

The model opens on **Reliability by block**: the reliability seen in each block beside the
model's, with its range, and the same for the next five blocks if the design keeps improving
at the same pace. Crow-AMSAA gives a shape β of 0.552, 91.4% for the sixth version and
92.2% (89.0% to 95.4%, 90% two-sided) for the seventh. **Reliability, each trial** is where the
curve is at the end of the data: 91.8% (87.4% to 94.7%).

**Growth models on this data** sets the same blocks under the other growth models beside it,
with each one's AIC. On these data Crow-AMSAA and three others give the seventh version 92.2% to 96.8% with AICs
within 2 of each other, which is too close to choose by, and a constant rate gives 85.2%. None of them has a limit below 100%, so
none gives a reliability the design is levelling off at.

A file with the running count of trials and the failures in each block is read as counts at
inspections with trials as the unit, and gives the same figures.

Three optional columns add more:

- **failure mode** (*each failure's cause*, such as seal or bearing): the MCF of
  each cause, and a growth projection. With no status column, a row with a blank
  failure mode isn't a failure (the system is still running, as the dataset reads
  it), and the result says how many rows that left out.
- **Covariates** (site, duty, operating condition), constant for each system: what
  drives the repair rate. They are the reading's **Covariates (Z)**, used by the **Covariates** models.
- **Observation windows**, under **Gaps in the records (optional)** on the Model step,
  when a system wasn't watched for a while (mothballed, records lost): a
  window-start and window-end column, or type them in as `system, start, end`,
  one a line. A failure has to fall inside one of its system's windows.

## Fitting

Go to **Modelling → Models → Repairable** and press **New model**. Pick your data: under
**Saved data**, your datasets come first, then the samples, and those holding repeated failures
of the same units are at the top (the rest are greyed out, with what to fit them with instead).
Or switch to **Upload a file**: it is saved as a dataset first, on the same screen as
any new dataset, where you say how its columns are read. Then choose a model. The default kind, **Minimal repair**, offers:

- **Crow-AMSAA (NHPP)** — the standard reliability-growth model, and the right
  default.
- **Duane** — the same power law in Duane's terms (cumulative MTBF against
  time). Reliafy fits it by maximum likelihood, not by the classic straight
  line through the Duane plot, so its numbers match Crow-AMSAA's; the Data tab
  says so.
- **Homogeneous Poisson (HPP)** — a constant failure rate with no trend. Useful
  mainly as a null model to compare against.
- **Cox-Lewis (log-linear NHPP)** — a rate that changes by a fixed proportion
  per unit time. An alternative when the trend doesn't follow a power law.
- **Software reliability growth: Goel-Okumoto, Yamada delayed S-shaped,
  inflection S-shaped and Musa-Okumoto (NHPP)** — for faults found in testing
  (software, firmware, or any test-fix programme working down a fixed stock of
  faults). The data is the same: one row per failure found, at its test time,
  with **When did the record end?** set to the hours tested. Crow-AMSAA keeps
  predicting new failures for ever; Goel-Okumoto and the two S-shaped models
  expect a finite number of faults, so they say **how many are left**.
  Goel-Okumoto is the usual first choice (finds fastest at the start); the
  S-shaped ones suit a campaign where finds start slowly, then pick up.
  Musa-Okumoto expects failures to go on, only ever slower, so it gives the
  failure rate now but no faults-left total.
- **Fault-count models: Jelinski-Moranda and Littlewood-Verrall** — for one
  test campaign (one stream of failures; pick one system under **Which
  systems** if the data has several). **Jelinski-Moranda** takes a whole
  number of faults, each found at the same rate, and gives the faults left
  with likelihood-ratio ranges; a range with no upper limit means the data
  don't rule out any number. **Littlewood-Verrall** lets each fix leave the
  software better or worse, so it gives the failure rate and the mean time to
  the next failure but no faults-left total. Neither has a Calculator: their
  answers are on the Faults and Now cards.

Two more kinds sit beside **Minimal repair**:

- **Covariates — proportional intensity.** One baseline failure rate (Crow-AMSAA by
  default) scaled up or down for each system by its covariates. It answers "which
  site, or how much duty, drives the repair rate?"
- **Imperfect repair — generalized renewal (Kijima I and II), ARA, ARI and G1.**
  Crow-AMSAA assumes each repair puts the system back as it was just before the
  failure ("as bad as old"). These models estimate how much a repair really
  restores, somewhere between that and "as good as new".
  The **Renewal (as good as new)** model sits at the other end: every repair
  renews the system, so each time between failures comes from one distribution
  you choose under **Time between failures** (Weibull, lognormal, gamma or
  exponential). It is fitted by maximum likelihood to the times between
  failures, each system's time since its last failure counted as still running.
  The result gives the mean time between failures (how often failures come in
  the long run) with its 90% one-sided lower bound; the Calculator simulates the
  expected failures in a window with their range, and each system's next
  failure under **Plan ahead** starts from the time since its last repair.

Not sure which? Pick **Fit best**. It fits every repairable model to the same
data and keeps the one with the lowest **AIC**: the minimal-repair models,
the imperfect-repair ones, and the renewal model with Weibull, lognormal and
gamma gaps. AIC is 2k − 2 × the log-likelihood, where k is the number of
parameters, so a model pays for each parameter it adds. Lower is better;
models under 2 apart fit about equally well, and the data can't choose
between them. The saved model is the winner. **Diagnostics › Which repairable
model fits best?** shows the ranking with each model's k and its distance from
the best, and, for the software growth models, the faults each expects to be
left and the testing time by which it expects 95% of them found: models close
in AIC can differ widely there. It lists any model that couldn't be fitted, with why in plain words
(imperfect repair and renewal need each system watched without a break, and
a time above 0 between failures, so two failures at the same time are named).
It also lists the models it leaves out: Duane, which is Crow-AMSAA written
another way, and the renewal with exponential gaps, which is the constant
rate (HPP). The software growth models are in the ranking too; on data with
a falling rate, Cox-Lewis and Goel-Okumoto are the same curve written two
ways, so they tie, and the tie goes to Goel-Okumoto, which also gives the
faults left. Jelinski-Moranda and Littlewood-Verrall are left out (they take
one campaign); compare them with the **prediction check** below.

If a fit gets no answer (the connection dropped, or the server failed), it says
so in plain words with **Try again**, which runs the same fit again. A fit the
data can't support says why instead, with no Try again.

You can also build one **from parameters**, with no data: type α and β, or
choose **MTBF and growth rate** to enter a growth plan the way it's usually
written. A first phase of 150 hours averaging 30 hours between failures, growing
at 0.4, is α 10.26 and β 0.6: an MTBF of 74 hours at 400 hours of test.
[Test planning › Reliability growth](/strategy/test-planning/growth) writes the same plan
from a target MTBF: the test time it takes, drawn as it is typed, and saved as a model.

![Mapping a repair history and choosing a growth model](/guides/img/recurrent-01-new.png)

<a id="reading-the-result"></a>

## Reading the result

A saved model opens on its page: the name, then one line with the answer (the
model, the growth shape β with its interval, the MTBF now and the data),
then tabs. Each tab fits the screen.

**Failures over time** is the heart of it: the **mean cumulative function
(MCF)**, cumulative failures per system against time, with the observed steps
and the fitted curve. Its *shape* is the evidence. Curving upward means failures
are coming faster; flattening means they're coming slower; a straight line means a
steady rate.

![The mean cumulative function: observed steps against the fitted curve](/guides/img/recurrent-02-mcf.png)

Every chart on a repairable model (the MCF, failures by cause, the Calculator's
curve, each system's next failure and the Duane plot) has a **CSV** button
beside PNG and SVG. It saves the numbers drawn, at full precision: for the MCF,
the observed steps with their 90% two-sided band, then the fitted curve, with
the time unit in the column names.

The number that formalises this is **β**:

- **β below 1** — failures come slower as time goes on.
- **β = 1** — a constant rate.
- **β above 1** — failures come faster as time goes on.

β comes with its **90% range** (confidence interval). Reliafy shows both and
doesn't judge them: a range that includes 1 is consistent with a constant rate,
and one wholly on one side of 1 points that way. What it means for the system is
your call.

The panel beside the chart gives the **failure rate** (ROCOF, the rate of
occurrence of failures) and the instantaneous **MTBF** at the end of
observation — the honest MTBF for a repairable system, which is a *current*
rate rather than a lifetime average. For a growth test it also gives the
**demonstrated MTBF** as a 90% lower bound ("MTBF ≥ X at 90%"), using Crow's
exact bounds from MIL-HDBK-189C when the test design allows (a constant-rate HPP
uses exact chi-square bounds). Below them, the growth shape β with its 90%
range.

When the data names each failure's cause, the switch under the chart changes
**All failures** to **By cause**: the MCF of each cause, with the 90% band of the
one you pick, and each cause's own growth shape β. Often one failure mode is
coming faster while the rest are steady.

**A software growth model** adds a **Faults** card beside the chart: the
faults **left** after the test and the number **expected in all**, each with
its 90% two-sided range, how many were **found**, and the testing that would
find **95% of all faults** and how much **more testing** that is (each with
its 90% two-sided range from the fit's uncertainty). The chart carries the
model on past the **End of test**, dashed, to the point where that share is
found, with its range, and draws the other growth models fitted to the same
data over the same time. **Growth models on this data**, under the chart,
lists them all, lowest AIC first: the faults each leaves and when it has that
share of them found. Choose **90% found** or **99% found** there if that's your
target: the card and the chart follow. Models less than 2 apart on AIC fit about equally well,
so the data can't choose between them: say both answers. The **Now** card gives the failure rate at the end of the test; the
**Calculator**'s window gives the failures to expect over more testing (for
example from 400 to 600 hours). The range on the faults left is a Wald
range: with few faults found, or little of the levelling off seen yet, its
upper end is too low. The range on the number expected in all starts no
lower than the faults already found. Each range is worked out on its own, so
the faults left and found don't add up to the range in all. Musa-Okumoto shows
no Faults card, and says why.

To fit another model to the same failures, open **⋯ › Fit another model** on
the saved model: it starts from the same data, columns and end of test.

Goel-Okumoto refuses data whose failures don't come slower as time goes on.
The S-shaped models (Yamada delayed and inflection) can still be fitted to
such data, because their curve rises before it levels off; their result then
carries a warning with the failures' mean time and the one a constant rate
would give, since their total and faults left come only from the assumed
levelling off.

**Effects** (covariate models only) gives each covariate's effect as a rate
ratio, charted with its 90% interval and listed: *site Inland: failure rate
ratio 2.2 (1.37 to 3.4, 90% two-sided)* means failures come about 2.2× as often
as at the reference level. A text covariate is compared with the
level most systems have; an interval that includes 1 means the data can't rule
out no effect.

**Imperfect repair** shows the repair effectiveness in its **Each repair** card —
the share of the age gained since the last repair that a repair restores, about
79% in the sample — with 100% as good as new and 0% as bad as old, and its 90%
range; where the range reaches either end, the card names it. A range that rules
out both ends points to partial repair; reading it is your call. The restoration factor q is shown too
(restores 52% means q = 0.48), the number a repairable block's repair quality
takes.

## Can I trust it?

The **Diagnostics** tab holds the checks, each titled with its question:

- **Is the failure rate changing?** The Laplace and MIL-HDBK-189C **trend
  tests** give each test's statistic and p-value (how often a pattern this
  strong arises by chance with no trend), so you can judge whether you're
  reading noise. If you fitted a constant-rate model (HPP), compare it with
  Crow-AMSAA by AIC.
- **Is reliability growing?** The **Duane plot**: the cumulative MTBF against
  time on log scales, with the growth shape β and two slopes: a straight line
  through the data's points, and the model's own line (1 − β for Crow-AMSAA).
  A slope above 0 means failures are getting further apart, below 0 closer
  together. The two differ when the points don't lie on a line: the early
  points, from few failures, pull the first one most.
- **Do the failure times follow the model?** A **Cramér-von Mises** test of the
  fitted model against the event times.
- **Does any system fail more than the model expects?** Each system's failures
  against what the model expects over its own window: the counts, the
  chance of that many or more (a p-value for one system), and the 5% level
  divided by the number of systems (Bonferroni), since the largest excess is
  picked from all of them. It doesn't say whether any system stands out;
  that's your call. Where every system in the data has a failure it says so, since any that never
  failed are missing: add how many there are (**Systems with no failures**), or each one's expected failures are too high.
- **Which software model predicts best?** (one stream of failures, on a saved
  model) Press **Run the prediction check**: each software model and
  Crow-AMSAA is fitted to the first 10 failures, then 11, and so on, and scored
  on how well it predicted the next failure. It takes up to a minute and is
  kept with the model. The table gives each model's steps predicted, its
  prequential log-likelihood below the highest (Δ; a difference of 0.69 is a
  likelihood ratio of 2). Models are scored over the steps they all predicted,
  so one whose fit was refused at most of them is left out and marked **not
  scored**. It also gives the **u-plot** distance (whether the failures came
  sooner or later than predicted, against its 5% limit) and the **y-plot**
  distance (a bias that changes over the test).
- **Is repair as good as new, or as bad as old?** (imperfect repair) The repair
  test: a likelihood-ratio test of the fit against each, with its p-value and
  whether it is ruled out at the 10% level.

Beside them are the **fit statistics** (AIC, BIC, log-likelihood), to compare
with another model fitted to the same data. **Data** lists what the model was
fitted to (systems, failures, each system's count), how it was fitted, and
every parameter with its interval.

## The calculator

The **Calculator** answers the planning questions directly: expected failures
by a future time, the failure rate or the MTBF at a given point, and — with a
start time under **Over a window** — the failures to expect in that window, with
the average rate and MTBF across it. Each figure on a saved model has its 90%
range (the MTBF also its 90% lower bound). An imperfect-repair model is simulated,
beyond the data too; a covariate model is read at the values you choose (a site,
a duty). **From now on** gives the fleet's failures over the next stretch from
where each system is now (**Failures** for a model of one system, **Fleet
failures** for several). Both give the 90% range of **how many** failures
there will be (chance and the fit's own uncertainty: the range to plan spares
from), and beside it the narrower range of the expected number (the fit's
uncertainty alone). **Stock to hold** is the smallest stock with at least the
chance of not running out you pick (90% unless you choose another), with the
chance of running out at that stock and at one fewer; and **At the record's
average rate** shows the same stretch on the whole record's average, the way a
store ordering on the average would see it. That sizes a spares order or a
maintenance budget; the dollars stay with you. Use it for a stream of
replacements counted as one process, such as a fleet's replacements against fleet
hours. For a fleet of individual items with known ages and a life model, with a
lead time, use the spares card in a
[fleet forecast](/guides/forecast-fleet-failures-and-spares) instead.

**Next failure**, on a saved model, takes one system's age now and a stretch
ahead: the chance it fails in that stretch, the chance of none, the failures
to expect, and the median time to its next failure. On a fitted model each
comes with its 90% one-sided bound on the safe side: at most this chance of a
failure, at least this long to the next one. On an imperfect-repair model
(Kijima, ARA, ARI, G1) or a renewal model the age is the time since new (or
since the last repair, for renewal) with no failure since: no repair has
happened yet, so how good the repairs are doesn't change the answer, and the
bounds come from the uncertainty in the life parameters alone. The figures are the
same as the `analyse next_failure` tool's, and Download as Python prints them.

## Plan ahead

**Plan ahead** holds the decisions, each where it applies. On a fit that isn't
saved yet, Plan ahead is there too: its tools work on the saved model, so each
asks you to **Save to plan ahead**, which saves the fit under its name and opens
the model at that tool. On a saved model, **Use this model**, top right, lists the
same tools with a line on what each gives.

- **MTBF and target** (minimal repair, a failure rate that changes with time): the
  MTBF against time with its 90% range. Type an **MTBF to reach** for the time it gets
  there, its range, and how much more test time that is than the data. In the growth plan
  above, 100 hours is reached at 849 hours of test. The range has no upper end when more
  than 5% of the curves the fit allows never get there. **Beside another model** draws another saved
  repairable model on the same chart, so a growth test sits beside its plan, with
  both MTBFs at the end of the data and both times to the target. For success or
  failure trials the target is a reliability in %, and the answer a number of trials.
- **Next failure** (imperfect repair): each system's chance of running a further
  time without failing, from where its own history leaves it.
- **Growth projection**: for a growth test, the MTBF the system reaches once the
  fixes for each failure mode are in (AMSAA-Crow, MIL-HDBK-189C). It needs a
  column naming each failure's mode, and you mark each mode as not fixed (A),
  fixed after the test (BD) or fixed during it (BC). A field trial whose units
  ended at different times is cut to a common end of test (the earliest, or the
  one you type), and it says what was left out. With no **End of test** typed it uses the
  one the model was fitted to. With modes fixed during the test, the demonstrated MTBF uses a
  shape corrected for bias, so it differs a little from the **MTBF now** in the heading.
- **Release time** (Goel-Okumoto, the S-shaped models, Musa-Okumoto): the
  cheapest time to stop testing and release (Okumoto and Goel). Enter the
  cost of a unit of testing time, of a fault fixed in testing and of a fault
  found in use; under **Reliability target and end of use (optional)**, how
  long the software stays in use (Musa-Okumoto needs it: its failures never
  stop) and a reliability target with its mission. The answer gives the
  release time with its 90% two-sided range, the testing still to do past the
  data (in weeks too, if you give the **testing in a week**), the expected total
  cost, and the times within 1% of the least cost. A
  table sets **Release now** beside **At the least cost**: the expected cost,
  how much of it is still to come (the testing done and the faults found by now
  are spent either way), what that saves on releasing now, the faults left for
  use and the failure rate then. Under it, the release time and cost by each
  **other growth model** fitted to the same data. If
  the least-cost time is before the testing already done, it's labelled so and
  only releasing now is shown. The testing cost is per unit of the model's
  clock: for a clock in hours, divide a week's cost by the hours tested in a
  week. **Save analysis** keeps the answer under Strategy, where you can share
  it or put it in a report.
- **Overhaul interval** (minimal repair): if you're deciding whether to keep
  repairing or overhaul or replace, the cost-optimal interval from the
  **Repair cost per failure** and the **Overhaul or replacement cost** (either
  leaves the system as good as new), with its 90% range. **Cost rate change
  against repairs only** is the percentage the optimum's cost rate differs from
  repairing alone, with repairs only costed over the horizon shown under it (three intervals). For one
  system, the curve also marks where its record ends. **Against the other plans**, under the curve, puts the
  best interval beside the best number of failures to renew at, renewing where the record ends, and
  repairs only, each with its cost rate. A software growth model's rate
  falls, so overhauls never pay: it has no Overhaul interval or Overhaul and
  replace, and it can't be a block in a repairable RBD.

## Run it yourself in Python

**Download as Python**, first in the model page's **⋯** menu, gives a script that refits a repairable model with
SurPyval from its data and prints the numbers on the page. It's free for everyone who can open the model.

## Where to go next

If the same equipment also has a wear-out story at the component level, fit those
as ordinary [non-repairable models](/guides/fit-your-first-model) — the two views answer
different questions and are complementary, not competing.

A saved repairable model can also drive a
[fleet failure forecast](/guides/forecast-fleet-failures-and-spares) for
repairable equipment, counting every repeat failure across the fleet.

The models come from [SurPyval](https://github.com/derrynknife/SurPyval), an
open-source Python library; its
[recurrent event modelling docs](https://surpyval.readthedocs.io/en/latest/Recurrent%20Event%20Modelling%20with%20SurPyval.html)
fit them in code.
