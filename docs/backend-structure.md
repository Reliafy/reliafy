# Backend structure

How the backend is laid out, where new code goes, and the checks that keep it
that way. It is the backend's counterpart to [the design system](design-system/README.md):
read it before adding a module or a helper.

## The layout

| Where | What it holds |
|---|---|
| `backend/*.py` | Statistics modules (`alt.py`, `recurrent.py`, `joint.py`, `degradation.py`...) and small shared helpers (see "One home per job"). They know nothing about routes, MCP, Maintenance or the services (`structure_baseline.json` lists the imports that still break this). Entry points sit here too: `main.py`, `compute_app.py`. |
| `backend/fitting/` | Life-data fitting, a package. `from backend.fitting import ...` gives every name. |
| `backend/services/` | The logic behind the routes: stores, analyses, billing, access. |
| `backend/services/rbd_requests.py`, `mission_requests.py` | The RBD analyses and a mission's answers as both the app's routes and the MCP actions run them (`availability_payload`, `measures_payload`, `mission_answers_for`...): one function each, returning `(status, payload)`. |
| `backend/services/rbd_analysis/` | RBD analysis, a package of 18 modules. `from backend.services import rbd_analysis` gives every name. `common._package()` reads the limits that tests replace. |
| `backend/routers/` | HTTP routes, one module per area. Thin: check access, call a service, shape the answer. |
| `backend/routers/maintenance/` | The Maintenance routes, a package on one router. `_base.py` has the routers and dependencies. The other modules are slices, imported by `__init__.py` in a fixed order. |
| `backend/maintenance/` | Reliafy Maintenance: the event log, the graph projected from it, and its own MCP tools. |
| `backend/maintenance/runtime.py` | The process's graph store (`get_store()`), the photo and document stores and their helpers. Routes, MCP tools, jobs and scripts all take the store from here; tests set `runtime._store`. |
| `backend/maintenance/service.py` | Puts the domain together: builds `Maintenance` from the mixins and re-exports every shared name. |
| `backend/maintenance/ops/` | The methods of `Maintenance`, one mixin per area (`PositionOps`, `WorkOrderOps`...). |
| `backend/maintenance/core/` | What the mixins and projectors share: words, errors, limits, helpers. A limit tests replace is read as `_limits.NAME` where it's used, and replaced on `core/limits.py`. |
| `backend/maintenance/approvals/` | A team's approval rules and requests: its kinds of change, rules, projectors and methods in one package. A part that adds a kind registers it with `add_kind` and `on_approved`. `gate.py` is what every change goes through before it's written (`gate_ops.py`: its methods on `Maintenance`; `gather.py`: one save that's several requests; `files.py`: an import's file kept while it waits). A new route is on a router of `WriteRoute`s and a new action in its table, so both go through it; what's left to do is class them in `write_classes.py`. |
| `backend/maintenance/imports/` | Another system's sheets (`importer.py` reads the file): `kinds.py` says what each kind of sheet holds, one module puts each kind through (`history.py`, `orders.py` with `open_orders.py` for the ones still open, `parts.py`, `plan.py`), and `feed.py` is the history sent by a script. |
| `backend/maintenance/projectors/` | One module per area, and `registry.py` with `PROJECTORS` (event type → function). |
| `backend/mcp/` | The core MCP tools: the server (`server.py`, `http.py`), sign-in and plans (`auth.py`, `plans.py`), what actions share (`context.py`), the action registry (`registry.py`, `schemas.py`), and `tools.py` with `_A`, the one table of every action. |
| `backend/mcp/actions/` | The actions, one module per family (`fitting.py`, `fleets.py`, `rbd_build.py`...). |

### Old paths that still work

Some modules were one big file and are now a package or a set of modules. The
old path stayed as a way in that re-exports every name:

- `backend/mcp_server.py` → `backend/mcp/`
- `backend/maintenance/service.py` → `ops/`, `core/`, `projectors/`
- `backend/maintenance/position_models.py` → the `position_*.py` modules beside it
- `backend/fitting/__init__.py`, `backend/services/rbd_analysis/__init__.py`, `backend/routers/maintenance/__init__.py` → their own modules

