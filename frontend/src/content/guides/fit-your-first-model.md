---
title: "Fit your first non-repairable model from a CSV"
task: "How do I turn a spreadsheet of failure times into a fitted reliability model?"
category: "Getting started"
prerequisites: "A CSV with a column of failure times. Censored units are welcome but not required."
related_href: "/models/new"
related_label: "Fit a model"
order: 1
---

Everything else in Reliafy is built on a fitted non-repairable model, so this is the place
to start. The input is modest: a column of numbers saying how long things lasted.
The output is a distribution you can ask questions of — what fraction survive to
5,000 hours, when will 10% have failed, what's the mean life, and is this thing
wearing out or failing randomly.

## What your data needs to look like

One row per unit, and a column of times. That's the minimum:

```
hours
312
420
506
```

The units can be anything — hours, cycles, kilometres, months — as long as
you're consistent. What matters far more is the second column most real datasets
need: **censoring**.

A censored unit is one that hasn't failed yet. If you pulled 30 pumps from
service and 18 had failed while 12 were still running fine when you stopped
looking, those 12 are not "failures at the time I stopped looking" — they're
units that survived *at least* that long. Throwing them away, or worse, treating
them as failures, will make your equipment look considerably worse than it is.
Reliafy handles them properly if you tell it which is which. Any two codes will
do (you say which means what when you map the columns), but the convention is
`0` for a failure and `1` for a still-running unit:

```
hours,censored
312,0
420,0
2000,1
```

If you have interval data (the unit failed *somewhere between* two inspections),
or counts, or truncation, those are supported too — but exact times plus
censoring covers most real cases.

## Loading it in

Reliafy opens on [Home](/home): what changed, what needs attention and your
recent work, with **Start here** cards while your workspace is new. Your data
goes in once, as a dataset, and the dataset remembers how its columns are read.
Every model you build from it then asks nothing about columns.

To find anything later, use **Search…** in the top bar, or press **⌘K**
(**Ctrl K** on Windows) on any page. One box finds your data, models, diagrams
and saved analyses by name or tag, the app's pages and tabs, and these guides,
with small typos forgiven. Use the arrow keys to move and Enter to open.

Upload it under [Data](/data) → **New dataset**: drop a CSV or Excel file (for
a workbook, choose the sheet and the header row), **Paste the data** from a
spreadsheet, **Type it in** (below), or bring a **Warranty table** (below).
Reliafy shows the first rows, then asks once how the columns are read.
Each column's name carries a small tag (text, integer, number, date, year): the way
Reliafy read it. A column of times tagged *text* is the sign to look at the
file: a value like `14,010` with a thousands separator, or a stray letter, is
read as text, so clean it in your spreadsheet first, or hand it to the agent.
A saved dataset's page previews its first rows; **Show all rows** opens the whole
table, numbered from 1, a couple of hundred at a time, to find a single value
(a time ten times the others, say) before you fit.

The dataset's **Life data** tab also shows how its columns are read, in one
line (*How “Bearings” is read: Time to failure (x) = Age (hours) · Failed or
still running (c) = Status*). If it's wrong,
press **Change** beside it, fix the selectors and press **Save the reading**:
later models use the new reading, models already made keep the one they were
fitted with, and the rows themselves never change. You don't need to delete
the dataset and upload it again. A reading Reliafy guessed says *guessed —
check it*, with **Looks right** to keep it. Samples and datasets shared with
you for viewing show the line without **Change**.

### A few lives: type them in

For a handful of units there's no need for a file. Choose **Type it in** and
write the lives as text, separated by commas:

```
120, 310, [400, 450], 1000+
```

