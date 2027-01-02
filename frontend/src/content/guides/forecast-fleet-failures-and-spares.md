---
title: "Forecast fleet failures and spares"
task: "How many failures will my fleet see next year, and how many spares should I hold?"
category: "Maintenance strategy"
prerequisites: "A fitted non-repairable model of the part, and each item's current age or use."
related_href: "/forecasts"
related_label: "Open failure forecasts"
order: 22
---

A non-repairable model tells you about one part. A fleet is many of them, each at a
different age, each running at its own pace. The question a planner actually
has is about all of them together: *how many will fail in the next twelve
months?* That number sizes the spares order, the maintenance budget and the
crew roster.

A **failure forecast** answers it from your fitted model and each item's
current use. Because it knows every item's age, it gets the timing right: old
items near wear-out fail soon, new ones later, and the replacements fitted along
the way can fail again inside the horizon.

## Read a forecast

Open **Forecasts** and the sample, **Delivery trucks — bearing
forecast**: eight trucks' wheel bearings, against the sample *Bearing life —
Weibull* model. The line under the title says what it assumes: **500 hours of
use a month per item · 12 months · failed items replaced**.

The answer comes first: **Expected failures, next 12 months** is **≈ 40.4**,
including replacements failing again.

![The sample fleet forecast: about 40 failures in 12 months, with the likely range and the monthly profile](/guides/img/fleet-01-forecast.png)

Two more tiles sit beside it:

- **Likely range (90% two-sided)** — **34–46**. In nine years out of ten the count falls
  in this range; in one year in twenty it's above 46. The range puts together
  each item's own chances of failing once, twice or not at all, so it includes
  the chance in *which* items fail and when. For a model fitted to data it also allows for the fit's own
  uncertainty: its parameters are drawn from their covariance, so a fit from
  few failures gives a wider range. A model typed in as parameters has no
  covariance, and its range is chance alone.
- **Average a month** — **≈ 3.36**.

The chart shows the expected failures in each month. Month 1 is high (about
6.5) because the oldest bearings, at 5,200 and 4,100 hours, are already past the
bearings' characteristic life of 1,440 hours and due to fail almost at once;
after that the fleet settles to about 3 a month as replacements cycle through.
Past 36 months the chart is drawn by year, so the bars can be read.
Open **Month by month** under the chart for the same figures as a table: each
month's dates, its expected failures, its likely range and the running total. A
shared link shows the table too.

**Items** lists each truck's expected failures over the horizon with its
current use. Each item's figures are exact, given the model: its chance of
failing at least once, and the expected failures of the item and its
replacements over its use in the horizon, with planned replacement and a later
start too. With more distinct ages than can be worked out one by one, they're
simulated, and a line under the table says so with the number of runs; an item's
expected failures are never shown below its **P(failure)**. Where the items are exact, so are the fleet's total and its
years, with their likely ranges and cost, and a year reads the same on its own as inside a longer forecast. Over many
months, each month's share of its year and its range are simulated. Truck 01, the oldest, expects 5.24 failures; Truck 08, at 350
hours, 4.56. With 500 hours a month and a 1,440-hour characteristic life every
item is nearly certain to fail at least once, and the page says so instead of
showing a column of 100%s.

## From failures to spares

The forecast is a spares figure as it stands, because with **failed items
replaced** every failure uses a spare and each replacement can fail again:

- To cover the **expected** demand, stock about **40** bearings for the year.
- To cover demand in nineteen years out of twenty, stock to the **top of the
  likely range**: **46**.
- For a monthly reorder, the profile shows the first month needs more than the
  rest — about 7, then about 3 a month.

Whether to stock to the expectation or the top of the range is a cost
decision: the price of a stock-out (a truck off the road) against the cost of
holding six more bearings.

### How many to hold on the shelf

A year's demand isn't the same as the stock to keep. What you need on the shelf
is enough to cover the time it takes a new part to arrive. The **Spares: how
many to hold** card under the chart works that out on a forecast of your own. Use it
for a fleet of individual items with known ages and a life model, with a lead
time. For a stream of replacements counted as one process, such as a fleet's
replacements against fleet hours, use **Stock to hold** in the Calculator of a
[repairable model](/guides/recurrent-events) instead:

- **Lead time** — how long a reorder takes to arrive, in the forecast's periods.
  It's the one field you must fill in. The line under the fields reads it back
  in days, weeks or months, so 0.1 years can be checked against "5 weeks".
- **Service level** — the chance of getting through the lead time without
  running out. **95%** is the default.
- **Review every** — leave it at 0 to reorder as each part is used; set it if
  you only order once a month or a quarter.
- **Parts per failure**, **In stock now** and **Cost each** — optional. With
  the stock you hold now, the card says the chance it runs out and how many to
  order.
- **Repairable: failed ones are repaired and come back** — for rotable parts,
  with the **Repair turnaround** in place of the lead time. The answer is then
  the **Pool** to own, and **Sent for repair over the forecast** counts the
  parts that come out, not parts to buy.

Press **Save & forecast**. For the delivery trucks with a two-month lead time,
the tiles read **Hold: 11** (the stock that covers the 2-month lead time at a
95% service level), the **Expected use** over the lead time and **Reorder at: one for
one** (replace each as it's used). With 5 in stock now, another
tile, **Runs out with 5**, gives the chance of running out (close to 100%) and how
many to order (6). The figures come from simulating the fleet, so they count
replacements that fail again. When items wearing out need more stock in a later
period, the Hold tile's hint says so ("rising to 3 from quarter 2"), and **Stock to hold by month** (or
quarter) lists the periods it changes, with every one a press away. **Export spares plan (CSV)**
downloads the plan, every period with when to reorder.

### Spares for the year: what to order and buy

With **In stock now** filled in, the card also answers for the whole forecast,
which is what a budget needs:

- **Needed over the forecast**: about how many parts the items will use, with
  the likely range (90% two-sided: the 5th to the 95th percentile). Stock is held from now, so
  under a forecast that starts later it counts the same number of months from today, and says so:
  its figure isn't the headline's. With a replacement age set (see
  *Run to failure, or replace at an age?* below), it splits them into failures
  and planned replacements.
- **Order now**: the stock to hold less what's in stock now.
- **Buy over the forecast**: the expected use rounded up, plus the stock to
  hold, less what's in stock now. The high case puts the top of the range
  (the 95th percentile) in place of the expected use, and is never less than
  the base case.

For example, six dishwashers 1,100 days old (Weibull 1,900 days, shape 2.4), a
10-day lead time and 1 in stock: about 1.4 needed over 12 months (0–3 · 90% two-sided),
hold 0, order none now and buy 1 over the year (high case 2). Reliafy gives
the quantities. Turn them into money with your own prices: the CSV columns are
plain numbers, ready for a spreadsheet.

**Export CSV** downloads the forecast in one of two forms. **For a spreadsheet**
gives tables under plain headings with their units, named **Month by month**,
**Whole horizon**, **Year by year** and **Items**: the ones to copy into a budget
sheet. **For a script** gives each item's expected failures and chance of failing,
the fleet's expectation and its range, and each month's expectation and range with
its first and last day, under short names a purchasing system can read, then the
same tables. The end of the file says what it is: the forecast's name, its model, its start
date, horizon and period, how failures were counted, and when it was exported.

## Build your own forecast