Existing imports through these keep working. New code imports from the module
that holds the thing.

## Where a new thing goes

- **A maintenance method.** In the `ops/` mixin for its area. Start a new mixin
  if no area fits, and add it to the `Maintenance` class in `service.py`. Never
  put the method in `service.py` itself.
- **A projector.** A function in the `projectors/` module for its area, then
  one entry in `PROJECTORS` (`projectors/registry.py`). A new event type, never
  a change to an old one (see `CLAUDE.md`, "Maintenance: event-sourced").
- **A core MCP action.** A plain function in its family module under
  `backend/mcp/actions/`, then one line in `_A` (`backend/mcp/tools.py`). The
  server finds it through `_A`, so the tool works without anything else. The
  import list in `backend/mcp_server.py` is needed only when something reads
  the name from `backend.mcp_server`, as many existing tests do. New code and
  new tests import the action from its family module.
- **A route.** In the router module for its area, with the logic in a service.
  A Maintenance route goes in its slice of `routers/maintenance/`, beside its
  neighbours: where two paths match a request, the one declared first answers.
  `tests/test_maintenance_route_order.py` holds the order.
- **A statistics function.** In the statistics module for its model family
  under `backend/`, or in `backend/fitting/`. It takes data and returns numbers.
  It never imports `backend.maintenance`, the MCP layer or a router.
- **A helper two modules need.** Look in the table below first. If it is there,
  import it. If it is not, put it in the lowest module both can import, and add
  it to the table.

## One home per job

Each of these jobs has one definition. Import it; don't write it again. A
module may import a helper under its own short name
(`from backend.clock import utc_now as _now`), so its call sites and the tests
that replace that name stay as they are.

| Home | What it is for |
|---|---|
| `backend/numbers.py` `finite_or_none` | A value as a float, or `None` when it is not a finite number. |
| `backend/codes.py` | Tags and serials compared however they were typed: DP-1A, dp1a; 412, SN 00412 (`unit_key`, `typed_two_ways`). |
| `backend/clock.py` `utc_now` | The server's "now", as an aware UTC datetime. |
| `backend/hashing.py` `sha256_hex` | The stored form of a token or key. |
| `backend/levels.py` | The 90% rule: `LEVEL`, `ALPHA`, the quantiles `Z` (two-sided) and `Z_ONE` (one-sided), and the words results use. |
| `backend/units.py` | One spelling per time unit, and the tables `DAYS_PER`, `HOURS_PER`, `KM_PER`. |
| `backend/param_intervals.py` | Parameter intervals that stay inside the parameter's allowed range. |
| `backend/warn_capture.py` | Collecting or silencing library warnings for one piece of work. |
| `backend/errors.py` | What an error response may say (`client_message`). |
| `backend/structured_log.py` | The logs an install's owner can pass on: nothing in them is anyone's data. Pass a log call a literal message and its arguments apart (`test_structured_log.py` checks). |
| `backend/optional.py` | An `except Exception` that carries on: `left_out` when part of a result is missing, `noted` when it falls back to something else. One that logs nothing fails `test_no_silent_handlers.py`. |
| `backend/log_facts.py` | What a calculation or an import was like (`@log_facts.logged`): rough sizes and words from fixed lists. A new calculation's entry point gets one. |
| `backend/own_words.py` | As much of a message as is word for word in the app's code. |
| `backend/http_limits.py` | Request-size limits, and `read_upload` for an uploaded file's bytes. |
| `backend/fitting/` | `DISTRIBUTIONS`, `FitError`, `param_values`, `_json_safe`: the names other modules share. |
| `backend/services/access.py` | Who may read and write what: `AccessCtx`, `owner_in`, `list_query`, the write denials. |
| `backend/services/billing.py` | Plans and caps: `would_exceed_cap`, `cap_message`, what Pro unlocks. |
| `backend/services/save_requests.py` | What a route that saves something new does first: `creation_denied`, `resolve_dataset`. |
| `backend/services/renewal_counts.py` | How many times a part fails in a window from now, replaced each time (`count_pmf`), and a fleet's total (`together`): the exact count a stock level reads off. |
| `backend/services/time_zones.py` | A workspace's time zone and its "today". |
| `backend/services/excel.py` | Reading uploaded workbooks and CSV files as plain tables. A text cell in a file and back, the same as it was entered: `download_cell` (writing a CSV), `text_cells` (an openpyxl sheet), `entered_cell` (importing either). |
| `backend/services/table_files.py` | Writing large tables a row at a time: `XlsxWriter`, `write_csv`. |
| `backend/services/outbound.py` | Sending to an address someone typed in: `check`, `post`, and what counts as a public host (`public_ip`). |
| `backend/services/table_workbook.py` | Several tables the page already has, written as one Excel workbook. |
| `backend/services/text_tables.py` | A text table's first steps: `as_text` (bytes to text), `delimiter_of`. |
| `backend/maintenance/access.py` | Who may use Maintenance: `access_of(ctx)` (or a person and a workspace), and `active(db, org)` for work nobody asked for, as the daily run's. Every way in asks it. |
| `backend/maintenance/workspace_settings.py` | What a workspace chooses for all of Maintenance (work orders on or off). Ask `work_management_on(m)`, never without the workspace where there is one. |
| `backend/maintenance/people.py` | The people a workspace can name (`m.people`): a team's members, `person(name, uid)` for the way every record names one, and usual hourly rates. A rate is kept outside the log and given only to whoever runs the workspace (`runs`): a read that shows one asks here. |
| `backend/maintenance/core/` | Maintenance's own shared words, errors, limits and date and cost helpers. |