- a plain number failed then: `120`;
- `1000+` is still running at 1000 (it hasn't failed yet);
- `[400, 450]` failed some time between 400 and 450, found at an inspection;
- `<50` (or `50-`) failed some time before 50, found failed at the first look;
- `3*200` is three units that failed at 200;
- `300 | (50, inf]` was observed only after 50 (it was in service before
  records began);
- one unit's repeated failures go on a line of their own, its id first:
  `P1: 120, 310, 1000+` (repairable data).

The **Paste or type** box on a new model takes `1000+`, `<50` and `3*200` too.
Windows, late entry and a unit's repeated failures need **Type it in**.

**What can I type?** under the box lists the same. As you type, Reliafy says
what it read (*4 units: 2 failed, 1 in a window 400–450, 1 still running at
1,000*), the columns it will save, and its **Lifetimes**, one line per unit
drawn just as the dataset's page will draw them (*Not saved yet*). If it can't
read something, it says
where and what to write instead (*Entry 2 (line 1, “abc”): Can't read
'abc'…*). Give the unit of the times and a name, then **Create dataset**. The
dataset is saved exactly as the same data in a spreadsheet would be, so
fitting, comparing groups and everything else work the same.

A dataset of up to 200 rows offers **Show as text** under its preview: the
same text, to copy into an email or a report, or to type in again. Over the
API, MCP and the command line it's `change dataset_upload` with `notation`
(`reliafy upload --notation "120, 310, 1000+" --name Seals --unit hours`).

### Warranty returns: a warranty table

Field returns are often kept as a warranty table (a "Nevada chart"): one row per
shipment month with the units shipped, and how many of them came back in each
later month. Choose **Warranty table** under **New dataset** and paste the table
from your spreadsheet, or press **Read from a file…** for a CSV or Excel sheet.
A CSV dropped on the file box with this layout (a shipment column, then counts
in each period) shows **Read as a warranty table**, which opens the same reader
with the file in it. Each row is the shipment's label, the number shipped, then its returns in each
period; a header row is optional:

| Shipment | Shipped | Jun | Jul | Aug |
| --- | --- | --- | --- | --- |
| Jun | 100 | 3 | 3 | 5 |
| Jul | 140 |  | 2 | 4 |
| Aug | 150 |  |  | 4 |

Under **Columns**, **Calendar periods** is the layout above: each column is a
month, and each shipment starts one column further right, so the table is a
staircase. If your columns are months in service instead (every row starts in
the first column, and a row ends at its first blank), choose **Periods in
service**. Give the **Unit of one period** (Months by default, or Weeks…).
A last column headed *Total* (or *Sum*, *Cumulative*) is each row's total, not
a period: it's skipped, and the summary says so. A last column without such a
header that equals each row's sum is named, and you're asked to delete it.

As you paste, Reliafy says what it read (*3 shipments, 390 units: 21 returned
in service, 369 still in service (1 to 3 months)*), each shipment with its time
in service, returns and units still in service, and the rows it will save. A
return in a shipment's third month in service failed some time between 2 and 3
months old, so it is saved as interval censored; the units not returned are
still running at their shipment's age on the last month (right censored). This
is the reading of SurPyval's `NevadaTable`. The dataset is ordinary
Non-repairable life data (columns xl, xr, c and n), so you fit it as any other.
Over the API, MCP and the command line it's `change dataset_upload` with
`layout` `warranty` (or `warranty_age`) and a unit
(`reliafy upload returns.csv --layout warranty --name Returns --unit months`).

### See every unit's lifetime

Under the reading, **Lifetimes** draws one line per unit, read exactly the way
a fit will read the dataset: from when the unit came under observation to its
last time. A filled dot is a failure, an open ▷ a unit still running (last seen
working), a thick bar a failure found between two inspections, an open ◁ a
unit found already failed, and a short bar at the start a unit that entered
late (observed only from then). Above the chart, a count says what the reading
gives, for example *25 units: 18 failed, 7 still running*. For repairable data
each system is one line with a tick at each failure, and a bar where its
record ends.

It's the quickest way to catch a wrong reading: if every unit shows as failed
when you know some are still running, the status column is the wrong way
round. Press **Change how it's read**: while you change the selectors the
lines are redrawn with your change (*With your changes, not saved yet*), and
**Save the reading** keeps it. Sort the lines by time, by unit (or row order)
or by a covariate with a few values, which also colours them. Above 200 units
the chart shows an even sample across the order, with **Show all**; the count
is always of every unit. On a phone the chart scrolls inside its card.

### How the columns are read

Most files need three things: the **time**, its **unit**, and whether each row
**failed or is still running**. Reliafy fills them in from the column names and
values, so you usually only check them. The letter after each name is SurPyval's
own, the one the API uses.

- **Time to failure (x)**: how long each unit ran before it failed, or has run
  so far if it's still running. Required: every model is built on it. It needn't
  be time: operating hours, cycles or kilometres all work, and so does a
  strength or a load, which the form then calls **Value at failure (x)**.
  With dates or calendar years instead (*installed*, *failed*), the form works
  the ages out: **Add the days** counts from another column on the row, from the
  failure before it (a list of one machine's failures) or from a start date, and
  **Add the ages** does the same for years. A row with no end date is read as still
  running on the day you give. When nothing else is asked, **Add the days and create**
  does both.
- **Unit**: pick one or type your own (guessed from the column name where it
  can be), or tick **no unit** if the values really have none. It flows
  through to every chart and result.
- **Or a range, if found at an inspection**: one line under the time, open by
  itself when your file has a range or some times are blank. **Last seen working
  (xl)** is the last value the unit was seen working, **Found failed (xr)** the
  value it was found failed (blank: still running). Pick only the range when
  every row is one. Pick the time as well when some rows have an exact value
  and others only a range: each row is read on its own.
- **Failed or still running (c)**: `0` = failed and `1` = still running.
  Required too: pick the column, or tick **No status column: every row
  failed**, because without it a model can't tell failures from units still
  running. If your column uses `1` for a failure, tick **my column uses 1 =
  failed**. A column of words (*Failed*, *Running*) is read for you, and the
  line under it shows how (*Failed → 0, Running → 1*), with a switch to
  flip any one.

The rest wait under **More columns**, which opens by itself when your file uses
one of them:

- **How many units (n)**: how many units the row stands for, if one row
  represents several identical units. It moves up beside the time and status when
  your file has a count. When another column of whole numbers might be one, the
  form says it's used as a covariate, and **Use it as the count** changes that.
- **Observed from (tl)**: late entry, for units already in service when records
  began (*Entered at (h)*).
- **Observed up to (tr)**: when records stop (*Observed until*). Same unit as
  the time; a blank cell is no limit on that row.
- **Item (i)**: which item each row belongs to (a tag, a serial). Optional: a
  repairable model, readings and rows that follow an item over time need it.
- **Reading (m)**: a measured value (wear, vibration), with its unit.
- **Failure mode**: when units fail in more than one way, each mode is a
  competing risk (see [competing risks](/guides/competing-risks)).
- **State (s)**: the state the unit was in during this row, for data that moves
  between several states. Optional; it is kept with the dataset for later.
- **Second clock**: a second measure of use, such as starts beside hours (see
  [two clocks](/guides/two-clocks)).

Last come the **Covariates (Z)**: every column not used above, such as a load, a site
  or a duty. A plain life model ignores them; a regression offers them. Columns
  that are rarely covariates start as **not used**, greyed, each with why (*an
  id*, *a date*, *free text*, *one value*), and one tap includes any of them.
  A line sums it up: *Z: Load, Site, Duty (3 covariates) · not used: Remarks,
  Commissioning date*. Give a covariate a unit if you like.

Anything that needs settling is said beside the selector it concerns, and when
**Create dataset** is greyed the reason is beside it. Blank rows are skipped.

If your file has no header row, tick **No header row**: Reliafy names the
columns `col 1`, `col 2`, … so the first row stays data.

A dataset can also carry **measurements**: readings taken on the same units
over time, one row per reading. They sit beside the life data on the
dataset's page, on its **Measurements** tab, and feed a
[condition and life model](/guides/condition-based-risk).

### One sheet, several datasets

A sheet often holds more than one kind of thing: transformers, coal mills and
boiler feed pumps, each row naming its class in a column. Once the file is
chosen, pick that column in **Group by**. Each value becomes its
own dataset, named with the **Dataset name** you typed and then the value
(*Plant – Transformer*, *Plant – Coal mill*). If you already have a dataset with
that name, " (2)" is added.

- Before anything is saved, the box lists what it will make, with each
  dataset's rows: *Plant – Transformer · 24 rows*.
- Rows with no value in that column are left out, and the box says how many.
- The column itself isn't kept: every row of a dataset holds the same value.
- The one reading you set applies to every dataset the split makes.
- On the Free plan every saved dataset counts towards the limit; if they won't
  all fit, the box says how many more you can save, and nothing is saved.
- **Save 3 datasets** saves them all at once, then lists them with a link to
  each.

Over the API and MCP, `change dataset_upload` takes `dataset_col`, and the
reading as `x_col`, `c_col`, … `z_cols`; columns you don't name are guessed,
and the answer says how they were read.

## Building the model

Go to **Modelling → Models → Non-repairable**, press **New model** and choose
**Fit to data**. The fit runs in three steps: **Source**, **Model** and
**Result**. The source step asks where the data comes from:

- **Saved data** lists every dataset you've saved (yours first, then the
  samples), with its rows, what it holds and when it was added. Pick one to
  see its first rows and how its columns are read. Datasets that hold other
  kinds of data (repeated failures of the same units, or readings alone) are
  greyed out, with what to fit them with instead.
- **Paste or type** takes a column of times, with an optional 0/1 status
  column.
- **Upload a file** takes a CSV or Excel file.

Pasted values are saved as a dataset straight away and the fit goes on to the
**Model** step, where you choose their time unit: the paste already says which
column is the time and which the status. A new file is saved as a dataset
first, through the same **New dataset** screen, so it's read the same way.

![The new-model flow: pick a saved dataset, see its first rows and how its columns are read](/guides/img/fit-01-new.png)

The **Model** step opens with the dataset's reading in one line, for example
*Time to failure (x) = Age (hours) · Failed or still running (c) = Status ·
Covariates (Z): Load, Site*,
with the failures and units still running counted under it. Roles this model
doesn't use are shown quieter. **Change** opens the same selectors as the
upload: what you keep there is saved with the dataset and used by every later
model. Models already made keep the reading they were fitted with, so a refit
gives the same answer.

To change how a saved model reads its data, open the model and choose
**⋯ → Edit fit**. It opens beside the model's plot and numbers: change the
x, c or n columns (or the distribution) and press **Refit & update**. The page
shows the new fit straight away and the model keeps its id, so everything that
uses it takes the new fit.

To try a different reading without changing the dataset, press **Use for this
fit only** instead of **Save the reading**. That suits a fit on one clock of
two, or every failure fitted as one with the failure mode set to none. The line
then shows *this fit only*, and the dataset keeps its own reading for every
other model. A sample, or a dataset shared with you for viewing, can't be
changed, so a change there is always for this fit only.

![The Model step: how the dataset's columns are read, in one line, with Change](/guides/img/fit-04-data-step.png)

A dataset saved before readings existed is read the way its last model read
it, or guessed, and the line says *guessed — check it*: press **Looks right**
(or **Change**) once, and the reading is kept.

If the dataset has covariates (Z), choose **Life model, no covariates** or
**Regression on Z**: a regression starts with every covariate ticked; untick
any you don't want (see [covariates](/guides/covariates-and-regression)). A part worn by two measures of use
(hours and starts, flight hours and landings) takes a second clock column too, under **More columns** (see
[two measures of use](/guides/two-clocks)). When
the rows follow each item over time (start and stop rows), a regression fits
the covariates over time, and a life model reads one life per item: its last
time and its status then.

## Choosing a distribution

Then, still in the **Model** step, pick the model. Weibull is the default. If you
don't know which distribution you want — and often you genuinely don't — choose
**Best fit (auto)** and Reliafy will fit every candidate
and keep the one with the lowest AIC, showing you the full ranking so you can
see how close the runners-up were. **Rank by** changes the score: **AICc** for
few failures (under about 40), **BIC** to favour simpler distributions, or the
negative log-likelihood, which charges nothing for extra parameters and so
always leans to the most flexible. The ranking shows each candidate's number of
parameters and how far it is behind the best; **within 2, the data can't tell
them apart**, so prefer the one with fewer parameters. Distributions that can't
be fitted to your data (a negative time, say) are skipped, and the ranking says
which and why. When every value lies between 0 and 1 (shares, fractions), the
Beta (0 to 1) competes too. The four-parameter Beta and the Uniform are never
ranked: their ends are fitted to your data's extremes, which makes their AIC
look better than it is. The ranking lists them under **Not ranked**, with the
reason; you can still fit either one on purpose. Reliafy also warns when a three-parameter winner rests on very
few failures.

If you do want to choose: **Weibull** is the workhorse and handles wear-out,
infant mortality and random failure through its shape parameter. **Exponential**
assumes a constant failure rate — simple, and right more rarely than people
assume. **Lognormal** suits repair times and fatigue. There's also a full set of
discrete distributions for cycles-to-failure data, non-parametric estimators
(Kaplan-Meier and friends) when you don't want to assume a shape at all, and
regression models when failure depends on covariates like temperature or load.

For counts (cycles, demands or shots to failure), **Best fit for counts (auto)**
does what Best fit does for times: it fits every count model (Poisson,
Geometric, Negative Binomial, Discrete Weibull, Beta-Geometric and the
discretised ones) to the same counts and keeps the winner on the score you
choose. The Diagnostics tab shows the whole ranking, with the same "within 2"
rule and what couldn't be fitted.

## A few failures: fit with a prior

With only a few failures, the data alone says little. Often you already trust
something else: a model you saved earlier, a record in the data library, the
vendor's numbers, or a belief such as "the B10 is about 5,000 hours". In the
**Model** step, set **Method** to **With a prior**. Your failures and running
units then move that prior.

1. Choose the **prior**: a saved model, a library record (picked from the
   library search), numbers you know, a range ("around a value, between two
   bounds") or a B10 you believe. Typed numbers are in your data's unit, shown
   beside them.
2. For a saved model or typed numbers, choose **how much to trust it**: *Trust
   it closely* (each number within about 10%), *Use it as a guide* (about 30%)
   or *Only a starting point* (about 60%).
3. Press **Fit with the prior**.

A belief you type, such as a B10 *about* 6,000 hours that would surprise you
under 4,000 or over 8,000, is centred on the value you gave: the prior's B10 is
6,000 hours, not a point between the two surprise values. Beliefs like this
are even in proportion, and these two aren't: 6,000 is 1.5 times 4,000, but
8,000 is only 1.33 times 6,000. So the prior's 90% range is widened on the
short side, to 4,000 to 9,000 hours, keeping both surprise values inside it,
and a note on the result says so. **Numbers, each with its own range or
spread** are centred on the values you typed in the same way.

A maker often gives a value and one number for how unsure it is: "26,000 hours,
with a spread of 0.25 on the log scale". Under **Numbers, each with its own range
or spread**, press **A spread on the log scale** and type both: the spread is the
standard deviation of the value's natural log, and the 90% range it means shows
beside it (17,200 to 39,200 hours).

Type an age beside **Reliability at**: the result gives the reliability and the
chance of failure by then, each with its 90% one-sided bound, and the chance the
prior alone gives there, so you can see how far your data moved it. Past the
oldest age in your data it says so, and a dotted line on the chart marks where
the data stop. The chart shows the prior as a dashed
line under the fitted curve, with its 90% credible band. The table puts the
prior's numbers beside the fitted ones. The parameters carry a 90% two-sided
credible interval; the B10 and the mean life, the prior's and the fitted, are
lives, so each carries a 90% one-sided lower bound (*at least …*). A credible interval means there's a 90%
chance the value lies in it, given the prior and the data. It isn't a
confidence bound. Save it like any other model. It keeps its prior: what the
prior was and how far it was trusted.

A fit with a prior takes the times and a status column, including failures found
at an inspection: a status of **found failed**, or the pair of columns *last seen
working* and *found failed*. Counts, truncation, covariates and failure-mode
columns are for a plain fit.

## No failures yet: the zero-failure bound

When every unit in the data is still running, there's nothing to fit a
distribution to, and the Model step says so with a panel headed **No failures
in this data**. It still answers the question you have: *these units ran this
long without failing, so how reliable are they at least?*

Give it the **assumed shape β** (1, the default, is a constant failure rate,
the exponential), the **confidence** (90% by default) and, if you like, a
**mission time** (the longest run otherwise). It gives the reliability over the
mission, the B10 life and the mean life, each as its 90% one-sided lower bound,
plus the most the failure rate can be for a shape of 1. The
shape is an assumption, not something the data can tell you, so it is stated
with the answer: a different shape gives a different bound. When every unit
ran the same time, the reliability over that time is the success run,
(1 − confidence)^(1/units), whatever the shape. **Download as Python** gives
the same numbers from SurPyval.

<a id="reading-the-fit"></a>

## Only a count: failures in a total running time

Fleet records often come down to two numbers: 6 failures in 4.2 million unit-hours. That's all a
constant failure rate needs. Go to **Models › New model › Count failures in a running time**, and type the
failures and every unit's running time added up (*4.2 million* is fine, and so is *480 years*). The model's failure rate is the failures over the time, 1.429 per million hours,
with exact 90% bounds of 0.622 to 2.820 from the chi-square distribution, and the same in **FIT** (failures
per billion hours, how electronics rates are quoted): 1,429 FIT, 622 to 2,820. Tick **The test stopped at its last failure** for a test ended by a
failure; leave it unticked for field data or a test run for a set time.

It works wherever a fitted model does, bounds included. It says nothing about wear: if you have each
unit's age, fit those instead.

## Reading the fit

The figures come first, in one line under the model's name: the distribution,
the shape β with its interval, the B10 life with its lower bound, the
mean life and the data. Under it are five tabs, each fitting on the screen:
**Probability plot**, **Calculator**, **Model characteristics**,
**Diagnostics** and **Data**. **Use this model**, top right, opens a list of the
tools that take this model: a replacement interval, a fleet forecast, a
demonstration test, a block in an RBD and, with the asset register, the
positions it goes on, each with a line on what you get there. **Used in**, under the figures, links everything that uses the model: the
RBDs (and which blocks), the positions it's on, the fleet forecasts and the
saved analyses. They're found by the model itself, so a renamed model keeps
them.

The panel beside the probability plot has:

- **Parameters** — each fitted parameter with its 90% interval, the number of
  observations, and **Fit statistics** (the AIC, which opens the Diagnostics
  tab).
- **Median life (B50)** — for a distribution whose parameters don't show the
  life directly, such as the lognormal (an exponential shows its **Mean life
  (1/λ)** instead). A Weibull shows only its parameters: β with its interval is
  the figure to read, as below. The app doesn't put a word on it; reading β is
  your call.

The **Model characteristics** tab has the mean life (MTTF) and the B-lives (B1,
B5, B10 and B50), each with its lower bound at one confidence you choose.
An **Exponential** fit (a constant failure rate) to failure and suspension
times gets exact chi-square bounds, which hold at any number of failures. The
note under the B-lives says whether it assumed the test was time-terminated
(some units were still running: any suspension) or failure-terminated (every
unit failed, so the record stops at the last failure).
When the model's unit is hours, days, weeks, months or years, each answer also
shows in a friendlier unit ("9,730 days, ≈ 26.6 years"): pick it under **Also
in**, or pick the model's own unit to hide it. The model, its inputs and its
plots stay in the data's unit.
**Diagnostics** asks whether you can trust the fit: the fitted curve over the
data's own estimate, a P-P plot of where the failures fell against where the
model expects them, the ranking of every other distribution on the same data,
and the fit statistics (log-likelihood, AIC, AICc and BIC). BIC and AICc count
their sample size n as the number of failures, not the rows (a unit still
running adds nothing to n), so the card shows **Failures** beside
**Observations**. **Data** lists the failures, how the model was fitted and
every parameter.

AIC only ranks distributions against each other: the best of a bad bunch still
comes first. The **Goodness-of-fit test** card answers the other question,
whether the distribution describes the data at all. It gives the
Anderson-Darling statistic (how far the data sit from the fitted curve, with
extra weight in the tails) straight away. **Calculate the p-value** adds how
often data drawn from the fitted model would sit at least that far off, found
by refitting simulated data censored as yours were. It takes up to about 10
seconds, so it isn't part of the fit; for a slow distribution it uses fewer
refits than the usual 200 and says how many. A small p-value (under 0.05 or 0.10, say) is evidence
the distribution doesn't fit; a large one means the data give no reason to
doubt it, which isn't proof it is right. The Best fit ranking lists each
candidate's Anderson-Darling statistic beside its AIC. Inspection data (failures
found between two checks) has no such test, and the card says so.

For a two-parameter distribution (Weibull, Lognormal, Normal, Gamma…), the
**Which pairs of parameter values fit the data?** card draws the likelihood
contour: how the log-likelihood falls away from its maximum as the two
parameters move together. The solid line is the 90% joint region, every pair of
values within 2.303 of the maximum log-likelihood (a likelihood-ratio test,
chi-squared with 2 degrees of freedom); the dashed lines are other levels below
the maximum, and the dot is the fitted pair. The line under the card gives the
least and greatest value of each parameter inside the region. The region is
joint, for the two parameters together, so it reaches a little past each
parameter's own 90% bounds on **Model characteristics**, which hold one at a
time. A long, tilted region means the two estimates move together: a larger
scale goes with a larger shape, say. A model with one parameter or more than
two, or a region that runs to the edge of the parameters' range, has no
contour, and the card says why. Over MCP, `get model` with `contour` gives the
region's boundary and bounds.

![A fitted Weibull model: probability plot, parameters and the failure pattern](/guides/img/fit-02-result.png)

The **probability plot** is the one to look at first. It puts your data on paper
where a good fit is a straight line. If the points track the line, the
distribution is a reasonable description of your data. If they curve away
systematically, or fall into two distinct groups, that's telling you something
real — often that you have two failure modes mixed together and would be better
off splitting the data.

The key says where the points sit (**Data (Nelson-Aalen)**), and **Fit method**
in the panel says what chose the line. Hover over the plot to save it (PNG, SVG):
the picture carries the parameters to four figures, B10 life, data and method.

A line fitted by hand on Weibull paper gives different numbers from maximum
likelihood, as the two weigh the points differently, and suspensions most of all.
**Fit by probability plot** under the panel of a saved model opens the same
data with median ranks set; the model you have stays as it is. From a new fit, set
**Fit method** under
Advanced fit options to **Probability plot (MPP)**. Two more choices then
appear. **Plotting position** is how each failure's point is placed:
Nelson-Aalen by default, or median ranks (Benard), Kaplan-Meier and others.
**Regression** is which way the line is fitted: probability on time (the
default), or time on probability, as most desktop Weibull tools do. Median
ranks with time on probability gives the numbers those tools give. The result
names the choices, and Download as Python repeats them. Only a
maximum-likelihood fit gives confidence bounds on the B-lives, so an MPP fit
shows its values without them, and says why.

A fit by any method other than maximum likelihood (MPP, MPS, MSE, MOM) labels
its fit statistics with the method, as **AIC (MPS)**, under **Fit statistics**.
They compare only with fits by the same method on the same data, never with a
maximum-likelihood fit's AIC. **Best fit** with a fit method chosen ranks every
distribution by that method, and **Would another distribution fit better?** on
Diagnostics compares with fits by the same method as the model.

For the sample bearing model, 30 failures fit a Weibull with shape **β = 2.50**
(90% 1.96–3.17) and scale **η = 1,440 hours**. For a Weibull fit, **β is the
number worth understanding**:

- **β < 1** — failures are *decreasing* over time. Infant mortality: bad
  installs, manufacturing defects, teething problems. Replacing on a schedule
  makes things *worse*, because new units are the risky ones.
- **β ≈ 1** — a constant failure rate. Failures are random, age tells you
  nothing, and scheduled replacement buys you nothing either.
- **β > 1** — wear-out. Risk rises with age, and preventive replacement starts
  to make sense.

**η, the scale**, says how long lives are: it is the *characteristic life*, the
age by which about 63% of units have failed, whatever β is. Double η and every
life doubles; the shape stays the same. For the bearings, about 63% have failed
by 1,440 hours. **What do these mean?** beside the parameters says each
figure in a line, on a shared page too.

That single parameter, β, often changes the maintenance decision more than anything
else on the page. Read it with its interval: the bearings' whole 90% interval
(1.96–3.17) sits above 1, so the data support a failure rate that rises with
age. An interval that includes 1 means a constant failure rate fits the data
too.

The **Calculator** tab lets you ask the model direct questions: reliability (or
any other function) at a given time, or, with **Time at reliability**, the time
by which a given fraction will have failed — the B-lives, with **B1**, **B5**,
**B10** and **B50** one click each. **At a time** starts at the middle failure
time in the data. A time can carry its unit: *1 year* on a model in hours is
8,766 hours (a year is 365.25 days, running all the time). Every answer comes
with its confidence bound. A saved model opens on what you last asked it, in the
same browser.

For a unit that is still running, type its age in **Age now**: the box below
it, **At age**, becomes **Further time**, and the answer is the chance it survives that much
longer, with its bound. The ages it covers sit beside the answer, so a bearing
that has run 1,000 hours, asked about another 500, shows *ages 1,000 → 1,500
hours*; if you typed the end age as the further time by mistake, the window
shows it straight away. The answer reads like *at least … (90% one-sided)*: a 90% one-sided lower bound,
as every reliability gets. The chance of failing, the hazard and the cumulative
hazard get their bounds the same way. **Remaining life** answers the other
question about that unit: how much longer, on average, it will last (its mean
remaining life), with its 90% one-sided lower bound. Where the
answer is infinite (a fit with a limited failure population, where some units
never fail) or unknown (a non-parametric estimate stops at the last
observation), the Calculator says so rather than show a number.

An answer outside the data carries a note. Ask about a time before the first
failure in the data, or past the oldest age seen, and the Calculator says so,
for example *30,000 hours is past the oldest age in the data (12,400 hours)*.
The answer then comes from the fitted curve's shape alone, not from failures
seen there: treat it as a rough guide, and quote it with that caveat. The
[B-lives and confidence bounds](/guides/b-lives-and-confidence-bounds) guide
reads them in detail.

![The model calculator, reading reliability off the fitted curve](/guides/img/fit-03-calculator.png)

### Stress-strength: a strength against the load it sees

When a model isn't a life but a **strength** (ropes pulled until they break, in
kN), the Calculator's **Stress-strength** card sets it against the **stress**
the part sees: pick the loads as a second saved model (fit logged peak loads
the same way, as a distribution of values), or type its parameters. If the open
model is the load, switch **This model is the** to **Stress** and pick the
strength. **Loads in a row** asks about a part that must survive many loads
(its strength stays the same; each load is drawn afresh).

The answer is two figures: **Survives one load** 99.99491% (at least 99.9695%, 90%
one-sided) and **Fails within one load** 0.00509%, about 1 in 19,700 loads. That
is the whole-distribution answer, not a safety factor of the means. The bound is a 90% one-sided lower bound on the chance of surviving (an
upper bound on failing), from both fits' parameter uncertainty; a model typed
in has none, and the card says so. Both models must be in the **same unit**:
the card shows each model's unit and refuses two different ones. **Download as
Python** gives a RePyability script that prints the same numbers.

#### A strength that changes with age

When coupons pulled over the years show the strength falling (corrosion, wear),
set **Strength** to **Changes with age**. A table takes the strength's model at
each age: with the open model as the **Stress**, pick the **Strength
distribution** and type each age's parameters (Normal 24.0 / 1.7 kN new,
21.5 / 1.8 at 4 years, 18.0 / 2.1 at 8); with the open model as the
**Strength**, its own row is the first age and you type the later ones and pick
the stress. **Add an age** adds a row; set the **Age unit** (years by default).
Between two ages each parameter runs on a straight line; nothing is assumed
before the first age or after the last.

