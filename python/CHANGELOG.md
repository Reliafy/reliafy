# Changelog

## 0.12.9 (unreleased)

Needs a server on the same release.

- **History from another maintenance system, as it happens** (Reliafy Maintenance): `push_history` and `reliafy
  ingest history FILE` send items fitted, removed and failed to `POST /api/ingest/maintenance/history`, as rows, CSV
  or a JSON file. Every row needs its `external_id`, so a batch sent twice adds nothing the second time. `profile` (or
  `--profile`) names a mapping saved in the app, and `dry_run` (`--dry-run`) only says what would be made. A
  refused call's `ReliafyError` now has the server's whole answer in `body`, with `problems` row by row.
- **More kinds of sheet, and mappings kept by name** (Reliafy Maintenance, server change): `maintenance
  workspace.import_history` takes a file (`upload_id`), a `profile` (a saved mapping, or one in full) and, in `sheet`,
  `work_orders`, `parts` and `plan` beside `history`. `workspace.save_import_profile`, `workspace.remove_import_profile`
  and `list.import_profiles` keep the mappings. A date that could be two days (03/04/2021) is now refused unless the
  mapping or another date in the sheet says which way round it is.
- **Open work orders from another system** (Reliafy Maintenance, server change): sheet `work_orders` of `maintenance
  workspace.import_history` takes the ones still open as well as the closed ones, with `status`, `due`, `planned`, `priority`,
  `assignee`, `trade`, `task`, `notes` and `place`. Rows with no closing date used to be left out: they now come in as open
  work orders. The answer counts `closed_orders` and `open_orders`, those that took the number of one already open here
  (`matched`) and those closed since (`closed_here`); `left_out` counts the cancelled ones.

- **The replacement interval in use now** (server change): `analyse optimal_replacement`, `change
  optimal_replacement_save` and `POST /api/v1/strategy/optimal-replacement` take `current_interval` (in the
  model's unit) and answer `current`: its `cost_rate` and `above_minimum`, the share above the lowest cost rate
  (`minimum` says whether that is the optimum's or run to failure's), with `cost_per_year` when `use_per_year` is
  given. `reliafy.strategy.optimal_replacement(…, current_interval=…)` and `--current-interval` on the command
  line. Without it the answer is as before.

- **A constant rate from failures in a total running time** (server change): `change model_save` takes
  `failures` and `total_time` (and `stopped_at_failure`) in place of `params` for an exponential, and answers with
  the rate's exact 90% interval (chi-square). The model has bounds wherever it's used. `params` is now optional.

- **Networks: every point, or several, staying connected** (server change): a diagram's `network` takes
  `terminals`, `"all"` or a list of node ids, beside `source` and `target`: the chance that every one of them stays
  connected to the others. The answer names them in `terminals`. Each block in its `importance` also has
  `improvement` (how much the reliability would rise if it never failed) and `criticality`, and `cut_sets` lists the
  smallest groups of blocks whose failing together parts the points. A network built or edited without positions is
  laid out by what joins what.

- **An availability contract counted on output** (server change): when a diagram's blocks have capacities, a
  simulated `analyse rbd`'s `contract` has `output`: the chance a period delivers at least the target share of the
  demand (`of: "demand"`) or of the full output (`"full_output"`), with its 90% one-sided bound (`met`), the spread
  of the periods' shares (`share`) and the amount it's a share of (`against`). It is counted on the same simulated
  periods. `contract`'s own figures are unchanged and count hours with any output, as its `counts` now says.
  `analyse rbd_compare` (and `POST /api/rbds/compare`) gives `output` for such diagrams: each design's production
  availability in the long run and over the window, the average output it comes to, and the chance of falling below
  the contract's target with the difference's 90% interval.

- **Comparing groups of units that entered late** (server change): `analyse compare_groups` takes `trunc_left`
  (inline) or `trunc_left_column`, the age each unit was first watched at, and counts it only from then on. From a
  dataset, the count and entry-age columns its reading names are now used unless others are given (`""` for none), so
  the answer changes for a dataset that has them. Each group also has `rate`: its failures over the time watched,
  with exact 90% bounds.

- **A finished demonstration test read back** (server change): `analyse plan_demonstration_test` and
  `POST /api/v1/strategy/demonstration-test` take `finished: true` with the units tested (or `test_time`, the total
  test time, for an MTBF test) and the failures seen. The answer has `demonstrated_reliability` or
  `demonstrated_mtbf` at the confidence, `best_estimate` and, with a target, `confidence_in_target` and `met`.
  A missed target also has `more_needed`: the extra units (or test time) and the total that would show it with no more
  failures.
  `reliafy.strategy.demonstration_test(…, finished=True, test_time=…)` in the client.
  A plan for a test longer than the mission also has `at_other_shapes`: what it shows, and what it would need, if
  the shape is a quarter lower or higher than assumed.

- **Past failure reports in the history import** (server change, operators): `maintenance
  workspace.import_history` takes `sheet: "failure_reports"`, one row per report with its dates, investigation,
  up to five corrective actions, verification and closure (a dry run by default; with any error nothing is
  written). `maintenance list.failure_reports` takes `format: "sheet"` and writes the same rows. On the command
  line: `reliafy maintenance workspace.import_history --sheet failure_reports --rows @reports.json`.

- **Fault trees whose dynamic gates share basic events** (server change): `analyse fault_tree` (and
  `reliafy analyse fault_tree`) simulates a tree whose PAND, SPARE or SEQ gates share basic events with the rest
  of it, for Pro: `method: "simulation"`, `top_event_range` (90% two-sided) and `simulation` (`seed`, `samples`,
  `batches`). A new optional `seed` repeats a run. Without Pro the answer is `available: false`,
  `code: "pro_required"`; before, every plan was refused. Exact trees stay free.

- **Design changes reaching built items** (server change, operators): `maintenance products.changes`, `products.apply`
  (a dry run by default), `products.undo`, `products.revise` and `products.follow_design`, over REST and as CLI
  commands. They answer over MCP too, but aren't in the maintenance tool's listing (its action list is at its cap):
  guide topic products names them.

- **SurPyval 0.31 and RePyability 0.21** (server change): the app runs the latest packages; Download as Python
  scripts ask for `surpyval>=0.31` and RePyability at tag v0.21. Intentional number changes:
  - a model adjusted by a hazard ratio now has a 90% one-sided lower bound on its mean life (SurPyval's, the
    ratio held fixed), where it had none and a note said so;
  - a cold standby pair on a wear-out life gets its exact long-run availability, mean up and down times and
    failure frequency (RePyability 0.21), where only the simulation gave them; over a period it is still
    simulated.
  A phased mission whose two-clock part changes its usage rate by phase (SYS-MIS-06) already gave the
  combined-clock answer, 0.5918, in the app; RePyability 0.21's own switch now agrees with it (0.20 gave 0.6204).
- **SurPyval 0.32** (server change): the app runs SurPyval 0.32 with RePyability 0.21 (which targets 0.31),
  and Download as Python scripts ask for `surpyval>=0.32`. Intentional number changes:
  - a mixture-cure regression whose share that can ever fail reaches its limit with every covariate at 0 shows
    no bounds anywhere, with a `bounds_note` saying why (SurPyval 0.32 refuses those Wald bounds); before, a
    row whose own share was clear of the limit could show SurPyval's bounds;
  - a gamma or Wiener wear process's 90% band keeps its digits where the chance of having reached the limit is
    tiny (SurPyval 0.32), so the app no longer replaces it with the curve there; it moves by under 1e-6 and the
    B-lives are unchanged.
- **SurPyval 0.34** (server change): the app runs SurPyval 0.34 with RePyability 0.21, and Download as Python
  scripts ask for `surpyval>=0.34`. Intentional number changes:
  - with interval- or left-censored rows, the Turnbull estimate no longer has the bands that cover the whole curve at once
    (Nair, Hall-Wellner), which don't hold for it. The bounds at each time stay;
  - a Cox or proportional-odds model's hazard and density are 0 after the last failure in the data, where they used
    to hold the last step's value.
- **SurPyval 0.35** (server change): the app runs SurPyval 0.35 with RePyability 0.21, and Download as Python
  scripts ask for `surpyval>=0.35`. Intentional number changes:
  - an Exponentiated Weibull whose fit is a local maximum (`maximum: "local maximum"`: a curve that it only
    approaches fits better) says so in `warnings`, and Best fit lists it under `left_out` instead of ranking it. Its
    numbers are the ones it gave before;
  - an additive hazards fit (`_ah`) can say `"local maximum"` too. That is usual for the model, and its estimates
    stand;
  - on rows only seen if they ended by a time (`tr`), a fit whose best estimate runs off to the edge says
    `"no finite maximum"` where some said `"verified"`. Where that is every distribution, Best fit is refused with
    what to do about it.
- **SurPyval 0.36 and RePyability 0.23** (server change): the app runs the latest packages, and Download as Python
  scripts ask for them. Intentional number changes:
  - data with no finite best fit (`"no finite maximum"`) are now mostly refused, with the reason and what to do, where
    they gave numbers with a warning. Examples: a share that never fails when every unit failed, or Crow-AMSAA when
    every event is at the end of the record. Some data once refused are now fitted, such as one failure among units
    still running;
  - `maximum` has a new value, `"not proven"`: nothing is wrong with the fit, but the check can't prove that no better
    one exists. It carries no warning;
  - Royston-Parmar B-lives and mean life have bounds, so a requirement can be checked against one;
  - additive hazards estimates move a little, and exponential cure models have much wider intervals on effects the
    data can't pin down;
  - expected events are worked out for more imperfect-repair models, in place of a simulated estimate;
  - standby blocks that needed a simulation (warm or hot spares with two or more running, different cold spares with
    three or more) are worked out, on every plan. Only a block with many units that differ still needs one;
  - a block whose repairs don't renew it has exact long-run availability, failure frequency and costs, and more
    repairable diagrams have exact figures over a period;
  - an annual shut's replacement threshold is found itself, not rounded to a grid (87.96 days, not 88.375, in one
    case, at the same cost).
