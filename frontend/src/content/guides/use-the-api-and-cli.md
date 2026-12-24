---
title: "Use Reliafy from scripts: the API and the command line"
task: "How do I fit models, run analyses and push data from a script, a notebook or a nightly job?"
category: "API and automation"
prerequisites: "A Pro plan (for an API token), and Python 3.8 or later for the command line and the Python client."
related_href: "/settings?tab=api"
related_label: "Create an API token"
order: 42
---

Everything you can ask Reliafy's Claude connector to do, you can also do from a
script. The same tools (fit a model, analyse a diagram, plan a test, work out a
replacement interval) answer over plain HTTPS, from the `reliafy` command line,
and from Python. Use them when a job should run without anyone clicking: a fit
that refreshes every week, meter readings pushed every night, results pulled
into a notebook or a report.

This guide walks through the common jobs, start to finish. The
[API reference](/api-docs) has every detail; each step below links to the page
that covers it.

## 1. Create a token

A script signs in with a personal API token. Open **Settings →**
[API access](/settings?tab=api), give the token a name you'll recognise later
("Nightly meter export"), and choose what it can do:

- **Read** (ticked to start with): reads and calculations, the tools that
  change nothing (`get`, `list`, `analyse`, including a fit that saves nothing).
- **Write**: anything that saves, changes, shares or deletes (`change`):
  uploading a dataset, fitting and saving a model. A script that uploads data
  and fits saved models needs **Read** and **Write**.
- **Push data**: the ingest routes: meter readings, measurements, and new rows
  for a dataset already in Reliafy, whose models are then refitted. A token that
  only pushes data can never read your analyses, which makes it the safe choice
  for a job on a shared server.

A script that does all three (uploads a file, fits a model, adds next month's
rows) needs all three. What a token can do can't be changed later; make another
and revoke the first.

Press **Create token** and copy it: it starts `rlf_` and is shown only once.
Revoke it on the same page at any time. Scopes, limits and error codes are on
[Tokens and errors](/api-docs/authentication).

## 2. Install the command line and sign in

The command line and the Python client come in one package, with no other
dependencies:

```bash
pip install reliafy-client
reliafy login        # paste the token when asked
reliafy whoami       # your account and plan
```

`reliafy login` saves the token in a file only you can read, so later commands
and scripts need nothing more. On a server, set `RELIAFY_TOKEN` instead. (If
another program called `reliafy` is already on your path, the same command is
installed as `reliafy-client`.)

## 3. Fit a model from a CSV

Take a CSV of failure times with a censoring column, `hours,censored`, where 0
means the unit failed and 1 means it was still running:

```bash
reliafy fit bearings.csv --dist weibull --unit hours --save "Bearing life"
```

```
Fitting 10 rows: times from 'hours', censoring from 'censored' (0 = failed, 1 = still running).
saved: true
model_id: …
url: https://reliafy.com/models/m/…
…
alpha  996.3
beta   3.82
```

The model is saved in your workspace, with its data, exactly as if you'd fitted
it in the app: open the `url` to see the probability plot. Leave out `--save` to
fit without saving, and `--dist` to let Reliafy pick the best distribution.

Two things the command never guesses:

- **Which column is the flag.** A column called `censored` (or `c`) is read as
  0 = failed, 1 = still running. Anything else, such as `status`, needs
  `--censor-column status`.
- **Which way round it is.** If your flag uses 1 for failed, add `--c-invert`
  rather than editing the file.

To keep the file as a dataset, with how its columns are read, use `reliafy
upload`:

```
reliafy upload bearings.csv --name "Bearings" --x-col hours --c-col censored --unit hours
```

The answer names every row of the time column a fit can't take as it is, in
`problem_rows` (row, column, value, and whether it's blank, not a number or
below 0), with `problem_note` saying what to do. A fit of that dataset is
refused naming the same rows, so a nightly script can log them.

For a repairable model, name the column that says which machine each failure
belongs to, and the one with the end of each machine's record:

```
reliafy upload failures.csv --x-col hours --i-col truck --tr-col record_end --unit hours
```

A handful of lives needs no file: type them in SurPyval's notation, the same
text the app's **Type it in** reads (`1000+` is still running at 1000, `[400,
450]` failed some time in that window):

```
reliafy upload --notation "120, 310, [400, 450], 1000+" --name "Seals" --unit hours
```

It's saved as the CSV the same data would be, with its reading, and the
answer's `read_as` says what was read (*4 units: 2 failed, 1 in a window
400–450, 1 still running at 1,000*). Over MCP and REST it's `change
dataset_upload` with `notation`.

A warranty table (one row per shipment: its label, the units shipped, then its
returns in each period, the app's **Warranty table**) goes in with `--layout
warranty`, or `--layout warranty_age` when the columns are periods in service:

```
reliafy upload returns.csv --layout warranty --name "Returns" --unit months
```

It's saved as Non-repairable life data (returns interval censored in their
period, units still in service right censored at their age), and `read_as`
says what was read. Over MCP and REST it's `change dataset_upload` with
`layout`.

Columns you don't name are guessed, and the answer's `reading` says how
(`source: guessed`): check it, and change it with
`reliafy change dataset_update`. Every model built from the dataset, in the app or with
`dataset_id` and no columns over the API, reads it that way.

Every other tool works the same way: `reliafy tools` lists them, and
`reliafy <tool> <action> --help` shows one action's arguments. More on the
[command line](/api-docs/cli) page.

## 4. The same from Python

The package you installed is also a Python client. `Client()` picks up the
token `reliafy login` saved:

```python
from reliafy import Client