The card gives **Fails at age** each age (0.00770% new, 0.0814% at 4 years,
1.76% at 8 against the peak loads above) and **Age at a 1% chance of
failing**, 7.18 years: set **Find the age at a chance of failing of** to the
chance you want. If the chance isn't reached by the last age, the card says
**Not reached by** that age. Each figure is the chance that a part of that age
fails at one load (or the loads in a row), not the chance it lasts from new to
that age. There is no bound here: each age's parameter uncertainty isn't
carried between ages. **Download as Python** repeats the figures.

## No data yet: a model from the data library

The reliability data library's handbooks are under **Libraries**
([open it](/libraries)), marked **Built-in**. They hold published failure data, each record
cited: industry-average failure rates and probabilities on demand (NRC/INL
2020, from U.S. nuclear plants) and handbook base rates for electronic parts.
Open a source to filter its records by equipment type, failure mode and kind,
and a record to see its distribution written out and plotted.

A record's **Use as a model…** saves it as an exponential model, cited on the
model. First it asks for the record's **covariates**: what it needs before it
gives a rate. A pipe's rate is per foot, so it asks for the pipe's length; a
rate per hour of running can be moved to calendar hours with the hours a year
it runs; a probability per demand becomes a rate with the demands a year; a
handbook part needs its environment (and takes its quality grade). Left blank,
a covariate takes its default; one with no default is needed, never guessed.
The model keeps the source's gamma on the rate: the rate varies from plant to
plant, and times to failure are exponential at a given rate. So the model's
Model characteristics and Calculator show each value with its 5–95% range
across plants (the spread between plants, not a fit's confidence bound), and
an RBD's band draws the block's rate from it.
**Use as a prior…** fits one of your datasets with the record as the prior,
under the same covariates: on an exponential the record's gamma is the prior
exactly; on a Weibull or lognormal it becomes a prior on the mean life, with
the shape between bounds you give. A handbook rate is a single value with no
spread, so it can't be a prior.

**Components.** The NRC/INL source's page has **By component**: an equipment
type in one of the report's groups, such as a motor-driven pump that's
normally on standby, with its failure modes together (fails to start on each
demand, fails to run in the first hour and after it, leaks every calendar
hour). Give the demands, running hours and calendar hours of the period you
have in mind and the component page says the chance it fails over it, each
mode's share, and the constant rate an RBD block would use.

## Harsher or milder conditions: adjust a model

A model fitted on one fleet, or taken from a handbook, may be for conditions milder or harsher
than yours: a pump run hotter, a dustier site. **Adjust for conditions…**, in a saved model's
**⋯** menu, makes a copy for those conditions; the original stays as it is.

Say how in one of three ways:

- **Hazard ratio**: 1.5 means 1.5 times the hazard at every age (harsher), 0.8 milder.
- **How long it lasts**: 0.67 is about 2/3 as long, 5 is 5 times as long. Every life and its
  bounds move by that factor.
- **Temperature**: the test's temperature and the one in use, with the rate doubling every
  10 °C unless you change it. [Shelf life from an accelerated ageing
  test](/guides/shelf-life-from-accelerated-ageing) works one through.

Before you save, it shows the B10 life and mean life now and adjusted. A Weibull with η 1,000 h
and β 2 has a B10 of 325 h; at 1.5 times the hazard its B10 is 265 h
(1,000 × (−ln 0.9 ÷ 1.5)^½), 18% sooner. It assumes the conditions multiply the hazard by the
same factor at every age, so the shape stays the same.

The adjusted model is saved as "<name> (×1.5 hazard)" or "<name> (life ×8)", says which model it
came from, the factor and where you said it comes from, and goes anywhere a model goes: an RBD
block, a position, a forecast, Optimise, a mission. A fitted model keeps its fit, so its B-lives
and its mean life keep their 90% one-sided lower bounds, with the factor held fixed as a known
number. To refit an adjusted model,
refit the original and adjust it again.

## Build your own library

A model you fit is in no library until you put it there. Open a saved model
and choose **Add to library…** from its ⋯ menu (or, in the Explorer's
**Models** tab, **Life model › Add to library…** for a position's life model).
The library keeps a copy as it is now; a later refit doesn't change it. You can
share a library with other workspaces or publish it: the
[Build and share a library](/guides/build-and-share-a-library) guide covers
it all.

## Take the numbers to a spreadsheet

Every table and curve on the model page downloads as a CSV file, at full precision rather than the
rounded figures on screen, with the units and the bounds' confidence in the column names:

- **CSV** beside the Calculator chart's PNG and SVG buttons: the curve it draws, with time, reliability,
  probability of failure, hazard rate, cumulative hazard and density, plus the bound you chose.
- **CSV** in the heading of the **Parameters** card and the **B-lives** card (on **Model characteristics**).

A dataset's own rows download from **⋯ → Download CSV** on its page, exactly as saved.

## Run it yourself in Python

**Download as Python**, first in the model page's **⋯** menu, gives a script that refits the model with
SurPyval on your own computer. It holds the data the model was fitted to, makes the same fit the app made
(the same method, censoring, options and units) and prints the numbers on the page: the parameters with
their 90% intervals, and the B-lives and mean life with their 90% lower bounds. The first lines of the script
say which SurPyval version to install. It's free for everyone who can open the model, including from a
public link.

## Where to go next

Name the model in the "This fit isn't saved yet" bar above the result and
press **Save this model** (**Save this model and its data** for a file you
uploaded). A fit marked **No finite maximum** can't be saved: one of its
parameters (often the offset, on a 3-parameter fit) runs to the edge of its
allowed range, so there is no finite estimate and the answer line shows no
figures. Fit it by maximum product of spacings (MPS) or without the offset,
then save that. A saved model then becomes available everywhere else: as a block in a
[reliability block diagram](/guides/build-an-rbd), as the input to an
[optimal replacement interval](/guides/optimal-replacement-interval), as the
basis of a [fleet failure forecast](/guides/forecast-fleet-failures-and-spares),
and as the evidence for a
[requirement or a demonstration test](/guides/check-a-requirement-and-plan-a-test).

For the theory behind the fit — how censoring is handled in the likelihood, what
the parameters mean, and how to read the plots — see the Learn article on
[Weibull analysis](/learn/weibull-analysis).

The fitting is done by [SurPyval](https://github.com/derrynknife/SurPyval), an
open-source Python library; its
[parametric modelling docs](https://surpyval.readthedocs.io/en/latest/Parametric%20SurPyval%20Modelling.html) show
the same fit in code.