- **Next failure under Jelinski-Moranda** (server change): `analyse next_failure` (and the REST route) on a
  Jelinski-Moranda model answered with an error; it now gives the closed form from the faults left: exponential at
  the rate now, with 90% one-sided bounds from the fit's likelihood-ratio bounds. After the last fault (none left)
  `mean_finite` is false, the mean `null`, `prob_no_further_failure` 1 and no quantile is reached. The age must be
  on or after the last failure found.
- **Mean time to the next failure where failures level off** (server change, intentional number change):
  `analyse next_failure` (and the Calculator's Next failure card) under Goel-Okumoto, Yamada delayed S,
  inflection S, or Cox-Lewis with beta below 0, has a chance of no further failure, so the mean time to the next
  failure is infinite. It is now `null` with `mean_finite: false`, and `prob_no_further_failure` (with its 90%
  one-sided lower bound, `prob_no_further_failure_lower`) is given; before, a numerical integral gave a finite
  wrong number (Goel-Okumoto a = 30, b = 0.01 at age 400: 36.1, with a 58% chance of no further failure).
  A quantile past that chance has `reached: false` and no time, and its lower bound counts draws that never
  reach it. Other models' numbers are unchanged; every minimal-repair quantile row now has `reached`.
- **A 401 says where it went**: "Reliafy returned 401" now names the server and where the token came from
  (`--token`, `RELIAFY_TOKEN` or the config file's path), and says when a saved token was saved for another
  server. The token itself is never printed.
- **`looks` described as analyses** (server change): `analyse plan_comparison`'s `looks` is the number of
  analyses, including the final one (two looks part-way and the final one is 3), not "interim looks".
- **Download as Python for correlated lives** (server change): a copula model's script fits each life and the
  copula with SurPyval; the joint answers also give `all_fail` (every life failed by its time) with
  `all_fail_upper` (90% one-sided) and `all_fail_independent`.
- **A changed model, said** (server change): `analyse fleet_forecast` (as saved) gives `forecast.model_changed`
  ({since, was, now, last}) when the fleet's model changed since the app last worked the forecast out; a saved
  start date that has passed carries the items' use to today (`forecast.use_as_at`, each item's `use_now`).
- **Packages in search** (server change): `list search` takes kind `package` (Reliafy Maintenance users).
- **`reliafy fit` names bad rows**: a local CSV with blank or text ("n/a") cells in the time, status or count
  column is refused naming every such row, as the server does, instead of crashing; a wholly blank row is
  skipped, and a time column with a few bad cells is still found.
- **`analyse reliability_at` always gives bounds** (server change): with no `confidence`, the app's rule, a 90%
  one-sided lower bound on reliability (`reliability_lower`) and upper on failure probability, with the 90%
  two-sided intervals, as the page shows.
- **Survival copulas** (server change): correlated lives take `copula` `gumbel_survival`, `clayton_survival`
  and `joe_survival` (the families turned 180 degrees: early failures together for Gumbel and Joe), and `best`
  fits them too.
- **Fit statistics by method** (server change): a fit by MPS, MPP, MSE or MOM labels its log-likelihood, AIC
  and BIC with the method and says in `gof_note` they don't compare with maximum-likelihood fits; Best fit with
  a method ranks every candidate by that method.

- **Bad rows named** (server change): `change dataset_upload` returns `problem_rows` (every row of the time
  column a fit can't take: row, column, value, and blank / not a number / below 0) and `problem_note`, and a fit
  of that dataset is refused naming them all instead of "Variable 'x' cannot contain NaN values".
- **Planned vs unplanned downtime** (server change): `analyse rbd` on a diagram with scheduled replacements or
  proof tests returns `downtime_split` (each part's unavailability, share and hours a year, and the method), as
  the page's Details show.
- **Unequal groups in a comparison plan** (server change): `analyse plan_comparison` takes `allocation_ratio`
  (new units per old, default 1) for a log-rank plan, fixed or group-sequential.
- **Count blocks in repairable diagrams export** (server change): `rbd_export_python` draws a repairable
  diagram's n-identical blocks out as the analysis does, so the script runs; `structure_summary` no longer calls
  a series-parallel diagram whose ends are named `in` / `out` "Not series-parallel".
- **`reliafy import rbd --as-fault-tree`**: saves each top event of an Open-PSA or Galileo file as a fault tree
  (keeping NOT and dynamic gates) instead of an RBD; the server's "uses NOT logic" refusal now names it.
- **Status words read at fit time** (server change): a status column of words with no `c_meanings` ("failed",
  "in service", "running", "suspended", "removed") is read the way the dataset page reads it; a word it can't
  read is refused by name, with how to map it, instead of "Variable 'c' cannot contain NaN values".
- **Delete a fleet** (server change): `change fleet_delete` (`fleet_id`) deletes one of your own fleets and its
  alert rules, as the app's Delete does. `fleet_create` and `fleet_update` now also return `fleet_id` at the top
  level (as `model_save` returns `model_id`); the nested `fleet` object is unchanged.
- **`model_save` params as a plain object** (server change): `params` takes `{"alpha": 5000, "beta": 2}` as well
  as `[{"name": "alpha", "value": 5000}, …]`.
- **Split datasets keep their name** (server change): `change dataset_upload` with `dataset_col` names each part
  "<name> – <value>" (was the value alone, "A", "B"), so the name given isn't lost.
- **A bare `status` column reads 0 = failed** (server change): a 0/1 column named just "status" doesn't say which
  way round it is, so it's read Reliafy's way (0 = failed, 1 = still running) unless `c_invert` says otherwise;
  "failed", "event" and headers such as "status (1 = failed)" still read 1 = failed.
- **Networks take junctions** (server change): in a network diagram a junction (a 1-of-n gate) is a point where
  lines meet, which never fails; a vote needing two or more is still refused, named as the user sees it.
- **Acceleration factors in an accelerated test plan** (server change): `analyse plan_accelerated_test` gives each
  row's `acceleration_factor` (life at the use stress over life at that stress), and a test with too few stresses
  is refused naming the model picked ("The Arrhenius model has 2 parameters…").
- **Correlated lives and cure regression** (server change): `analyse fit` and `change model_fit` take
  `distribution` `correlated_lives` with `lives` (`[{column, censor_column?, distribution?}]`, two to six
  columns of one dataset) and `copula` (`best` by default): each life's distribution, the copula's parameters
  with 90% two-sided intervals, Kendall's tau and `joint_reliability` with 90% one-sided lower bounds; `list
  models` adds `correlated_lives_models`. The cure regressions `weibull_cure`, `lognormal_cure`,
  `loglogistic_cure`, `exponential_cure` and `gamma_cure` give a coefficient per covariate per `part`
  (`incidence`: odds ratio of ever failing; `life`: time ratio) and `cure.cured_at_defaults`.

- **A repairable block's unit now by its condition** (server change): `analyse rbd` (and `rbd_simulate`) on a
  repairable diagram takes `current_state {node: {joint: {saved_model_id, joint_unit}}}`, the unit in service now
  as one unit of a condition and life model; the block's own model is the life of the units that replace it.
  Repairable diagrams also take series / parallel (n identical) and subsystem blocks (`change rbd_edit`).
- **A 90% interval on a Strategy optimum** (server change): `analyse optimal_replacement` with a saved `model_id`
  adds `optimal_time_interval` (the best age's 90% two-sided interval from the fit's parameter uncertainty, an end
  possibly run to failure) and `optimal_time_interval_note`; `analyse failure_finding_interval` adds `interval_ci`
  and `interval_ci_note`. `optimal_time_range` and `interval_bound` stay, as the one-at-a-time sensitivity check.
- **One planned replacement**: `analyse next_replacement` takes `every`, `due_in` and `planned_cost` (a plan on
  fixed times) in place of `shuts`, with an optional `delay`: as planned, now, deferred or skipped, each option's
  expected cost, with `delay_effect` and `slack_effect`.
- **A warranty table as a dataset**: `change dataset_upload` takes `layout` (`warranty`: shipments by calendar
  return period, the staircase; `warranty_age`: by period in service) with `csv` or `upload_id` and `unit`: saved as
  Non-repairable life data (returns interval censored in their period, survivors right censored at their age);
  `read_as` and `shipments` say what was read. `reliafy upload FILE --layout warranty --unit months`.
- **A likelihood contour on asking**: `get model` takes `contour`: a two-parameter distribution adds its 90% joint
  likelihood-ratio region (the boundary's points, each parameter's least and greatest value in it, the method).
- **Group-sequential comparison plans** (server change): `analyse plan_comparison` (kind `logrank`, solve_for
  `sample_size`) takes `looks` (2-10 equally spaced interim looks), `boundary` (`obrien_fleming` or `pocock`
  spending) and `futility` (one-sided, non-binding): `group_sequential` gives each look's failures, z and
  hazard-ratio boundaries, nominal p and stopping chances, plus the most and the expected failures.
- **A budget on the forecast**: `analyse forecast` takes `budget`: `totals.cost.budget.chance_above`.
- **Software reliability and counts at inspections** (server change): `change model_fit_recurrent` takes the models
  `jelinski_moranda` and `littlewood_verrall` (one test campaign), `counts` (inline) or `count_column` (counts found
  at inspections, the times being the inspection times; minimal-repair models only), `release_costs` (the best
  release time with its 90% interval, `release`) and `prediction_check` (each software model's one-step predictions
  scored, `prediction_check`).
- **Repair again or replace, for a fleet**: `analyse repair_or_replace` (CLI `reliafy analyse repair_or_replace`)
  takes a joint frailty model as parameters (`recurrent_scale`, `recurrent_shape`, `write_off_scale`,
  `write_off_shape`, `frailty_variance`, `frailty_power`) and costs (`cost_repair`, `cost_replace`, `cost_failure`,
  `cost_write_off`): each rule's long-run cost rate (keep repairing, replace at the best age, replace at the best
  failure count) and the lowest. Numerical, free.
- **Downtime risk and availability contracts on a repairable diagram** (server change): `change rbd_edit`'s
  `set costs` takes `downtime_threshold` and `contract` (`target` %, `penalty_per_point`, `bonus_per_point`, `cap`,
  `period`); a simulated `analyse rbd` adds `downtime_risk` (the window's downtime and its cost: mean, median, 90%
  band, and the chance above the threshold with its 90% one-sided upper bound) and `contract` (the chance a period
  meets the target with its 90% one-sided lower bound, and the expected penalty and bonus per period).

- **The value of a maintenance task** (operators): `maintenance rcm.optimise` takes `value` (and `months`,
  default 12): what a replace task is worth against not doing it, per failure mode (expected failures with
  and without it, their cost, the task's own cost and the difference, not discounted), with a range across
  the model's 90% parameter bounds.
- **Layered visits** (operators): `maintenance get.package` takes `layers` (and `light_task_id`,
  `deep_task_id`): a task every visit and one every k-th, the cost a year now, the best interval and k, and
  running both to failure.
- **Seasons and excluded dates on a task** (operators): `maintenance tasks.update` takes `season` and
  `excluding`; next due and the forecasts skip the dates out of them.
- **An aged block's stress so far in a mission**: `analyse rbd_mission`'s `current_state` takes
  `stress_so_far` beside a block's `age` (`{temp_C: 75}`, keyed as a phase's `block_values`): the values it ran at
  before the mission, in place of the first phase's. `change rbd_mission`'s `setup` takes `stress_so_far` and
  `renew` (block ids that start new, a what-if) for a mission started as today. On a product design's mission,
  `analyse rbd_mission` with `answers` adds `built_items` (each built item's chance from its own ages, and all of
  them together). `analyse rbd` refuses `stress_so_far` over time (a phased mission only).
- **NOT and dynamic fault-tree gates**: `change fault_tree_save` takes gates `not`, `pand`, `spare` (with
  `dormancy`, 0 cold to 1 hot) and `seq`. `analyse fault_tree` adds `logic` (`coherent`, `non_coherent`,
  `dynamic`) and `method` (`exact`, `exact_bdd`, `integration`); with NOT gates the cut sets are prime implicants
  (`basis` `prime_implicants`, each row's `not_occurred`), with dynamic gates there are none (`basis` `none`).
  `change import_rbd` with `as_fault_tree` keeps a Galileo file's spare, PAND and SEQ gates.
- **Create and edit fleets**: `change fleet_create` (name, model_id, model_kind, settings, items) and
  `change fleet_update` (rename, merge settings, replace `items` or add `add_items`), also on REST
  (`POST /api/v1/change/fleet_create`, `/fleet_update`) and in the CLI. Pro, like every fleet action.
- **A fleet forecast's start date**: a fleet's `settings.start_date` (ISO; unset = today) starts the horizon on
  that day, for a calendar-year budget; `analyse fleet_forecast` takes `start_date` to try one without saving, and
  the forecast says its `start_date`.
- **A chance of surviving is quoted with a one-sided lower bound** (server change; the 90% rule):
  `analyse reliability_at` with `confidence` adds `reliability_lower` and `failure_upper` at each time (the
  one-sided bounds to quote) beside the two-sided `reliability_bounds` / `failure_bounds`; `analyse rbd`
  with `confidence` adds `lower_bound` to each `reliability_at` row (the diagram's results carry `band.sf_bound`);
  `analyse predict_joint` adds `survival_lower` (with `survival_lower_level`) beside the two-sided `survival_ci`.
- **Time to the first system failure of a repairable diagram**: `analyse rbd` takes `first_failure` (with
  `times`, `target_reliability`, `confidence`, `b_lives` and `current_state`, as for a non-repairable diagram):
  the reliability instead of the availability, repairs of redundant blocks before the first failure counted.
  `first_failure.method` says whether it's exact (`series`, `markov`) or `simulated` (Pro).
- **Alpha factors on common-cause groups**: `change rbd_edit` `add_ccf` takes `alpha` (alpha_1 … alpha_m, one per
  member, adding up to 1) and `testing` (`staggered`, the default, or `non-staggered`) instead of `beta`.
- **Shocks on common-cause groups**: `add_ccf` also takes `shocks` (`{rate, p}`: outside events per unit of the
  diagram's time, each failing a member with chance `p`) on non-repairable diagrams.
- **Degrading blocks**: a block's `model` can be `{stages: [{capacity, model}, ...]}` (1 to 6 stages) on
  `change rbd_create` and `rbd_edit`.
- **Every block shape over the tools**: a block's `model` takes `kind` (`per_demand`, `wear`, `degrading`,
  `repairable`, `bound`) with each shape's fields (a one-shot's `reliability` and `demands`; a wear block's
  `process`, `alpha`/`beta` or `mu`/`sigma`, `threshold`, `y0`, `unit`, `level_unit`). Before, `kind` and those
  fields were dropped. A field the block doesn't take, or a shape missing what it needs, is now refused and named.
  `get kind rbd` reads a degrading block's stages back.
- **Shorter maintenance action names** (the operator-only `maintenance` tool, to keep its schema within its
  size limit): `positions.add_many` and `fitments.fit_empty` (were `add_several` and `fit_every_empty`, new in
  this release), `positions.in_service` and `items.in_service` (were `back_in_service`),
  `attachments.set_coords`, `clear_coords`, `update_doc` and `restore_doc` (were `set_coordinates`,
  `clear_coordinates`, `update_document`, `restore_document`), `parts.remove_listing` (was
  `remove_from_position`), `manufacturers.link_names` (was `link_by_name`), `reliability.class_costs`,
  `signals.storage_cap` and `workspace.time_zone` (were `set_class_costs`, `set_storage_cap`, `set_time_zone`). No aliases.
- **Building an item takes its date**: `maintenance products.build` takes `on` (or `date_unknown: true`) to build.
- **More kinds from parameters**: `reliafy change model_save` (`POST /api/v1/change/model_save`) also saves a life
  on two clocks (`weibull_two_clock` and the others, params plus `k`; `second_clock_unit`, `usage_rate`), a wear
  process (`gamma_process` or `wiener_process` with `threshold`, `y0`, `measurement_unit`) and a Crow-AMSAA or
  Duane model (`crow_amsaa`, `duane` with `horizon`), each working wherever its fitted twin does.
- **Blocks marked Working**: a diagram node's `state` (`working`: it never fails, needing no model, like the
  builder's "Never fails"; or `failed`) on `change rbd_create` and `change rbd_edit` `update_node` (`clear:
  ["state"]` unpins it); a mission phase's `guaranteed` is documented beside it, and a phase's `usage_rates`
  sets a two-clock block's starts per hour in that phase.
- **Stress-strength interference**: `reliafy analyse stress_strength --model-id STRENGTH --other-model-id STRESS`
  (`POST /api/v1/analyse/stress_strength`) gives the chance a part's strength beats the stress it sees, `R`, over
  `n_loads` loads in a row, with its 90% one-sided lower bound; `model_is: "stress"` swaps the roles, and
  `distribution` with `params` types the other side in. Both models must be in the same unit. `python: true` adds
  the script that reproduces it.
- **Wear blocks over the API**: an RBD block takes a saved wear process as `model: {wear_model_id}`, and
  `analyse rbd` / `analyse rbd_mission` take a block's measured wear as `current_state: {id: {level}}`.

## 0.12.8 (unreleased)

Needs a server on the same release.

- **Goodness-of-fit p-value on asking**: a plain fit's `gof_test` now carries the Anderson-Darling statistic only
  (`p_value` null, `p_available` true), so fits answer as fast as before. The p-value refits the model, so it comes
  from `reliafy analyse model_gof_test --model-id ID` (or `POST /api/v1/analyse/model_gof_test`) on a saved model:
  capped at about 10 seconds, with `n_boot` saying how many refits it used. Four-parameter Beta and Uniform fits get
  the statistic only.
- **Missions on a position** (Reliafy Maintenance): `maintenance models.link` with `mission` makes a mission on a
  position with an RBD of its own, as the Explorer's Missions tab does, and sets its phases in the same
  call: `clock` (operating, the default, with `label` e.g. "flight hours"; or calendar with `start`,
  `calendar` and `starting_state`), `length` and `length_unit`, and `phases` (`[{name, duration, ...}]`
  in the length's unit, adding up to it), all inside `mission`. It runs on `link_id` (a model row of the position, or a saved
  RBD at or below it; a repairable RBD is copied without its repairs, as in the app), `tree` true, or
  what the app would pick. A mission already there with the same `ref` (your own key) or, with no
  ref, the same name is changed instead, so a re-run never makes a second one. `maintenance
  get.position` with `missions` true lists a position's missions; their answers come from `analyse rbd_mission` with
  `answers` true. On the command line: `reliafy mission create --position … --name "10 flight-hour
  sortie" --length 10 --hours-called "flight hours" --phase Take-off:0.2 …`, `reliafy mission list
  --position …` and `reliafy mission get RBD_ID`; in Python `Client.save_mission`, `Client.missions`
  and `Client.mission_answers`.

## 0.12.7

Needs a server on the same release.

- **Operations** (Maintenance, operators): `maintenance get.operations` reads every position's duty in
  one call (`root` the asset opened, or `id` one position): its own operating plan or the one it takes
  from the nearest position above it (`duty.source` own / inherited / none, `duty.from`), what clearing
  its own would leave it on (`parent_duty`), other use (km or cycles a day), the shutdown and outage
  windows that take it off-line over the next year, its own and inherited, and its time zone.
  `reliafy maintenance get.operations --root …`. Duties are still set with `positions.update`
  (`operating_plan`, `end_operating_plan`).
- **Calendar schedules on tasks** (Reliafy Maintenance): a task's `rule` takes `{kind: 'shutdowns', every:
  12, unit: 'months'}`, done at the first planned shutdown of its position that long after it was last
  done; a monthly rule every 2, 3, 4 or 6 months with an `anchor` falls in the same months each year (1
  March and 1 September), and `day: 31` is the month's last day. `maintenance rcm.optimise` with `use`
  and `as_rule` keeps a task's calendar rule at the step nearest the answer.
- **Type a few lives in**: `change dataset_upload` takes `notation`, small data typed as text in
  SurPyval's notation, instead of `csv` or `upload_id`: `120, 310, [400, 450], 1000+` (plain numbers
  failed, `1000+` still running at 1000, `[a, b]` failed in that window, `<50` failed before 50,
  `3*200` three alike, `| (tl, tr]` the window an entry was observed in), or one `P1: 120, 310, 1000+`
  history per line for repairable data. `unit` is needed. It's saved as the CSV of the same data
  (columns `x` or `xl`/`xr`, `c`, `n`, `tl`, `tr`, `i`) with its reading, and `read_as` says what was
  read. `reliafy upload --notation "120, 310, 1000+" --name Seals --unit hours`, and
  `Client.upload_notation(text, name=…, unit=…)`. The REST twin (`POST /api/v1/change/dataset_upload`)
  takes it too.
- **Adjust a model for conditions**: `change model_adjust` makes a new model from a non-repairable one
  with a known hazard ratio (`hazard_ratio`: 1.5 is 1.5 times the hazard at every age, the same shape),
  or the ratio that makes a Weibull or exponential last `life_scale` times as long. It records the
  original, which is unchanged, and gives the B10 and mean life before and after; `save=false` only
  previews. `reliafy change model_adjust --model-id … --hazard-ratio 1.5`.
- `maintenance position_models.link` takes `hazard_ratio` with `library_record_id` (or `bind` with every
  covariate fixed): the record adjusted for the conditions at that position.

## 0.12.6 (unreleased)

Needs a server on the same release.

- **What a failure costs**: `maintenance failure_modes.update` takes `failure_cost`, `downtime_hours`
  and `downtime_rate` (`clear` unsets them), and `maintenance reliability.set_class_costs` takes
  `downtime_hours` and `downtime_rate`: each figure is the failure mode's own, else its class's.
  `reliafy maintenance failure_modes.update --failure-mode-id … --failure-cost 900 --downtime-hours 4`.
- **A visit's cost**: `maintenance packages.update` and `maintenance tasks.update` (a task in no package)
  take `visit_cost`, each visit's call-out and setup besides its tasks (-1 clears it); the forecast adds
  `visits` and `visits_cost` to its planned cost, tasks due at the same time on one position being one visit.
  A degradation model linked to a failure mode counts its limit crossings as that mode's failures.
- **Renamed before release**: `maintenance rcm.optimise_task` is `maintenance rcm.optimise`.
- **The forecast's cost split**: `maintenance get.forecast` rows and totals carry `labour_cost`,
  `materials_cost`, `other_planned_cost`, `unplanned_cost`, `downtime_hours`, `downtime_cost` and
  `total_cost`, with `cost_basis`, and `prompts` lists what to enter (failure modes with no failure
  cost, checks with no P-F interval, tasks with no modelled effect).

## 0.12.5 (unreleased)

Needs a server on the same release.

- **Optimise a task**: `maintenance rcm.optimise` works out how often to do a maintenance task
  from the life model of each failure mode it prevents, as the app's Optimise… does: the
  cost-optimal replacement age with its range across the model's 90% parameter bounds, half the
  P-F interval, or the failure-finding interval for a target. `model_type` + `model_id`,
  `planned_cost`, `unplanned_cost`, `pf_interval`, `pf_unit`, `act_time` and
  `target_unavailability` change what it starts from; `use=true` sets the task's interval, saves
  the calculation as the mode's evidence and adds a line to its notes. The REST twin
  (`POST /api/v1/maintenance/rcm.optimise`) and the CLI (`reliafy maintenance rcm.optimise`)
  take it too.
- **Availability at a time**: `analyse rbd` on a repairable diagram takes `times` (the same
  argument as for a non-repairable one): `exact.at_times` gives, for each time, the availability
  at that moment, the average availability from 0 to it, and the expected failures and downtime by
  it, all exact. `t_max` is still the horizon ("out to"). `reliafy tools` and the REST route take
  `times` too.

## 0.12.4 (unreleased)

Needs a server on the same release.

- **End of record**: `change dataset_upload` and `change dataset_update` take `record_end`
  (`reliafy upload --record-end 216000`).
- **One stream of events**: the same two take `one_stream`
  (`reliafy upload --one-stream`): a log with no item column, every row one stream of events (one
  system), saved as a Repairable dataset.

## 0.12.3 (unreleased)

Needs a server on the same release.

- **Degradation models**: `change model_fit_degradation` fits readings that drift to a failure
  threshold and saves the model, as the app's Degradation fit does: `name`, `dataset_id`,
  `unit_id_column`, `age_column`, `value_column` and `threshold`, with optional `path` (`best` by
  AICc, or one by name), `distribution`, `population_method`, `unit`, `measurement_unit`;
  `dry_run=true` fits and reports without saving. The answer gives the path chosen, each unit's
  crossing time and B1/B10/B50 with their 90% one-sided lower bounds. Fitting, so Pro.
  `list models` takes `model_type` `degradation`, and `get model` reads one.
- **RCM worksheets and task plans from CSV**: `change import_rcm` adds an RCM / FMEA worksheet or
  a task plan (one row per failure mode) to a maintenance position's RCM from CSV text (`csv`) or
  an uploaded CSV or .xlsx (`upload_id`), with `mapping`, `sheet`, `header_row` and `dry_run` as
  `change import_excel` target `rcm` takes them. `reliafy import rcm FILE --position ID
  [--dry-run]` and `Client.import_rcm` send a file.
- **Saved replacement analyses**: `change optimal_replacement_save` saves an optimal-replacement
  analysis (Strategy > Replacement's Save analysis) from `name`, `planned_cost`, `unplanned_cost`
  and `model_id` or `distribution_id` + `params` (optional `unit`, `use_per_year`, `units`,
  `position_id`). Its results are worked out afresh on the server, as in the app. Every plan.
- The REST twins (`POST /api/v1/change/model_fit_degradation`, `/change/import_rcm`,
  `/change/optimal_replacement_save`) and the CLI (`reliafy change …`) take them too.

## 0.12.2

Needs a server on the same release.

- **One search for everything**: `list search` (`q`, optional `kinds` and `limit`) finds what you can
  open by name, tag, serial or part number, small typos tolerated: data, models, diagrams, fault
  trees, saved analyses, reports, libraries and their records, and for Reliafy Maintenance users
  the assets, positions, items, parts, products and work orders. Grouped by kind, best match first,
  each with a context line and its address in the app. The REST twin (`POST /api/v1/list/search`)
  and the CLI (`reliafy list search --q …`) take it too.
- **What a condition and life model's risk follows**: `analyse fit_joint` and
  `change model_fit_joint` take `link`: `value` (the reading's level, the default), `slope` (how
  fast it is moving, whatever its level) or `value_slope` (both). A rate-of-change link needs a
  linear, exponential or quadratic path. The answer gives `link`, and a `slope_effect` hazard ratio
  per 1 reading unit per time unit. The REST twins and the CLI take it too.
- **Accumulated exposure**: `link` also takes `cumulative`: the risk follows the reading's total so
  far (the area under its path since new), with a `cumulative_effect` hazard ratio per 1 reading
  unit × time unit. `exposure_above` (with `cumulative` only) counts the exposure above a level
  instead of from 0; the answer gives it back.
- **Overhaul and replace**: `analyse optimal_overhaul_replace` finds "overhaul every X, replace
  after N overhauls" for a repairable unit, from a saved minimal-repair recurrent model
  (`model_id`) or `form` + `params`, with `cost_repair`, `cost_overhaul`, `cost_replace` and
  `overhaul_restores` (% of its age an overhaul takes off); optional downtimes (hours) with
  `downtime_cost`, and `max_overhauls`. It returns the best plan, run to failure, overhaul only and
  replace only beside it, and the best X for each N. Exact, so free. The REST twin
  (`POST /api/v1/analyse/optimal_overhaul_replace`) and the CLI take it too.
- **Missions with true standby**: missions are worked out by RePyability's
  `PhasedMission.from_diagram`. A block on `standby` in a phase is idle until the phase needs it,
  then runs; `MissionPhase` gains `start_probability` (`{block: 0–1}`, the chance a standby block
  starts when called on) and `models` (`{block: {distribution_id, params}}`, a life model for the
  phase, its age carried in and out) in `change rbd_mission`, `rbd_create` and `rbd_edit`. Results
  with standby are lower than before (the old stand-in stopped the spare's clock); missions without
  standby give the same numbers. `analyse rbd_mission` gives each phase's `drivers`; a mission with
  standby blocks whose lives have no constant rate is simulated (seeded), which needs Pro
  (`code: pro_required` otherwise). The REST twins and the CLI take the same.
- **Two clocks (hours and starts, flight hours and landings, hours and cycles)**: `analyse fit` and
  `change model_fit` take `second_clock` (inline, one per time) or `second_clock_column` with
  `distribution` `weibull_two_clock`, `lognormal_two_clock` or `exponential_two_clock`: a life
  worn by two measures of use. `second_clock_unit` names the second clock's unit (plural:
  `cycles`, `landings`, `starts`; default from the column's name) and every answer uses it.
  The answer says what one unit of the second clock is worth on the first (`k`, with its 90%
  interval and a test that it matters) and the life at the fleet's low, typical and high rates.
  `analyse reliability_at` takes `usage_rate` (the second clock per unit of the first: starts per
  hour, landings per flight hour) for such a model: R(t) with a 90% lower bound, the B-lives and
  `as_distribution`. An RBD block's model takes `usage_rate` beside `saved_model_id`.
  `change dataset_upload` and `dataset_update` take `x2_col` and `x2_unit` for the dataset's
  reading. Free (a numerical fit). The REST twins and the CLI take the same.
- **RBD tasks in running hours**: a repairable block's `preventive` and `inspection` (proof test)
  take `basis`, `calendar` (the default) or `operating`: the task's times (interval, opportunity,
  offset, full_test) are then the block's running hours, put onto the calendar through its `duty`.
  `analyse rbd_optimise_intervals` and `rbd_sensitivity` answer in the task's own unit (each row's
  `basis` / `unit_words`, a lever's `running`). `preventive.operating_interval` still works and
  reads as `interval` with `basis: operating`. The REST twins and the CLI take it too.

## 0.12.1

Needs a server on the same release.

- **Named missions from now**: `analyse rbd_mission` takes `current_state` (`{node: {failed: true} |
  {age}}`, as `analyse rbd`), so a mission flies from the blocks' ages now instead of from new: each
  aged block starts at its age and keeps it through standby phases, a failed block stays failed, and
  the notes say "As of now". The REST twin and the CLI take it too.
- **Class lives by use**: `maintenance get.class_life_data` and `reliability.fit_class_model` take
  `unit`, days (the default) or a counter's unit such as `hours`, for lives counted from the
  positions' counters (their own, or the nearest above). A failure between two readings is
  interval censored; lives the readings can't bound are listed in `excluded` with why. The
  class's model keeps its unit (a refit without `unit` keeps it), and its proposals are for tasks
  by that use. `get.plan_economics` for such a model costs per unit of use and turns it into a
  year through each position's operating plan or counter rate (`use_per_year`, `not_costed`);
  its `unit` now also takes the model's unit of use.

## 0.12.0

Needs a server on the same release.

- **Repairable models as RBD blocks**: in `change rbd_create` and `rbd_edit`, a repairable
  diagram's block takes `model.repairable_model_id` (a saved repairable model) or
  `model.repairable_form` + `params`, with `replacement` (`rule` age / repairs / none). A rule is
  required unless the model never wears out; `guide rbds` explains.
- **Covariate schedules, wider**: `covariate_schedules` on a repairable diagram's block (a saved
  regression model) now follow the plant's clock in the availability simulation (Pro) instead of
  being refused; a mission phase's `values` / `block_values` take a schedule over the phase
  (`{expression}` with `t` from the phase's start, or `{table, period}`).
- **Standby as plants run it**: a standby block in `change rbd_create` / `rbd_edit` takes how many
  run at once, warm spares ageing while they wait, `startProb` (the chance a spare starts) and
  `standbyModel` (spares on their own model). Cases with no exact answer are refused unless the
  block is marked to be simulated (Pro).
- **`maintenance positions.copy`** puts the copy beside the original (inside the same parent
  position) when no `parent_id` is given, instead of at the top level; `move_to_top_level` true
  puts it at the top.

## 0.11.0

Needs a server on the same release.

- **`analyse schedule`**: a how-often rule's dates (`rule`, `start`, `end`), or an operating
  plan's hours by day, week or month (`plan`, `reading`, `read_at`, `period`), with the moment a
  meter reaches a reading (`due_at`) and the stop after it. Saves nothing: check a rule or a plan
  before saving it.
- **`maintenance get.forecast`** (Reliafy Maintenance): a position and everything inside it, from
  today: tasks on dates, work, expected failures and their cost per month, quarter or year
  (`period`, `periods`), with a 90% range and what each number rests on (`root`: the asset opened).
- Tasks by use in operating hours fall due through the position's operating plan where it has one
  (`limits[].due_moment`, `stop_after`, `basis`); `get operating_plan` adds `against_actual`, and
  a plan takes `utilisation`.

## 0.10.0 (14 Nov 2026)

Needs a server on the same release.

- **How often** patterns on maintenance tasks: `maintenance tasks.create` and
  `tasks.update` take `rule` (a weekday of the month, or a named month each
  year, e.g. the first Tuesday of November), and task reads return `rule` and
  `rule_text`.
- **Operating plans** on positions: `maintenance get.operating_plan` reads a
  position's plan (its own or the one it inherits); `positions.update` takes
  `operating_plan` and `end_operating_plan`.

## 0.9.0 (13 Nov 2026)

Needs a server on the same release.

- **No ready-made product**: `maintenance products.add_sample` (and its
  `make_own`) is gone, with the shared survey quadcopter samples it stood on
  (its datasets, models, analyses, fault tree and predictions). Copies already
  in a workspace stay, as your own products.

## 0.8.0 (13 Nov 2026)

Needs a server on the same release.

- **Libraries of datasets and models**, shareable and public: `change
  library_add` (`library_id`, `dataset_id` or `model_id`, `model_collection`)
  replaces `library_add_model`, and `change library_remove` (`entry_id`)
  replaces `library_remove_record`. New `change library_use` copies an entry
  into your workspace. `change library_update` also sets `visibility`
  (`private`, `workspaces`, `public`) with `workspaces`, `licence`, `source`,
  `citation` and `rights_confirmed`. `list kind libraries` lists every library
  you can see (`scope`), and `get kind library` takes `entry_id`.
- **Upload into a library**: `change dataset_upload` (and `reliafy upload`)
  takes `library_id`: every dataset made, each part of a split too, is added
  to that library as a snapshot, all or nothing.

## 0.7.0 (14 Nov 2026)

Needs a server on this release.

- **Datasets keep their reading** (which column is x, c, n, xl/xr, tl, tr,
  i, m, e, s and the covariates Z): `change dataset_upload` (and `reliafy
  upload`, with `--x-col`, `--c-col`, … `--z-cols`, `--unit`) takes it;
  columns left out are guessed and the answer's `reading` says how
  (`source: guessed`). `change dataset_update` changes it, `get kind
  dataset` returns it, and `analyse fit` / `change model_fit` with a
  `dataset_id` and no `time_column` fit from it.

- **The asset tree as a sheet** (Reliafy Maintenance): `reliafy maintenance
  list.tree` (`position_id` for a branch, `format csv`) gives one row per
  position with its path, tag, class, location and fitted item; `reliafy
  maintenance workspace.import_history` with `sheet tree` takes the same rows
  back (a dry run by default; matched by ID, else Path; nothing deleted).

## 0.6.0 (13 Nov 2026)

Needs a server on this release.

- **Every interval is 90%** (server change): life bounds (B-lives, mean or
  median life, remaining life) are 90% one-sided lower bounds, and every other
  interval is 90% two-sided. Results carry `ci_level`; result keys that named
  a level are now level-free: `beta_ci_95` → `beta_ci`, `ci_95` → `ci`,
  `rocof_ci_95`, `mtbf_ci_95`, `rate_ratio_ci_95`, `effectiveness_ci_95`
  (now without `_95`) and `survival_95ci` → `survival_ci`. Forecast ranges are
  90% (P5–P95); demonstration tests and per-demand bounds default to 90%.
- **Split one sheet into several datasets**: dataset uploads take
  `dataset_col`; each value of that column becomes its own dataset.
- **Data mapping**: fits read `x` with an optional range (`xl`, `xr`) row by
  row; rows with `x` and a range both filled are left out with a warning.
  `tr` (observed only up to this value) is mapped like `tl`.
- **Download as Python for every model**: `reliafy analyse model_export_python
  --model-id ID` (or `POST /api/v1/analyse/model_export_python`) gives any
  saved model (non-repairable, regression, time-varying covariates,
  repairable, accelerated life, degradation, condition and life) as a
  SurPyval script that refits it and prints the page's numbers. The
  test-planning actions take `python: true` for the plan's script. Needs a
  server on this release.
- **Field reports** (Reliafy Maintenance): `reliafy capture new notes.txt
  IMG_*.heic noise.m4a --about POSITION_ID` sends notes, photos, sound
  recordings and PDFs as one report, in pieces that carry on after a dropped
  connection and never arrive twice; `capture list | get | status | keep |
  unkeep | delete | download`. In Python: `rf.new_capture(...)`,
  `rf.captures()`, `rf.capture(id)`, `rf.set_capture_status(...)`. Needs a
  server with `/api/v1/maintenance/captures`.

## 0.5.4 (11 Nov 2026)

No change to the client's own code: the tools, routes and flags below come
from the server, and need a server on this release.

- **Missions**: each mission can have an RBD of its own, built from what's
  inside its position (`POST /api/maintenance/positions/{id}/missions`). A
  phase can set blocks to `standby` (not running in that phase) beside
  `not_needed`; `change rbd_mission` keeps the new field.
- **Fit with a prior**: `POST /api/models/fit-with-prior` takes a saved
  model, a library record, numbers, a range or a B10 as the prior, on a saved
  dataset or on pasted data, and gives the result in the data's time unit.
- **Failure reports** on a design position list the reports on the items
  built from it.
- **Item class fleets** take `within` (a position or place) to keep to one
  asset.
- **Maintenance orders**: `GET /api/maintenance/work-orders` takes
  `status=done`, `q` and `limit`; `GET /api/maintenance/due` lists what falls
  due over a horizon.

## 0.5.3 (10 Nov 2026)

No change to the client's own code: the tools, routes and flags below come
from the server, and need a server on this release.

- **Data library records take their inputs as covariates**: every input a
  record needs before it gives a rate is a covariate of the record (a pipe's
  length, running hours a year, demands a year, a MIL-HDBK-217F part's
  environment and quality grade), given as `covariates` wherever the record
  is used: as a model or a prior (`{kind: library, record_id, covariates?}`),
  on a position's link and on a parts-count line. The earlier arguments
  still work as other names for the same thing. `list kind library` takes
  `components: true` for the NRC/INL components (an equipment type in one
  pooling group, its failure modes together), and `get kind library_record`
  takes a component's id.
- **Accelerated life**: `analyse alt_use_level` bounds now carry the range on
  the life at the use stress, as the app's card shows it.
- **RBD edits**: `change rbd_edit` no longer lists a "like blocks wired in
  series" warning as new when the edit only reworded it.
- **Survey quadcopter**: `maintenance products.add_sample` answers with
  `own_records` (the models and analyses saved in the workspace as its own),
  `kept_shared` and `kept_note`. Action names and arguments are unchanged.
- **A class's fleet**: `maintenance get.item_class` takes `fleet: true` (and
  `position_id` for one member): the positions whose fitted item is of the
  class, each with its risk now where a condition and life model is linked.
  `reliafy maintenance get.item_class --id … --fleet true`.

## 0.5.2 (10 Nov 2026)

- **Missions on an RBD**: `change rbd_mission` adds, changes or deletes a
  named phased mission (`rbd_id`, `mission_id` to change one, `name`,
  `phases`, `delete`); each phase takes `values` (a Use or Environment
  covariate's value for the phase, set once for every block it feeds) and
  `block_values` (one block's own). `analyse rbd_mission` works one out
  (`mission_id`) or every mission on the RBD: the chance of completing it,
  per phase, each phase's weakest block, and the covariates its phases can
  set. `get kind rbd` lists the missions. Over REST `POST
  /api/v1/change/rbd_mission` and `/api/v1/analyse/rbd_mission`; on the
  command line `reliafy analyse rbd_mission --rbd-id … --mission-id …`.

- **Libraries of your own**: `list kind libraries`, `get kind library`
  (`id`) and the `change` actions `library_create`, `library_update`,
  `library_delete`, `library_add_model` (a saved Weibull, exponential,
  lognormal, normal or gamma model snapshotted as a record of kind `life`,
  the model linked) and `library_remove_record`. Your records appear in
  `list kind library` and `get kind library_record` beside the published
  ones, usable as a model or a prior. Over REST `POST
  /api/v1/change/library_*`; on the command line `reliafy change
  library_create --name "Site pumps"`, `reliafy change library_add_model
  --library-id … --model-id …`.

## 0.5.1 (not published on its own; part of 0.5.2)

- **Data library records as models and priors**: `maintenance models.link`
  takes `library_record_id` (a published failure rate attached as an
  exponential model, its 5–95% range the interval, cited), and the fit's
  `prior` takes `{kind: "library", record_id, shape?}`. The CLI's
  `reliafy maintenance models.link --library-record-id …` follows.

- **Life models on positions** (the Explorer's Modelling tab): new actions
  `maintenance models.link` (a saved model, the class's model, a fit from the
  position's history, or a Bayesian update of a baseline with it) and
  `maintenance models.unlink`; `get.position` lists `models`. Over REST
  `POST /api/v1/maintenance/models.link` and `models.unlink`; the CLI has
  `reliafy maintenance models.link` and `models.unlink`.

- **A prior around a value, between two bounds**: the fit's `prior` takes
  `{kind: "around", distribution, unit, params: {alpha: {about: 4, between:
  [3, 6]}, beta: {between: [1.5, 3]}}}` (an exponential's as `mean` or
  `failure_rate`).

- **Fit a life model**: `maintenance models.link` with `fit` takes `data`
  (`position`, `class`, `both`), `method` (`mle`, `bayes`) and `prior`
  (`{kind: class | model | params | b10, ...}`; the class's history is a power
  prior). `analyse bayes_update` takes `baseline: {class_power_prior: true,
  position_id}`.

- **RBDs on positions, and the model in use**: `maintenance models.link`
  takes `build_rbd: true` (an RBD from the positions inside; with
  `replace_link_id`, rebuilt), `rbd_id` (link an existing RBD) and
  `use_link_id` (which of a position's rows is its model in use).

- **Predictions on positions**: `maintenance models.link` takes `prediction`
  (`{environment?, mission_time?, assign?}`), a parts-count prediction from
  the position's parts list, saved as a prediction and an exponential model.
  Accelerated-life and covariate models can be linked like any saved model.

- **More handbook part types, rates you give and lines left out**: the
  library's MIL-HDBK-217F source adds Appendix A's parts-count generic rates
  (microcircuits by complexity band, motors, synchros and resolvers, circuit
  boards, quartz crystals, lamps, laser diodes; `generic_rates` by
  environment, `quality_factors` with a default grade) and SAW devices and
  helium/argon lasers: 236 records, up from 158. A prediction line (in
  `analyse prediction` lines and `models.link` `assign`) takes
  `rate_per_million_hours` (a rate the user gives, for a part the handbook
  doesn't have, such as a battery: shown as user-given) or `excluded: true`
  (not an electronic part: left out, and the result's `excluded` and
  `left_out_note` say so). A line's `quality_factor` left out now means the
  part type's default grade (10 for a commercial microcircuit), not always 1.

- **A Bayesian update of a baseline**: new action `analyse bayes_update` (Pro):
  a baseline model, numbers or a B10 belief, how much to trust it, and a few
  failures give posterior medians with 90% credible intervals.

- **Renamed** (to make room for the above): `maintenance rcm.interval_on_condition`
  is now `rcm.pf_interval`, `rcm.interval_failure_finding` is `rcm.ff_interval`
  and `parts.positions_from_structure` is `parts.build_positions`. Their
  arguments and answers are unchanged; the old names are gone.

- **Make the sample product your own**: `maintenance products.add_sample`
  takes `make_own: true` (with `product_id`, the copy; default the only one)
  to turn a copy of the sample quadcopter into your own product in place:
  "(sample)" leaves its name, its part's and its built items' names, nothing
  inside changes, and the sample isn't added again beside it unless asked.
  Over REST it's also `POST /api/maintenance/products/{id}/make-own`; product
  reads carry `sample`. A product's design's tasks no longer fall due, open
  work orders or join work packages: they're its programme, and the items
  built from it carry the copies that do (`list.task_table` says so in
  `why_not`, with `design: true`). No new actions and no client code changed.

- **When a task first falls due**: `maintenance tasks.create`,
  `tasks.update` and `failure_modes.add_task` take `start`, the date a
  calendar task first falls due (then every interval after), so a 12-monthly
  summer task made in November can first fall due next October. Left out, it
  is one interval from today, as before; `tasks.update --start ''` clears
  it. Task reads carry `first_due`. No new actions and no client code
  changed.

- **Settings, and readings from a work order**: `maintenance
  measurements.add_point` takes `kind: "setting"` (a value someone sets, such
  as a chlorinator's output %: it holds until the next change, never alarms)
  with optional `range_min` / `range_max`; `measurements.update_point` takes
  `kind`, `range_min`, `range_max` and `clear_range`, so an existing point can
  become a setting. `work_orders.update` takes `readings` (as `close` does,
  each `{point_id, value, unit?, on?, task_id?, note?}`) and
  `measurements.record` takes `work_order_id` and `task_id`; readings read
  back with them, a setting's point with `changes`, and `get.work_order` with
  `reading_points`, `readings_taken` and `readings_by_task`. No new actions
  and no client code changed.

- **The P-F interval alone is enough**: `maintenance
  rcm.interval_on_condition` needs only `pf_interval` and `pf_unit` and
  answers half the P-F interval, or the net P-F interval (less the new
  `act_time`) when tighter. The costs and `onset_rate` are optional; given,
  `cost_optimal` holds the cheapest interval (the top-level `recommended` is
  now always the P-F one). `rcm.interval_failure_finding` with a target and
  the costs adds `cost_optimal` too. No client code changed.

- **How often to do an RCM task**: two new `maintenance` actions, both exact
  and free. `rcm.interval_on_condition` (the P-F calculator) gives the
  cheapest interval between checks for a warning that comes `pf_interval`
  before the failure, beside the rule of thumb of half the P-F interval;
  `rcm.interval_failure_finding` gives the longest test interval that keeps a
  hidden failure's unavailability within `target_unavailability`, or the
  cheapest from the costs. Both answer with `recommended`, rounded down to a
  unit people schedule in, and the task's numbers now with `current_interval`.
  The fixed-interval one stays `analyse optimal_replacement`. On the command
  line: `reliafy maintenance rcm.interval_on_condition --pf-interval 10
  --pf-unit weeks --onset-rate 0.5 --inspection-cost 20 --found-cost 200
  --failure-cost 2000`. No client code changed.

- **What each task needs (the LSA)**: the new `maintenance tasks.set_resources`
  (`task_id`, `resources`) records labour (trade, people, hours), tools and
  instruments (with the measuring point or channel read), spares (linked to
  the parts register), consumables, access and downtime, method and elapsed
  hours. Task reads gain `resources`, and each package in `maintenance
  list.packages` a `rollup` of what its visit needs. On the command line:
  `reliafy maintenance tasks.set_resources --task-id <id> --resources
  '{"labour": [{"trade": "Fitter", "people": 1, "hours": 2}]}'`. No client
  code changed.

- **What a check leads to, and one place for the rationale**: `maintenance
  failure_modes.decide` takes `decision.on_found` (and `on_found` on each of
  `decision.outcomes`) for an on-condition or failure-finding task: what's
  done when the check finds it. Left out, it's kept; `""` clears it. Reads
  return it. `decision.notes` is deprecated: it's added to the failure mode's
  notes and rationale (`failure_modes.update notes`), and reads give it as
  those notes. The FMECA and RCM exports gain an "On found" column, which the
  worksheet import reads. No client code changed.

- **Packages proposed as visits on a weekday**: `maintenance packages.propose`
  takes `weekday` (`monday` … `sunday`). The drafts then visit on that day,
  with the longer cadences as layers on the shortest in each area and trade;
  each draft gains `ref`, `layer_of` and `cadence_text`, and a layer's
  `create` has `parent_id: "@<ref>"`, ready for one `maintenance apply`. On
  the command line: `reliafy maintenance packages.propose --position-id <id>
  --weekday saturday`. No client code changed.

- **The RCM decision follows SAE JA1011 and RCM II**: `maintenance
  failure_modes.decide` takes `hidden` (`--hidden true`), and `consequence` is
  one of safety, environmental, operational, non_operational; `"hidden"` is a
  deprecated alias for `hidden: true`. Run to failure or accept on a safety or
  environmental consequence, failure finding on an evident failure and a
  combination of tasks on an operational one are refused. Reads add `hidden`,
  and `advice` on a decision saved before that the rules would refuse. Outcome
  labels lose the hyphen ("On condition", "Run to failure"). No client code
  changed.

- **Tasks raised by an event**: `maintenance tasks.create` and `tasks.update`
  take `trigger` (`{kind: "reading", point_id, above | below}` or `{kind:
  "event", event_type, note}`, with `with_interval` to keep the interval too;
  `tasks.update clear_trigger` removes it), and `tasks.create` needs no
  `interval` when a trigger raises it. The new `maintenance
  positions.log_event` (`position_id`, `event_type`, `note`, `on`) logs an
  event and returns `work_orders_raised`. On the command line: `reliafy
  maintenance positions.log_event --position-id <id> --event-type "Lightning
  strike"`.

- **A function's working is in its notes and rationale**: the working behind a
  performance standard now goes in the function's `notes` (`maintenance
  failure_modes.add_function` / `update_function`; up to 25,000 characters on
  a function, Markdown is fine; `--notes @working.md` reads a file).
  `standard_basis` is still accepted but deprecated: it is added to the notes
  under a "Working" line. Reads keep `standard_basis`, `has_basis` and
  `basis_preview`, now describing the notes, and a function's notes read with
  any working written before as one text. Evidence `{type: "working", id}` on
  a decision now means that function's notes and rationale; links made before
  still resolve. No client code changed.

- **Cause links anywhere on the same tree**: `maintenance
  failure_modes.link_cause` now takes a cause on any position of the effect's
  tree: inside it as before, beside it (the pool water's chlorine failure from
  the salt chlorinator next to it) or on the same position. Only a failure
  causing itself, a loop and a cause on another tree are refused. Moving a
  position, function or functional failure drops a link only when its two
  ends end up on different trees. The `inside` flag on causes and effects in
  RCM reads now means "on the same tree" (the link counts).

- **Move a measurement point**: the new `maintenance measurements.move_point`
  (`point_id`, `position_id`) moves a position's point to another position
  with its readings and any open alarm work order. Tasks by use that counted
  it as their position's counter keep counting it. A batch undoes it.

- **Move a task with open work orders**: `maintenance tasks.move` (and the
  RCM moves that carry tasks: `failure_modes.move`, `move_function`,
  `move_functional_failure`) no longer refuse a task with an open work order.
  The open work orders go with it and are listed in `work_orders_moved`. A
  task with work done is still refused.

- **A combination of tasks on one RCM decision**: `maintenance
  failure_modes.decide` takes `decision.outcomes`, a list of
  `{outcome, task, interval, interval_unit, task_id}` (a regular inspection
  plus a fixed-time replacement, say), in place of `outcome`, `task` and
  `interval`. Each scheduled entry gets a task of its own. Reads add
  `decision.outcomes`. A single-outcome decision works as before. Each entry
  may link its own `evidence` (`{type, id}`); the decision's evidence counts
  for every entry it fits. The evidence check covers every entry: `status`
  `partly` when some tasks have evidence and some don't, and each entry of
  `decision.outcomes` carries its own check.

- **Delete an RCM row with everything under it**: `maintenance
  failure_modes.remove_function`, `remove_standard`,
  `remove_functional_failure` and `retire` take `cascade` (everything under it
  goes: standards, functional failures, failure modes, their tasks and links)
  and `dry_run` (only count it). The new `failure_modes.undo_delete`
  (`deleted_id`) brings the lot back as a unit. Without `cascade` they behave
  as before.

- **A product's physical layout**: `maintenance locations.create` takes
  `design_of` (a product's id) for one of the product's design locations
  (Forward left arm, Battery bay), and `maintenance list.locations` takes
  `product_id` to list them (or, given a built item's top position, the copy
  that item carries). Building an item copies them, its positions placed the
  same way. Design locations never show among the places you look after.

- **One sample quadcopter**: `maintenance positions.add_sample_uav` is gone.
  The sample quadcopter is now the sample product only (`maintenance
  products.add_sample`): its design carries the same scored FME(C)A. Copies
  the old action made stay in a workspace as they are.

- **One sample for RCM and FME(C)A**: `maintenance positions.add_sample_truck`
  (and the app's `POST /api/maintenance/sample-truck`) is gone, with no alias.
  The sample product (`maintenance products.add_sample`) is now the one sample
  for both: its quadcopter design carries a full RCM, some decisions linked to
  sample evidence (supported, one contradicted on purpose, one inconclusive)
  and two failure modes left undecided on purpose. Copies of the sample truck
  already in a workspace stay as they are.

- **Maintainability prediction**: `analyse maintainability` gives the mean
  corrective maintenance time (Mct), M_max at a percentile, inherent
  availability, where the repair time goes by element, the Pareto of the lines
  and the roll-up by assembly, from a parts list with each line's repair
  elements and failure rate; `change maintainability_save`,
  `maintainability_update` and `maintainability_delete` keep them, and
  `get maintainability_prediction` / `list maintainability_predictions` read
  them (a sample included). On the command line:
  `reliafy analyse maintainability --lines '[{"name": "Motor", "quantity": 4,
  "failure_rate": 180, "elements": {"isolation": 10, "replace": 15}}]'
  --unit minutes`.

- **Reliability prediction**: a parts count from the library's handbook base
  rates (MIL-HDBK-217F) for a design with no failure data yet. `analyse
  prediction` (`lines`, `environment`, `mission_time`; Reliafy Maintenance
  users may start from a `product_id`), `change prediction_save`,
  `prediction_update` and `prediction_delete`, `get kind prediction` and `list
  kind predictions`; the guide topic `prediction`. On the command line:
  `reliafy analyse prediction --environment GF --lines @parts.json`.
- **Fault trees built by hand**: `get fault_tree`, `list fault_trees`, `analyse fault_tree` (top event,
  cut sets, importance; `export_openpsa` for Open-PSA XML), `change fault_tree_save` (with `make_rbd`) and
  `change fault_tree_delete`; `change import_rbd` takes `as_fault_tree` for Open-PSA and Galileo files.
  Listed by `reliafy tools`, e.g. `reliafy analyse fault_tree --fault-tree-id …`.

- **Products** (Reliafy Maintenance): a product is a design tree with its part;
  items are built from it by serial. `maintenance products.create`,
  `products.declare`, `products.clear` and `products.build` (a dry run by
  default); reads `maintenance get.product`, `get.design_rollup` (a design
  position across every item built: items, what's fitted, pooled life data,
  failure reports), `list.products`, `list.product_items` and
  `list.items_overview` (every item with its product, class, position and open
  reports). On the command line: `reliafy maintenance products.build
  --product-id … --serial …`.
- **Time to the limit**: `maintenance progression.time_to_limit` and `progression.series` for a watched
  band's trend (listed by `reliafy tools`).
- **Signal channels** (Reliafy Maintenance): `push_snapshot` and `reliafy ingest snapshot FILE.json` send a
  vibration burst, a device spectrum or a scalar value to a channel; the new `maintenance signals.*` and
  `signal_data.*` actions are listed by `reliafy tools`, including `signals.update_band` (change a band
  without losing its history), `signals.set_storage_cap` and `signal_data.storage`.
- **Six tools instead of sixteen.** The server's core tools are now `get`,
  `list`, `analyse` (every calculation: fits, evaluations, test plans,
  repairable systems, strategy, fleet forecasts and RBD analyses, saving
  nothing), `change` (every write), `guide` and `report_problem`. Actions
  that moved get the area as a prefix: `life_data_analysis fit` is
  `analyse fit`, `rbd_analysis analyze` is `analyse rbd`, `models save` is
  `change model_save`, `uploads create` is `change upload_create`,
  `sharing create_link` is `change share_link`, `library search` is
  `list library` (its `kind` argument is `record_kind`), `upgrade_link` is
  `get upgrade_link`. `guide --action analyse.fit` prints one action's full
  argument schema. Client helpers (`fit`, `reliability`, `upload_dataset`,
  `import_rbd`, …) call the new names; their signatures are unchanged.
  **The earlier tool names are removed** (over MCP, REST and the CLI), and
  this client needs a server from the November 2026 release. Every earlier
  tool and action, and where it went:

  | Earlier | Now |
  |---|---|
  | `life_data_analysis X`, `repairable_analysis X`, `strategy X` | `analyse X` |
  | `rbd_analysis analyze`, `rbd_analysis X` | `analyse rbd`, `analyse rbd_X` |
  | `models X`, `datasets X`, `rbd X` | `change model_X`, `change dataset_X`, `change rbd_X` |
  | `uploads create`, `send_part`, `import_rbd`, `import_excel` | `change upload_create`, `upload_send_part`, `import_rbd`, `import_excel` |
  | `sharing create_link`, `create_report`, `revoke_link` | `change share_link`, `share_report`, `share_revoke` |
  | `fleet create_alert` | `change fleet_create_alert` |
  | `library search` (`kind`), `get`, `sources` | `list library` (`record_kind`), `get library_record`, `list library_sources` |
  | `upgrade_link` | `get upgrade_link` |
  | `get`, `list`, `guide`, `report_problem` | unchanged |

  Reliafy Maintenance's 22 `maintenance_*` tools are one `maintenance` tool
  (operators only): `maintenance_positions create` is `maintenance
  positions.create`, `maintenance_get kind position` is `maintenance
  get.position`, `maintenance_overview` / `_guide` / `_apply` are `maintenance
  overview` / `guide` / `apply`. On the command line:
  `reliafy maintenance positions.create --name …`; in Python:
  `rf.call("maintenance", "positions.create", name=…)`. `Client.apply`,
  `add_document`, `download_document` and `reliafy photo` call the new names.
  Over MCP each tool now takes its action and an `args` object; REST bodies
  and CLI flags are as before.

- Work packages (Reliafy Maintenance). Tasks done together on one visit raise
  one work order per visit: `maintenance packages.propose` (drafts, saves
  nothing), `create`, `update`, `add_task`, `remove_task`, `pause`, `resume`,
  `retire` and `restore`; reads `maintenance get.package` and
  `list.packages`. A package visits on fixed dates (every Saturday, the first
  Saturday of the month) or counted from the last visit, with a tolerance in
  days; layers add lines on some visits. `maintenance work_orders.close` takes
  `not_done` ([{task_id, reason}]) and an action's `position_id` on a
  package's work order; `work_orders.generate` answers with `packages`,
  `lines_added` and `packages_skipped` once a workspace has packages.
  `maintenance work_orders.mark` saves a line's state during the visit
  (done, not_done with a reason, problem with a finding, or todo); close
  counts the saved marks. `packages.pause` takes a reason and a return date
  (`until`; back by itself then) and `full_visit`; `season` on create and
  update keeps a package to part of the year; `positions.out_of_service` /
  `items.out_of_service` and `back_in_service` hold the tasks on them. On the
  command line: `reliafy maintenance packages.create --name …`.

- RCM for agents. `maintenance_get kind failure_mode` reads one failure mode by
  its id: its decision with the evidence check, its tasks, where it sits
  (position, function, functional failure) and `available`, the tasks on its
  position or above it it could share. `maintenance_list kind rcm_gaps` says
  what an RCM still lacks (modes with no decision or no task, hidden failures
  with no failure-finding task, evidence to check, and functions, performance
  standards and functional failures with nothing under them), for the whole
  workspace or a branch (`target_id`). `uploads import_excel target=rcm` takes
  `dry_run` true for a preview; a `mapping` of only `consequence_map` /
  `outcome_map` keeps the guessed column mapping. `split_standard` keeps each
  line's structured limit (`parameter`, `comparator`, `value`, `unit`).
  `maintenance_apply` undoes `link_cause` / `unlink_cause`; their results say
  `changed`. `decide` answers with `advice` when the outcome is unusual for the
  consequence. Over MCP, an RCM read lists a mode's tasks once, on the mode
  (not again under `decision.tasks`). Refusals name what wasn't found and what
  the id is instead.

- A task by use keeps counting the same measurement when it moves
  (`maintenance_tasks move`, and the `maintenance_failure_modes` moves that
  take tasks with them), as long as that measurement is on the new position, a
  position above or below it, or the item fitted there. When it isn't, the move
  answers with what it needs to know; send it again with `measurement`
  (`{task_id: choice}` or one choice: `keep`, `switch` with `point_id` and
  optionally `last_done_reading`, or `calendar` with `interval` and `unit`).
  `maintenance_get kind task_measurement` reads what a task counts and the
  measurements it could count (`position_id`: at a position it would move to).
  `maintenance_tasks update` takes `last_done_reading` with a new `point_id`;
  left out, it's worked out from the last-done date and marked an estimate
  (`last_done_reading_estimated` on the task).

- `maintenance_failure_modes move_standard` moves a performance standard to
  another function (on the same position or another). It moves alone: the
  functional failures that breached it stay with their function, under no
  standard, and the result names them (`unlinked_functional_failure_ids`).
  `ids` names failures of the new function that breach it from now on.
  `maintenance_apply` undoes it.

- Rearranging the RCM tree. `maintenance_failure_modes move_functional_failure`
  moves a functional failure under another function (on the same position or
  another) with its failure modes and their tasks; the standard it breached
  stays with the old function, `standard_id` names one of the new function's.
  `reorder` places a position's functions, a function's functional failures or
  a functional failure's failure modes (`parent_id`, `ids`). Every move's
  result says where the thing came from (`from_position_id`,
  `from_functional_failure_id`, `from_function_id`, `from_standard_id`;
  reorders give `previous_ids`), and `maintenance_apply` now lists the reverse
  of moves, assigns and reorders in `undo`, so several moves sent as one batch
  are all or nothing and can be undone as one.

- A function may have several performance standards, as a list.
  `maintenance_failure_modes add_standard` (text, and optionally parameter,
  comparator, value, unit, when, source), `update_standard`, `remove_standard`,
  `reorder_standards` and `split_standard` (a dry run proposing lines from a
  single text, then the edited lines); `add_functional_failure` and
  `update_functional_failure` take `standard_id`, the standard a failure
  breaches. A function's `standards` lists them; its `standard` is their texts
  joined with "; " once it has a list. In a worksheet every distinct standard
  cell under a function is one standard.

- A failure mode may have several tasks, and one task may serve several
  failure modes. `maintenance_failure_modes add_task` adds another task to a
  mode (its decision's task stays first); `decide` takes `task_id` to make an
  existing task the decision's; `maintenance_tasks link` / `unlink` add or
  remove one link (`create` takes `failure_mode_ids`); a task on a position
  may serve modes on positions inside it. A decision's `tasks` lists them all
  with `shared_with`; a task's `failure_modes` lists its modes. Shared tasks
  keep their own interval: change it with `maintenance_tasks update`.
  `maintenance_apply` undoes `tasks.link` with `tasks.unlink` (and back) and
  `failure_modes.add_task` with `tasks.retire`. A worksheet row that repeats a
  failure mode with another task adds that task; a task named on several rows
  is one task, linked.

- A dataset holds its life data and, when added, its measurements (readings
  on the same units at ages since new) in one place. `Client.add_measurements
  (dataset_id, "readings.csv")` and `reliafy upload readings.csv
  --measurements-for DATASET_ID` add them (or replace them); the `datasets`
  tool gains `add_measurements` (`csv`, `upload_id` or `from_dataset_id`),
  `remove_measurements` and `split` (one table of life data and readings into
  the two parts); `get kind dataset` takes `part: "measurements"`, and `list
  kind datasets` shows each dataset's `measurements`.
- Condition and life: `life_data_analysis fit_joint` and `models fit_joint`
  take one `dataset_id` (its life data with its measurements, or one table
  holding both) in place of `lifetimes_dataset_id` and `readings_dataset_id`.
  Saved models keep working; `reliafy datasets add_measurements --dataset-id
  LIVES --from-dataset-id READINGS` brings an old pair onto one dataset.
- FMEA and FMECA on the asset tree (Reliafy Maintenance). `maintenance
  failure_modes.score` keeps a failure mode's severity, occurrence and
  detection (1–10), cause, local and next-higher effects, detection method,
  recommended action (owner, due date, status) and criticality figures
  (failure rate, mode ratio, loss probability, operating time, severity
  class); `clear` names fields to blank. Reads (`get.rcm`, `get.failure_mode`)
  answer with `rpn`, the action priority `ap` (H, M or L) and the mode
  criticality `cm`, and each position's `fmea` summary. `failure_modes.add`,
  `assign` and `move` take `function_id` for a mode directly under a function
  (no functional failure yet); `positions.add_sample_uav` copies a scored
  sample quadcopter into the tree.

## 0.4.0

- Best fit takes a score: `reliafy fit FILE --criterion bic` (or `criterion=`
  on `life_data_analysis fit` / `models fit`; aic, aic_c, bic or neg_ll). The
  result's `selection` now gives each candidate's parameter count and delta to
  the best, and guidance in words. Shared-frailty models take
  `frailty_family` (`gamma` or `lognormal`). New model ids `loglogistic_ph`,
  `loglogistic_aft`, `loglogistic_po` and `loglogistic_ah`, and regression
  fits report `diagnostics.model_checks`. No client code changed beyond the
  `--criterion` flag: the rest comes from the server's tool list.
- `maintenance_apply`: many Reliafy Maintenance changes in one call. A list
  of the `maintenance_<area>` actions (`{"do": "failure_modes.add", "args":
  {...}, "ref": "m1"}`), run in order with `@ref`s between them, checked on
  a copy of the workspace before anything is written; deletes name what they
  delete (`confirm`); the answer has every operation's result and the reverse
  operations (`undo`). `Client.apply(operations, dry_run=…, on_error=…,
  idempotency_key=…)`, and `reliafy apply ops.json [--run] [--key K]` (a dry
  run unless `--run`; the undo list is written beside the file).
- Every level of the maintenance tree can be taken out of use and brought
  back: `maintenance_locations retire / restore`, `maintenance_items create /
  retire / restore`, `maintenance_parts retire / restore / unlink`,
  `maintenance_manufacturers retire / restore`, `maintenance_measurements
  retire_point / restore_point`, `maintenance_topology update / reconnect /
  retire_group / restore_group`, `maintenance_positions restore` (and `retire
  --cascade`), `maintenance_tasks restore`, `maintenance_failure_modes
  restore`, `maintenance_item_classes restore / restore_condition`,
  `maintenance_attachments update_document / restore_document / update_photo
  / clear_coordinates`; `maintenance_parts update --clear` and `reorder
  --clear-reorder-point`; `maintenance_list --kind events`. No client code
  changed for these: the commands come from the server's tool list.

- RCM studies are gone from Reliafy: RCM lives on the asset tree, on each
  position. The `rcm` tool (study-based RCM worksheets as JSON) is gone, with
  `list` kind `rcm_studies` and `get` kind `rcm_study`. RCM is built on a
  position (`maintenance_failure_modes`), and a worksheet file goes in with
  `reliafy import excel FILE --target rcm --position ID`. `--target rcm` now
  needs the position.
- `sharing create_link` and `reports` no longer take kind `rcm_study`, and
  `maintenance_positions from_rcm` / `apply_rcm` are gone: RCM is built on
  the position (`maintenance_failure_modes`, or `maintenance_positions
  add_sample_truck` for the sample) or imported from a worksheet.
- These remove tools and actions, so this client ships with the app release
  that removes them, never before.
- `reliafy import excel FILE --target rcm --position ID` (and
  `Client.import_excel(path, target="rcm", position_id=…)`) adds an FMEA /
  RCM worksheet, .xlsx or .csv, to a Reliafy Maintenance position's RCM. It
  only adds: importing the same file again adds nothing.
- `maintenance_failure_modes add_function` / `update_function` take
  `standard_basis`, the working behind a performance standard (Markdown;
  `--standard-basis @working.md` reads a file), and `maintenance_get kind
  function` reads one function in full. No client code changed: the commands
  come from the server's tool list.

## 0.3.1

- PDFs in Reliafy Maintenance: `Client.add_document(path, target_id=…)` keeps
  a PDF (at most 20 MB) on an item, a position or (`position_class=…`) a
  position class; `Client.download_document(document_id, path)` saves one.
  On the command line: `reliafy document add FILE.pdf --to ID` (or
  `--class NAME`, with `--title` and `--kind`) and `reliafy document get ID
  -o FILE.pdf`.
- `upload_file` takes the purpose `document` (a PDF).

## 0.3.0

Needs a Reliafy server with the tools API (`GET /api/v1/tools` answers) for
the new calls; against an older one they stop with `reliafy.ServerTooOld`,
and everything from 0.2 keeps working.

- `reliafy.Client` and `Client.call(tool, action, **args)`: every Reliafy
  tool action, with the same arguments and results as Reliafy's MCP tools.
  `wait=True` polls a long-running job until it finishes.
- `reliafy.call(...)`, plus shortcuts: `list`, `get`, `fit`, `reliability`,
  `guide`.
- Files and photos, streamed from disk: `upload_dataset`, `import_rbd`,
  `import_excel`, `upload_file`, `add_photo`.
- Ingest helpers: `push_usage`, `push_readings`, `push_measurements`,
  `push_lives`.
- The `reliafy` command (also installed as `reliafy-client`): `login`,
  `tools`, any `<tool> <action>` with `--help`, `--json` or table output, and
  `push`, `fit`, `upload`, `import`, `photo add` (JPEG, PNG, WebP, HEIC), `photo
  link`, `photo move`, `photo unlink`, `ingest`, `models list`.
- `reliafy.push` and `reliafy.push_params` work as the README always showed.
- The token and server can come from `reliafy login`'s saved config.

## 0.2.0

- Read models and reliability, create datasets and fit, fleet forecasts and
  the strategy calculators (`reliafy.models.*`, `reliafy.data.*`,
  `reliafy.strategy.*`, `reliafy.fleet.*`).

## 0.1.0

- `push` and `push_params`: send SurPyval models to Reliafy.