rf = Client()
times = [412, 587, 655, 731, 790, 868, 944, 1010, 1105, 1190]
flags = [0, 0, 1, 0, 0, 1, 0, 0, 1, 0]      # 0 = failed, 1 = still running

result = rf.fit(times, distribution="weibull", censored=flags, unit="Hours",
                save_as="Bearing life")
print(result["url"])
```

Failures found at inspections go in as two columns, the last time each unit was
seen working and the time it was found failed. This uploads such a file, fits
it, and next month adds the new rows; the saved model is refitted in place, so
its address and everything that uses it stay the same:

```python
data = rf.upload_dataset("valves.csv", name="Valves", unit="hours",
                         xl_col="last_seen_working_h", xr_col="found_failed_h")
model = rf.fit(dataset_id=data["id"], distribution="weibull", save_as="Valve life")
print(rf.reliability(model["model_id"], [1000]))

rf.push_lives(data["id"], file="next_month.csv")    # needs Push data on the token
```

A blank in the second column means still working when last seen.

`rf.call(tool, action, ...)` reaches every tool, with the same arguments the
command line takes:

```python
rf.call("analyse", "optimal_replacement", distribution_id="weibull",
        params=[{"name": "alpha", "value": 996}, {"name": "beta", "value": 3.8}],
        planned_cost=1000, unplanned_cost=8000)
```

Two actions save what the app saves. `optimal_replacement_save` keeps an
optimal-replacement analysis under Strategy, as **Save analysis** does (the
server works the results out again from the inputs), and
`model_fit_degradation` fits readings that drift to a failure level and saves
the degradation model (Pro):

```python
rf.call("change", "optimal_replacement_save", name="Pump bearings", model_id="…",
        planned_cost=200, unplanned_cost=1500)
rf.call("change", "model_fit_degradation", name="Liner wear", dataset_id="…",
        unit_id_column="pump", age_column="hours", value_column="thickness_mm",
        threshold=10)
```

The answer to the degradation fit gives the path chosen (with the others ranked
by AICc), each unit's crossing time, and B1, B10 and B50 with their 90%
one-sided lower bounds. Add `dry_run=True` to see the fit without saving it.
From the command line it's the same action:

```bash
reliafy change model_fit_degradation --name "Liner wear" --dataset-id DATASET_ID \
    --unit-id-column pump --age-column hours --value-column thickness_mm --threshold 10
```

With Reliafy Maintenance, `rf.call("maintenance", "get.position", id=…)` reads a
product's or an asset's tasks with the labour, tools, spares and consumables
each one needs.
[Every task on a product, and what each needs](/api-docs/examples#needs) is a
short script that writes them one per row.

A refused call raises `reliafy.ReliafyError` with Reliafy's reason in plain
words. If you fit with [SurPyval](https://github.com/derrynknife/SurPyval) in
your own code, `reliafy.push(model, name=...)` saves that fit, data and all.
More on the [Python client](/api-docs/python) page, and complete scripts on
[Examples](/api-docs/examples).

## 5. Push fleet usage every night

A [fleet forecast](/guides/forecast-fleet-failures-and-spares) is only as good
as each item's current use. Rather than typing meter readings in, let your
maintenance system's nightly export send them. The CSV needs the item's name
(as it appears in the forecast) and its meter reading, and can say when it was
read:

```
name,current_use,read_at
Truck 01,5230,2026-10-21T22:00:00+10:00
Truck 02,4817,2026-10-21T22:00:00+10:00
```

Copy the fleet's ID from its page (**⋯ → Copy ID**), then send the file:

```bash
reliafy ingest usage meters.csv --fleet FLEET_ID
```

Reliafy updates each item, recomputes the forecast, estimates each item's usage
rate from the change since its last reading, and checks the fleet's alerts. A bad
row stops the whole file with a message, and nothing is changed.

To run it every night, add a line to the crontab of the user who ran
`reliafy login` (`crontab -e`). This one sends the export at 2:15 am:

```
15 2 * * * /usr/local/bin/reliafy ingest usage /data/exports/meters.csv --fleet FLEET_ID >> $HOME/reliafy-ingest.log 2>&1
```

Use the full path to `reliafy` (`which reliafy` shows it), because cron runs
with a short `PATH`. A token with only **Push data** is enough. Degradation
readings (`reliafy ingest measurements`) and new failures for a dataset
(`reliafy ingest lives`) work the same way; see
[Original routes and ingest](/api-docs/v1-routes).

## Files and photos

`reliafy upload` sends a CSV or Excel file as a dataset, or, with
`--measurements-for DATASET_ID`, as a dataset's measurements (readings on its
units: unit id, age, value, for a condition and life model). `reliafy import rbd`
brings in a diagram from BlockSim, Open-PSA, Galileo or RePyability JSON (add
`--as-fault-tree` to save an Open-PSA or Galileo file as fault trees, which keep
NOT gates), and
`reliafy import excel` reads an .xlsx workbook: a sheet as a dataset, or Reliafy's
RBD template as a diagram. The details are on [Files and photos](/api-docs/files); to import
from the app instead, see [import a diagram](/guides/import-a-diagram).

## Where to go next

- The [tools API](/api-docs/tools) lists every tool and action, live, with the
  OpenAPI spec for generating your own client.
- To have another system told when maintenance work changes, instead of asking,
  add a [webhook](/settings?tab=webhooks).
- To work through the same tools in conversation, connect
  [Claude (MCP)](/api-docs/mcp).
- To pass a model to a colleague rather than a script, see
  [share your work](/guides/share-your-work).