### Separate on purpose

These look alike but do different things. Leave them apart.

| What | Why |
|---|---|
| `_finite` / `_num` in `services/lifetimes.py`, `services/rbd_allocation.py`, `services/compare_groups.py`, `maintenance/progression.py` | They raise on `None` and text; `finite_or_none` returns `None`. |
| First-element versions (`services/rbd_block_inputs.py`, `services/rbd_capacity.py`) | They read the first value of an array. |
| `_now` in `maintenance/store.py`, `maintenance/mirror.py` and `compute_app.py`; `_utc_now` in `maintenance/core/helpers.py` | They return text (an ISO timestamp), not a datetime. |
| `library/convert.py` `HOURS_PER` | A year of 8,760 hours, as the data sources count it. `units.HOURS_PER` uses 8,766. |
| Unit tables with fewer keys or plural keys (`maintenance/loop.py`, `maintenance/core/limits.py`, `services/rcm_intervals.py`, `services/strategy_calendar.py`...) | Which units a table accepts is part of what its caller allows. |
| `services/datasets.py` `_csv_text`; `services/warranty_table.py` `_delimiter` | `_csv_text` accepts any bytes-like value, where `as_text` takes bytes. `_delimiter` carries its own refusal and message. |
| `maintenance/hierarchy.py` `_separator` | Its own rule for a hierarchy sheet. |
| The inline creation checks in `routers/joint.py`, `routers/rbds.py`, `routers/fault_trees.py`, `routers/libraries.py` | Other checks sit between the steps, or the answer has another shape. |
| The live-model stores in `alt.py`, `recurrent.py`, `degradation.py` | Each keeps its own models. |
| The `run_*` blocks in `services/rbd_jobs.py` | Each queues or reuses a different job. |
| Display formatters (`_pct`, `fmt_num`, `num`, `_sig3`, plurals) and rounding to significant figures | Each screen's wording and rounding is its own. |
| `_aware` / `_iso`, the two `read_upload` functions, library ownership guards, the routers' `delete_model` handlers | Different inputs, limits or answers. |
| The `1.645` in `gof_test.py`; every `norm.ppf(...)` taken from a level the caller chose | Not the fixed 90% quantile. |
| Functions and code text that "Download as Python" copies into a script (`services/*_export.py`, the `export_source()` functions) | The script must run on its own, so it carries its own helpers. |