1. On **Forecasts**, press **New forecast**. Give it a name,
   say **What happens when one fails** — **Replaced or swapped** (another one
   goes in, new or from a repair pool: a life, regression or ALT model) or
   **Repaired in place** (the same one runs on: a repairable model) — and choose
   the **Life model to forecast with**. With a regression
   or ALT model each item is forecast at its own conditions or stress. If you
   already know the life (a handbook value, a supplier's figure), press **Enter
   its shape and scale**, and the form opens again with that model chosen.
2. Add the units in service, each with its **Current use** (its age in the
   model's time unit), as it is today: a forecast that starts later carries it on
   to its start date at the item's usage rate. An item can have its **Own rate** if it runs harder or
   lighter than the rest, and **Units**: how many identical units the row stands
   for (a batch of 830 drives all 12 months old is one row with 830 units). A
   forecast holds 500 rows and 20,000 units. Three ways save typing them one by
   one:
   - **Use the … still-running units from this model's data** — the units the
     model's data records as still running, each at the age it had reached (for a
     repairable model, each system at the end of its record). One click. Every
     unit is taken: a row of the data with a count (say 450 units still running
     at 6 months) becomes one item for 450 **Units**, and when there are more
     ages than a forecast's 500 rows, units of close ages share a row at their
     average age, and the preview says so. They are the units the model was fitted to:
     when its life came from another fleet's records, add your own instead.
   - **Paste from Excel** — copy the rows (a name and an age; a header row is
     optional) and paste them in. Columns are matched by their headers, and you
     can change each one: name, current use, the date it went into service or
     was last replaced (turned into an age at the usage rate; a date after today is
     left out, as a forecast counts every item from its first day), its own rate, **Units (count)** for a
     batch (a column headed Units, Qty or Count is matched to it), and for a
     regression model its covariates. A column with no place, such as a site, is
     named under the list as not kept; **Add to the name** puts it after each
     item's name ("Van 14 · Leeds"), in the table and the CSV. Paste more than 500 rows and only the first
     500 are read, with a note saying so straight away: give each batch one row
     and its units instead of a row per unit. Ages in hours, days, weeks or years are converted
     to the model's unit when that is a time too. A preview says how many items
     were read and why any row was skipped, before you **Add** them or
     **Replace** the list.
   - **Upload file** — the same from a CSV or Excel file. A column of dates or of
     years on their own (an install year, 1994) goes in as **In service since, or last replaced**: each
     item's age is worked out from it, a year counting from its middle, 1 July.

   To change many items at once, tick them (or tick the header to select all)
   and set their current use or own rate, or remove them.
3. Set the **Usage per month** for the fleet, the **Horizon** (12, a whole
   number of periods: for 18 weeks, set the Period to weeks) and the
   **Period** (months, weeks, years…, or a unit of use such as shifts; a date or a
   number isn't taken). A model in days, weeks, months or years starts with the
   usage filled in: a month of life passes each month. Changing the period converts what you
   typed: 730 hours a month becomes 2,190 hours a quarter, a 12-month horizon
   becomes 4 quarters, and the items' own rates, the lead time and the review
   interval follow, so the forecast covers the same time at the same use.
   **Starts** is the day the horizon begins: today unless you pick a later
   day. For a calendar-year budget, set it to 1 January and the horizon to 12
   months; for a financial year, to its first day (1 July, say, or 1 April). The items keep running, failing and being replaced from today until
   then; only failures from the start day are counted, and the answer says
   "Expected failures, 12 months from 1 Jan 2027". The chart's months, the
   strategy card's years ("2029", or "2029–30" for a financial year from April) and
   its first-quarter parts are named by their dates from the start. The spares answer (**Hold**) is the stock
   to hold now, counted from today, and says so when the start is later.
   Once a saved **Starts** day has passed, the forecast starts today and says
   so. The items' current use is taken as at that day (or the day it was last
   changed, when later), so it's carried forward to today at each item's usage
   rate: **Current use** says "as at 1 Nov 2026" and each row its use today.
4. Press **Save & forecast**.

![A new forecast: name, equipment type and the model it runs on](/guides/img/fleet-02-new.png)

When the model a saved forecast runs on has changed since the forecast was
last opened or saved (refitted, or its parameters edited), the forecast says
"Model changed since 29 Nov 2026", with the model's parameters then and now
and the last figure beside today's. **Fleet forecasts** lists each forecast
with the figure it was last worked out to and when; one changed since (its
items, settings or model) reads **Open it to work it out**.

Under **What's counted**:

- **Counting method** — **Failures with replacement** (the default) for
  spares demand; **First failures only** to ask *which items are at risk*. With
  first failures only, a **Most at risk** list ranks the items by their chance
  of failing within the horizon.
- **Warranty: time in service** and **Warranty: use** — failures after an
  item's warranty ends (whichever limit comes first) aren't counted. With
  failures with replacement, a replacement is covered for the rest of the
  original item's term. The limits are greyed, with the reason beside them, under
  planned replacement or a later **Starts** date.

With a warranty set, the figures say **returns** instead of failures, and a line
under them says how many units are already out of warranty and how many reach
the end of it during the forecast.

For a warranty accrual, choose **First failures only**, set the warranty and
take the units from the model's data: each return is counted once.

Under **Advanced**:

- **Usage rate** — **Manual** (the usage typed here) or **Estimated from API
  readings**: each item's rate learned from meter readings sent through the API,
  so the forecast follows how the fleet is actually being used.

The model can be one life distribution or **two groups** (a two-mode mixture,
for data with an S-bend on its probability plot). A model fitted by failure
mode has no single life to age each item along, so it isn't in the list, and
the form says so. When a tenth or more of the expected first failures fall at
ages past the oldest unit in the model's data, the forecast says how many: past
there it rests on the fitted curve alone.

For **Repairable** equipment each failure is repaired and the item runs on, so
every repeat failure is counted from the item's age. Name an item as one of the
model's systems (the same id as in its data) and it uses that system's own
history: a bad actor that fails twice as often is forecast that way, and an
imperfect-repair model starts it from where its repairs left it. The likely range
allows for chance and for the model's own uncertainty. Covariate repairable
models can't drive a forecast yet.

## Run to failure, or replace at an age?

Under **Change settings › Maintenance strategy**, choose how the fleet is run:

- **Run to failure** — each item is replaced when it fails (the forecast above).
- **Replace at an age** — each item is also replaced when it reaches the age you
  give, in the model's unit, failed or not. Items already past that age are
  replaced in the first period: the catch-up. The strategy starts with the
  forecast. If it starts later than today, items run to failure until then, and
  those still running and past the age when it starts are replaced in its first
  period. One that fails before the start is replaced before the forecast, so
  the planned replacements can come to a little less than the number of items
  past the age.

Add the **Cost of a failure** (and, for planned replacement, the **Cost of a
planned replacement**) and press **Save & forecast**. A card under the answer
shows the failures, the planned replacements, the parts they need and what they
cost, for the whole horizon and **year by year**, each with its likely range. The
spares answer then counts planned replacements too, so it says how many parts the
strategy needs over the lead time, catch-up included.

To compare the two strategies for a budget, **Duplicate** the forecast (in its
**⋯** menu), change the copy, then on **Forecasts** tick both and press
**Compare**: the first year's failures and cost, then the whole horizon's, the
spares to hold and the cost a period sit side by side, for up to four forecasts.
Lead times and service levels compare the same way. **Export CSV** includes
every period and every year with their ranges. The replacement age itself comes
from [find the optimal replacement interval](/guides/optimal-replacement-interval).

When the life is refitted later, with six more months of removals say, choose
**Change model…** in the same menu and pick the new one: the items, usage and
spares settings stay, and the page says what the model was, what it is now and
the last figure. Only lives in the forecast's unit are offered. (Refitting the
same saved model needs nothing here: its forecasts follow it.)

Forecasts that count first failures only, or every failure of repairable
items, show their years too, and take a **Cost of a failure** under **Change
settings** for what failures cost each year.

## Get told when it changes

Once a forecast is saved, the **Alerts** card can email you when it crosses a
level you set: when the expected failures **rise above N**, **change by more
than P%**, or reach **X or more within Y months**. Alerts are checked each time
usage for the fleet arrives through the API, so they suit fleets whose meters
report in automatically.

## Where to go next

The forecast is only as good as the non-repairable model under it, so
[fit the model](/guides/fit-your-first-model) to your own failure data where you
can. If the part is replaced on a schedule rather than at failure, find the
[optimal replacement interval](/guides/optimal-replacement-interval) first: it
changes how many failures there are to forecast.