## What the checks enforce

`backend/tests/test_structure.py` and `backend/tests/test_lint.py` run with the
suite.

- **No source file is longer than 1,500 lines** (backend and client Python,
  frontend `.js`, `.jsx`, `.css`; not tests).
- **The baseline.** `backend/tests/structure_baseline.json` lists the files that
  were already longer, each with the most lines it may have. A listed file may
  shrink, never grow. Lower its number when it shrinks. Remove the entry at
  1,500 or under. A stale entry fails the test. Don't add entries: split the
  file.
- **Imports go one way.**
  - Only the routers, `main.py`, `compute_app.py` and the scripts import
    `backend.routers`.
  - `backend/services/` never imports the MCP layer.
  - The modules directly under `backend/`, and `backend/fitting/` and
    `backend/stats/`, never import `backend.maintenance` or the MCP layer.
  - The statistics modules (those same modules, less the entry points and the
    shared plumbing: `db.py`, `extensions.py`, `http_limits.py`,
    `local_accounts.py`) never import `backend.services`. A helper both sides
    need lives beside the statistics (as `backend/method_labels.py` does).
  - `backend/services/` never imports `backend.maintenance`. Maintenance may
    use services; not the reverse.
  - In `backend/maintenance/`, only the MCP tool modules import the MCP layer.
  - Nothing but tests imports `backend.tests`.
  - The imports that broke a rule when the check was added are listed under
    `imports` in the baseline. Remove a pair when its import goes.
- **Ruff** (`ruff.toml`, pyflakes rules): no unused imports or variables, no
  undefined names.
- **Mypy** runs on the modules in `MYPY_MODULES` (`test_lint.py`). Add a new
  shared module, or a module split out of a larger one, once it passes as it
  stands. Don't bend code to get it on the list.

## Splitting or moving code safely

A move changes no number, route, schema or message. These are the things that
break quietly:

- **Keep the old path.** The old module re-exports every name it had, private
  ones too. Other modules, tests and extensions import through it.
- **Names that tests replace.** A test may replace a name on the old module
  (`monkeypatch.setattr(service, "MAX_ITEMS", 3)`). Moved code looks names up
  in its new module, so the replacement would stop reaching it. Point the
  test at the home module instead, and read the name there when it's used
  (`_limits.MAX_ITEMS` in Maintenance, `_auth._caller(...)` in the MCP layer).
  Some code still reads through the old module (`_package()` in `rbd_analysis`
  and the Maintenance routes, a local `_sv()` in some maintenance modules).
  Find them first: search the tests for `setattr(` on the module.
- **One object.** A registry, cache, lock, router or server is defined once and
  imported everywhere else. Never copy one.
- **Route order.** Routes answer in the order declared. Keep it.
- **Registration order.** `PROJECTORS`, `_A` and the MCP tools come out in the
  same order as before.
- **`from __future__ import annotations` must match.** It changes how FastAPI,
  pydantic and the MCP server read a function's annotations. A moved function
  keeps the setting its old file had. No module in `backend/mcp/` uses it.
- **Scripts users download.** Code that "Download as Python" copies into a
  script stays self-contained.

### Proving it

- **A pure move:** compare the compiled code of every function before and
  after, statement for statement. Nothing may differ except a function that now
  reads a replaced name through the old module.
- **A shared helper replacing copies:** show each copy is the same function.
  Either its syntax tree equals the shared one after renaming the function, its
  parameters and its locals, or the old body and the shared one give the same
  result, or the same exception, on every edge input (`None`, `""`, text,
  bools, huge ints, NaN, infinities, NumPy scalars and arrays, `Decimal`). If
  one input differs, the copy stays, and goes in "Separate on purpose".
- **The surface:** compare the routes in order, the OpenAPI document, MCP
  `tools/list`, every action schema and the server instructions, before and
  after. They must be identical.
- **Tests:** the tests for every module touched, plus the checks above.
