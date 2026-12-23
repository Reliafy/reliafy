"""The how-tos an AI agent reads about Reliafy's core tools, one topic at a
time (the ``guide`` tool), so the server's instructions stay a short
orientation and each tool's description stays about its actions. Reliafy
Maintenance has its own (backend/maintenance/mcp_guide.py)."""

TOPICS: dict[str, tuple[str, str]] = {
    "life_data": ("Censoring, fitting, saved models, bounds, requirements and comparing groups.", """\
Life data: failure and suspension times of non-repairable units.
- Censoring flags, per time: 0 = the unit FAILED then; 1 = still running (right-censored, a suspension); -1 = \
left-censored (found failed then, failed at some unknown earlier time); 2 = interval-censored (failed between \
two times: the lower bound in data / time_column, the upper in data_right / time_right_column; other rows repeat \
their time there). Spreadsheets often use 1 = failed: pass c_invert=true rather than rewriting the data. A fit \
saying nearly every row is censored almost always means the flags are inverted; `censoring` gives the failures \
and censored units a fit used: check them against what the user said.
- Units already in service when records began are left-truncated (delayed entry): their entry age goes in \
trunc_left (trunc_left_column), not a flag. trunc_right is the age past which a failure couldn't be seen.
- Params are lists of {name, value} with SurPyval's names: weibull [alpha (scale), beta (shape)], exponential \
[failure_rate], normal / lognormal [mu, sigma], gamma [alpha, beta]; in the model's time unit.
- A dataset keeps its reading: which column is x, c, n, the range (xl/xr), tl, tr, i, m, e (failure mode), s \
(state during the row) and the covariates Z. change dataset_upload takes x_col, c_col, … z_cols, c_meanings, unit, one_stream (no i_col: every row is one stream of events, one system; repairable); \
what isn't named is guessed and the answer's reading says so (source guessed): relay it for the user to check, \
and fix it with change dataset_update. get kind dataset returns it.
- Fit and report: analyse fit (inline data, or dataset_id: with no time_column it fits from the dataset's \
reading; time_column / censor_column override it). Keep it: \
change model_fit (same arguments plus name; inline data is saved as a dataset too). Fitted elsewhere (e.g. locally \
with SurPyval, the way when fitting isn't on the plan): change model_save with the distribution and params \
(also *_two_clock with k, gamma_process / wiener_process with threshold, crow_amsaa / duane with horizon).
- distribution: weibull by default; 'best' fits every plain distribution (Beta 0-1 too on data in [0, 1]; \
selection.left_out says what sat out and why; 'best_discrete' every count model) and keeps the lowest AIC \
(criterion: aic_c, bic or neg_ll to rank by another score; selection gives each candidate's parameters, score \
and delta to the best, under 2 is a tie, ad (its Anderson-Darling statistic), what it skipped and why, and \
guidance in words: relay it; a plain fit's gof_test is the Anderson-Darling statistic: AIC only ranks, \
its p-value says whether the distribution fits at all (small p = evidence it doesn't; never call it a good fit) and \
refits the model, so it isn't in the fit: save it, then analyse model_gof_test (time-capped, says how many refits); \
include_mixtures lets two-mode mixtures compete, decided by BIC); discrete, bounded, spline, regression (with \
covariates and a dataset: weibull_ph, weibull_aft, loglogistic_aft, weibull_po, weibull_ah, cox_ph, …; \
id_column for covariates that change over time; the read is a hazard ratio for _ph, a time ratio (the life ×) for \
_aft, an odds ratio (of having failed) for _po and an added failure rate for _ah; diagnostics.model_checks says whether the model's own \
assumption holds, with what to try if not), shared frailty (group_column; frailty_family lognormal for a \
heavier-tailed frailty), competing risks (causes / cause_column: each failure mode's share). method: MLE unless \
the user asks.
- A fit that didn't converge or has no finite maximum leads with fit_ok false: don't quote its numbers.
- Stress-strength: a fitted strength (pull tests, kN) against a fitted stress (logged loads, kN): analyse \
stress_strength with model_id (the strength) and other_model_id (the stress), n_loads for loads in a row; R = the chance \
the part survives, with its 90% one-sided lower bound. Both in the same unit (different units are refused); fit \
values that aren't lives the same way (Normal or Lognormal often suit loads and strengths).
- Some units never fail (cured, not susceptible) and covariates: weibull_cure (lognormal_cure, loglogistic_cure, exponential_cure, gamma_cure), with covariates and a dataset. coefficients has one row per covariate per part: part incidence (ratio_label odds ratio of ever failing) and part life (time ratio); cure.cured_at_defaults is the share that never fails at the covariate means. Without covariates: a plain fit with lfp.
- Correlated lives: two or more lives of one unit (left and right brake, pump and seal) as columns of ONE dataset, one row per unit (never two datasets): distribution correlated_lives with dataset_id and lives [{column, censor_column?, distribution?}] (2-6, first is life 1), copula best (lowest AIC) or gaussian, student_t (any number), frank, clayton, gumbel, joe, gumbel_survival, clayton_survival, joe_survival (two lives; the _survival turns fit early failures together). It gives each life's distribution (90% two-sided parameter intervals, B-lives with 90% lower bounds), the copula's parameters with 90% two-sided intervals, Kendall's tau (two lives) and joint_reliability: the chance every life survives its own time with its 90% one-sided lower bound, each life's own and their product, at every life's B10 and median. At your own times: analyse reliability_at with the saved model (times: every life at each; each_life: true reads times as one per life) gives every life surviving and every life failed, with bounds and what unrelated lives would give. Saved models are listed as correlated_lives_models (list models), never as a life model or RBD block.
- Two clocks: a part worn by two measures of use at once: running hours AND starts (motors, gas turbines), flight hours and landings, hours and cycles, km and shots. Each unit's first clock in data / time_column and its second in second_clock / second_clock_column, at its failure or now, with second_clock_unit (plural: cycles, landings, starts; default from the column's name); distribution weibull_two_clock (or lognormal_two_clock, exponential_two_clock). It learns k, what one unit of the second clock is worth on the first (90% interval; k_test says whether the second clock matters at all), and gives the life at the fleet's low, typical and high usage rates (second clock per unit of the first). Units must run at different rates. Use it at a rate: analyse reliability_at with usage_rate (e.g. landings per flight hour; B-lives with 90% lower bounds, and as_distribution: the plain distribution it equals at that rate, for the strategy calculators), or an RBD block model {saved_model_id, usage_rate}. Free in the app; no late entry, intervals or covariates.
- One or two failures and a credible baseline (a class's or fleet's model, a vendor's or handbook's numbers, a \
B10 the user believes): analyse bayes_update (Pro) updates the baseline with the data: baseline {model_id} or \
{distribution, params, unit} or {b10: {value, low, high}, shape: {low, high}, unit}; trust close / guide / start \
(each number within about 10 / 30 / 60%; a fitted baseline counts as all, half or a fifth of its evidence); x and c \
in the baseline's unit. E.g. baseline {model_id: <the class's Weibull>}, trust guide, x [1400, 1900, 2500], c \
[0, 0, 1]. It returns posterior medians with 90% credible intervals (the B10 and mean life with a 90% one-sided \
lower bound: "90% sure the B10 is at least ..."), never confidence bounds, and says what moved the baseline. It's a Bayesian update of a baseline: use it for \
sparse data with a baseline the user trusts, say the baseline and the trust when quoting it; with plenty of \
failures fit instead. No data: the baseline stands as given. With Reliafy Maintenance, baseline \
{class_power_prior: true, position_id} uses that position's class's other positions' history as a power prior \
(SurPyval's prior.from_data, weighed by trust). A data library rate as a prior: maintenance models.link with fit, \
method bayes and prior {kind: library, record_id} (e.g. a motor-operated valve's rate, record from list kind \
library): on an exponential its gamma is the prior exactly (conjugate). On a maintenance position, maintenance models.link \
with fit and baseline saves one and attaches it.
- Weibull beta < 1 = infant mortality, ≈ 1 = random failures, > 1 = wear-out.
- Every bound is at 90%: life quantities (B-lives, mean life, life left) and a chance of surviving (R(t), \
no failure or stoppage over t: quote reliability_lower, lower_bound, survival_lower) one-sided lower, a chance of \
failing one-sided upper, everything else (parameters, ratios, bands, forecast ranges) two-sided. Say the level \
with each bound; a result's ci_level or confidence field gives it (95% on some fits saved before Nov 2026).
- Read saved models: list kind models, get kind model (parameters with 90% CIs, goodness of fit, B-lives with \
one-sided 90% lower bounds; regression models: validation and the proportional-hazards checks).
- Evaluate: analyse reliability_at (R(t), F(t), hazard; conditional_age for a unit still working, \
which adds the conditional reliability's 90% one-sided lower bound and mean_residual_life with its lower bound; \
bounds always (90% unless confidence), quoted with the point values; covariates or a covariate_schedule for regression \
models). Bounds are null, with bounds_note saying why, where a model has none: never invent them.
- Requirements: analyse check_life_requirement ("B10 >= 50,000 at 90% confidence": meets only on \
the B-life's lower bound) and analyse plan_demonstration_test (units, test time and failures \
allowed; b_life, shape_model_id, producer_risk). Relay plan warnings. Other test plans: guide topic test_planning.
- No failures at all (every unit still running): analyse zero_failure (times, counts?, shape = an ASSUMED Weibull \
shape, 1 = exponential, quote it with the answer; lower bounds on the mean life, the reliability at mission_time and B10).
- One-shot items (a valve that must open): analyse fit_per_demand (batches of demands and \
failures; exact bounds); change model_fit with demand_batches saves one.
- "Is A better than B?": analyse compare_groups (split by a column or give a group per time; \
log-rank, RMST difference, Gray's test per mode, a verdict to relay). Nothing is fitted.
- Condition and life: remaining life from condition readings (a joint model, Pro): a reading taken again and again on each unit (vibration, wear, oil \
debris) and the units' lives, fitted together. One dataset (dataset_id) holding both: its life data, one row \
per unit (unit_id_column, age_column = age since new at failure or when last seen running, censor_column, \
optional entry_age_column and numeric covariates; age_right_column for units found failed between two ages, \
flag 2), and its measurements, one row per reading (reading_unit_column, reading_age_column since new, \
reading_value_column; change dataset_add_measurements puts them on the dataset: csv, an upload_id, or \
from_dataset_id to copy another dataset's table in). A dataset whose one table holds both (the flag filled in \
once per unit, a reading on every row) works as it is, or change dataset_split makes the two parts. Ages are since \
new, in one time unit (say it). hazard_covariates change the failure rate at a given reading; path_covariates \
change how the reading drifts; one may be in both. path_model: linear unless the readings clearly curve. \
link: what of the reading the risk follows: value (its level, the default), slope (how fast it is moving: \
"at the same reading, is a climbing unit worse than a steady one?"; linear, exponential or quadratic path), \
value_slope (both) or cumulative (its total so far, the area under its path since new: "does the dose so far \
matter?"; exposure_above counts only the reading above a level, e.g. above a temperature limit); compare links on \
the same data by aic (lower is better). A slope effect is per 1 reading unit per time unit, a cumulative effect per \
1 reading unit x time unit (a day at 1 mm/s higher): say both units. \
analyse fit_joint reports; change model_fit_joint saves. The fit runs on the calculation service (8-40 s): \
it may come back as a job (get kind job). Quote each hazard ratio with its 90% CI, as its text says.
- A running unit's risk: analyse predict_joint (unit_id, or age_now + readings + unit_covariates): \
survival over the horizons with bounds, and the median remaining life. Never quote a mean life for these \
units: a reading that levels off can leave a chance of never failing, so the mean can be infinite; "not \
reached" means the median is beyond any finite age.
- Degradation (readings that drift to a failure level, no failures needed: wear, crack length, a coating's \
thickness): change model_fit_degradation (Pro) with a dataset of readings (dataset_id; one row per reading: \
unit_id_column, age_column since new, value_column) and threshold, the level that counts as failed (rising or \
falling to it; ask, never assume). path best picks the path by AICc. dry_run=true reports without saving. Back: \
each unit's crossing time (extrapolated along its path; censored: its path never reaches the level), the life distribution of those times and B1/B10/B50 with \
lower_90, the 90% one-sided lower bound to plan with; quote both, with the unit. list kind models (model_type degradation) \
and get kind model read saved ones."""),

    "units": ("Time units for data, models and diagrams.", """\
Units.
- A model's parameters and every time given to or returned by it are in the model's time unit; a diagram's in \
the diagram's unit (change rbd_create unit; change rbd_edit set unit relabels, never rescales). Always state the unit with a \
number, and ask the user when unsure: never assume hours.
- The unit is the model's own: pass unit when fitting or saving from params; it is kept on the model (and its \
Download as Python) and every model read returns it. Any text works ("landings"); blank means unknown.
- A saved model on a diagram block in another unit of the same kind (days on an hours diagram; km and miles) is \
converted to the diagram's unit before the analysis (24 hours a day, 7 days a week, 365.25/12 days a month, \
365.25 days a year): the result's unit_conversions says which blocks. A model in a unit of another kind (cycles, \
landings or starts on an hours diagram) is counted on a mission's phases (usage, below); only for answers over \
time does it need the block's usage_rate on its model (its units per diagram unit: 30 cycles an hour is 30), a \
fallback; with neither the diagram isn't worked out (validation lists needs_rate). Blank units aren't converted.
- The same rule wherever a saved model meets another clock: a calculator given model_id and a unit of the same \
kind (a model in days, unit=months) converts the model and answers in that unit (unit_conversion says so); \
RCM evidence in another time unit is read in the task interval's unit; a class model by use in km proposes for \
a task in miles.
- At a position, running hours (hours, operating, running or flight hours) meet a calendar interval at its \
duty: its operating plan's hours a day over the year ahead (its own or the one above it), else all the time, \
24 h a day. That covers RCM evidence, class proposals, forecasts, the spares for the year and a Strategy \
calculation run from a position (calendar on the answer; position_id on analyse optimal_replacement, \
failure_finding_interval, calendar_replacement and calendar_next_replacement), and the task card's P-F and \
failure-finding calculators. Each says which way it went ("1,000 h ≈ 125 days at this position's duty (8 h a \
day)"). A model in km or cycles meets the calendar only at a duty with a rate in it (plan.meters: 400 km a \
day); otherwise it's refused, saying so. Off a position, plain hours are calendar hours; cycles and km don't convert.
- Rates: an exponential failure_rate is per unit time (1/MTBF). An MTBF or MTTR can be given as a block's mean \
(with its shape, e.g. weibull {beta}) instead of params.
- Imported diagram files that state no unit come back with unit_warning: ask, then pass time_unit (or change \
rbd_edit set unit).
- Calendar-based figures (discount rates, by-horizon costs in years, proof-test calendars) need a calendar \
unit (hours … years).
- Accelerated tests: thermal life-stress models need absolute temperature (kelvin)."""),

    "accelerated": ("Accelerated life tests: fit, extrapolate, bounds.", """\
Accelerated life tests (ALT).
- change model_fit_alt fits and saves failure times at several stress levels with a life-stress relationship \
(life_model: arrhenius, eyring, inverse_power, dual models…) and a distribution: inline data + stresses (one \
row per unit) or a dataset (time_column + stress_columns). Same censoring flags as life data, inspection data \
(flag 2 with data_right) and delayed entry (trunc_left) included. Thermal models need kelvin. Fitting is Pro.
- Best fit: life_model and/or distribution 'best' fits every candidate (relationships taking as many stresses \
as given), ranks them by AIC (criterion: aic_c, bic, neg_ll) and saves the winner; best_fit lists the ranking \
with ΔAIC (under 2 apart, the data can't separate them). use_stress adds each candidate's B10 there. \
A temperature in °C or °F is fitted in kelvin for every candidate.
- analyse alt_use_level extrapolates it to the use stress: characteristic and mean life, B-lives, \
mission reliability, the acceleration factor against a test stress, with bounds: wald (default), lr, or \
bootstrap (Pro, runs as a job: get kind job until done; not for interval or left-censored data). Quote the \
bounds with the values: an ALT answer is an extrapolation, and with few failures (a warning says so) no bound \
holds its stated confidence."""),

    "test_planning": ("Planning tests: demonstration, sequential, life, accelerated and before/after comparisons.", """\
Test planning: every plan is exact or numerical and saves nothing (analyse actions). Each answer \
leads with a plain summary: relay it, with the assumptions that matter.
- Show a target is met: plan_demonstration_test (fixed length; method attribute or mtbf; with a good design and \
producer_risk it keeps both risks; finished=true with the units or test_time and the failures seen reads a test \
that is over: what it shows, and the confidence in the target). plan_sequential_test decides as failures come in, usually sooner: it needs \
the target and a good design (design_mtbf / design_reliability), and with failures_seen plus time_seen (or \
units_seen) says accept, reject or continue. Budget for its longest run (max_time / max_units).
- Estimate a life: plan_life_test from planning values (params, the shape matters most): the precision of a \
B-life or the mean for units on test (solve_for precision), the units for a precision (units, within_pct: 20 = \
±20%) or how long to run (length). test_end time (censor_time), failures (failure_fraction) or all.
- Accelerated tests: plan_accelerated_test from planning values of the non-repairable model (life_params; a similar \
part's change model_fit_alt gives them) and shape: stresses, units at each and expected failures up to high_stress \
(levels 2 = optimum, 3 = compromise, which can show the model is wrong), or the precision of your own stresses \
and units_at. Relay warnings: stresses with under 3 expected failures make the precision optimistic.
- Did the change work? plan_comparison. kind logrank: old and new units side by side (hazard_ratio new/old, \
event_probability = chance a unit fails during the study): sample_size or power; sample_size with looks 2-10 \
(the number of analyses, including the final one) is group-sequential (boundary obrien_fleming|pocock, futility one-sided only): group_sequential.rows give each \
look's failures and z / hazard-ratio boundaries, plus the most and the expected failures. kind rate_ratio: one fleet \
before and after (failures_before in exposure_before): exposure after needed for a rate_ratio, the smallest \
detectable drop for exposure_after, or power. A null exposure_after means no exposure is enough: say so.
- Checking a plan by simulation is in the app (Pro), not here."""),

    "repairable": ("Recurrent-event (repairable-system) models.", """\
Repairable systems: many failures per system.
- change model_fit_recurrent fits (and saves, unless save=false) a recurrent-event model from event histories: \
inline times + systems (censored: 0 failure, 1 end of observation; or observed_to) or a dataset. Minimal \
repair: crow_amsaa (default), duane, hpp, cox_lewis; software growth (faults found in testing, one stream: \
faults left with bounds and the testing to find 95%): goel_okumoto, yamada_delayed_s, inflection_s, musa_okumoto \
(no total); one campaign's fault counts: jelinski_moranda, littlewood_verrall (no total); covariates on the repair rate: pi_nhpp; imperfect repair: grp_i / grp_ii, ara, ari, g1. windows give observation gaps; causes add each cause's growth. \
counts (or count_column) make times the inspection times and fit counts at inspections (minimal repair only). \
release_costs adds the best release time (software growth); prediction_check=true scores each software model's \
one-step predictions (one stream; up to a minute). Fitting is Pro.
- get kind model on one: the growth shape β with its 90% interval and what it means (no verdict), ROCOF and MTBF with bounds, the \
demonstrated MTBF's lower bound, trend and goodness-of-fit tests, and (imperfect repair) the repair \
effectiveness and each system's next failure.
- analyse next_failure: at a system's age, the chance of a failure within given times and the \
time to the next one; on a fitted model (minimal or imperfect repair), each chance has its 90% one-sided upper bound \
(prob_failure_upper) and each quantile its 90% one-sided lower bound (time_ahead_lower). Where the model's \
failures level off (Goel-Okumoto, the S-shaped models, Cox-Lewis with beta < 0) mean_finite is false and the mean is \
null: prob_no_further_failure (with its 90% one-sided lower bound) is given instead, and a quantile it rules out has \
reached false. analyse growth_projection: the MTBF a growth test reaches once its fixes \
are in (BD modes with fix-effectiveness factors).
- analyse optimal_overhaul: the overhaul interval for a system whose failure rate rises (minimal-repair model, β > 1).
- analyse optimal_overhaul_replace: overhaul every X, replace after N overhauls (guide strategy).
- analyse repair_or_replace: a fleet's repair-again-or-replace rule from a joint frailty model (guide strategy)."""),

    "rbds": ("Building and editing reliability block diagrams: the structure rules.", """\
Building RBDs (change rbd_create / clone / edit).
- Structure is everything: pure series only for items that must ALL work. Redundancy is modelled as \
redundancy: items named A/B, 1/2, duplex, dual, twin, standby, spare, backup, N+1 or "2 of 3" go in parallel \
(a standby node when the spare sits idle; a knode for k-of-n). Never wire "Pump A" -> "Pump B" in series. State \
your structural assumptions; if unclear, ask one question first. Check structure_summary, the diagram in one \
line, against what the user described.
- Never invent failure data: ask for MTBFs (or saved models) per class of block. If the user wants a starting \
point, give different values per class, set placeholder=true on every guessed model and tell the user.
- change rbd_create, graph form: nodes + edges, exactly one {id: input, type: input} and one {id: output, type: \
output}; two parallel blocks fan out from the node before and join at the node after; "2 of 3": three blocks \
into one knode (n=2). Stages form: stages in series, each with components in parallel (k_of_n voting).
- Block models: inline distribution_id + params, a mean (MTBF/MTTR) with its shape, a mixture, or a saved \
model (saved_model_id; one in another time unit is converted to the diagram's, see guide units).
- Standby as plants run it: k units running, spares cold (dormancy 0), warm (0-1: ageing at that share while \
waiting) or hot (1), startProb the chance a spare starts (one that doesn't is skipped). Units may differ: \
standbyModel for every spare, runningModels / spareModels (lists, null = the default) for single units, up to \
12 units. Exact or numerical (free): exponential units (any k, kind, start chance), cold with identical units \
or k <= 2, warm or hot with k = 1, hot when spares always start. Otherwise (e.g. warm Weibull spares with k = \
2) the block is refused in plain words; set simulate=true and analyse rbd simulates it (200,000 lifetimes, \
Pro; result.simulated says so). Repairable diagrams: a standby group's units are identical.
- Repairable diagrams (repairable=true, analysed for availability): every block needs a repair model. Series/\
parallel (n identical) blocks are n units each repaired on its own; a subsystem block is a saved repairable \
diagram whose blocks are drawn in its place ("Sub › Block"); load-sharing is non-repairable only. Blocks \
may carry costs, preventive (age / block / condition replacement), inspection (hidden failures found by proof \
tests: offset staggers, coverage + full_test for partial tests), maintenance_group, crew_priority, \
repair_quality (Kijima: simulated figures), duty (0-1, the share of the time it runs, shown as 'Runs X% of \
the time': its model is then a life in operating time; a task's intervals stay on the clock unless its \
basis is operating, counted in running hours through the duty), start_chance (0-1, a component's chance of \
starting when the window starts with a demand, e.g. a generator at 0.98: counted ONCE at t=0, a failed start goes \
straight into repair, after any repair it is taken to start; window figures, no_stoppage and the simulation mix \
the start states, long-run figures unchanged; result.exact.start_chance says so; up to 6 blocks; for spares that \
may not start use a standby group's startProb); the diagram repair_crews, \
safety_function + target_sil (needs proof \
tests), costs (downtime_rate, horizon, discount_rate, downtime_threshold, contract) and production (capacity demand). Common cause: \
common_cause_beta on a stage, or edit add_ccf (mgl for 3+ members, or alpha: published alpha factors, one per member; or shocks {rate, p}: outside events at a rate, non-repairable only).
- Repairable models as blocks (repairable diagrams, component blocks): model = {repairable_model_id: <id from list kind recurrent>} (Crow-AMSAA, Duane, Cox-Lewis, HPP, ARA, ARI, G1, generalised renewal; not proportional intensity), or repairable_form + params. The model is how the unit fails between replacements, and brings its own repairs (no repair_quality); it still needs a repair-time model. Add replacement {rule: age, age} (replaced at that age), {rule: repairs, repairs: N} (replaced at the next failure after N repairs) or {rule: none}. A rule is REQUIRED unless the model never wears out as entered: HPP always; Crow-AMSAA/Duane shape <= 1; Cox-Lewis trend <= 0; ARA/ARI/generalised renewal with an exponential or Weibull shape <= 1 life (ARI: baseline as for its form); G1 also needs q >= 0. Otherwise calculation refuses and says so. HPP takes no rule. How the long-run availability is worked out follows RePyability (exact/numerical is free; simulated is Pro): Crow-AMSAA/Duane/Cox-Lewis with a rule are exact (Cox-Lewis numerical); ARA/ARI/G1/generalised renewal are simulated. A block with no rule whose fit's 90% interval reaches into wear-out gets no long-run uncertainty band.
- Non-repairable extras: phases (a phased mission), network (undirected: whether two points, several or all stay connected).
- covariate_schedules on a block with a saved regression model: {name: {expression in t} | {table: [{t, value}], \
period?}}. Non-repairable: exact. Repairable: the schedule follows the plant's clock (a repaired or replaced unit \
carries on under the load in force then), simulated only (Pro); PO, Cox, AFT with imperfect repair, duty, \
standby and common-cause members are refused with the reason. A result with a changing covariate (a schedule, \
or a mission's phases) carries covariate_schedules [{label, method, held}]: how each block applies it (proportional \
hazards: the value then only; cumulative wear: AFT or accelerated life) and values held at its data's edge. Say it.
- Missions: change rbd_mission adds named phased missions to a diagram (several over the same blocks, e.g. \
"Corridor inspection", "Survey grid"); each phase has a duration, a state per block (default working; \
not_needed; standby: idle until the phase needs it (a block it backs up fails), then runs, called on in \
listed order, with dormancy {id: 0-1} to warm it and start_probability {id: 0-1}, the chance it starts; or \
guaranteed: runs, can't fail), models {block id: {distribution_id, params}} (a life model for the phase, age \
carried in and out), votes (k-of-n per phase) and values {covariate name: value} for every covariate its blocks' models leave open (bound and \
saved regression blocks; block_values {block id: {key: value}} for one block); a value can be a schedule over \
the phase ({expression} with t from the phase's start, or {table, period?}), followed exactly. An accelerated life \
model's temperature (unit K, temperature true) takes "40 °C", "104 °F" or kelvin; a bare number under 200 is refused \
as probably °C. Blocks age across the whole mission. analyse \
rbd_mission lists those covariates with the blocks each feeds, then gives the chance of completing it, per \
phase, and the blocks driving each phase's failures (drivers, weakest first); a phase missing a value waits \
(needs). Worked out by RePyability's PhasedMission: exact (free) without standby, or with standby when every \
block has a constant failure rate; otherwise simulated, seeded (Pro; code pro_required without it). With \
current_state ({node: {failed: true} | {age}}, as analyse rbd) it flies from now: each aged block starts at \
its age, a failed block stays failed, and the notes say "As of now". An aged block's past is taken at the first \
phase's values unless its state gives stress_so_far ({age: 3000, stress_so_far: {temp_C: 75}}, keyed as \
block_values): it matters to accelerated life blocks, not to proportional hazards ones. A mission on a position's life model \
with no covariates (one block) is a length from a starting age saved on it (new, an age, or "now": the fitted \
item's age): analyse rbd_mission gives R(age + length) / R(age) with start and lower_bound (90% one-sided, \
for a fitted model).
- Phases in a measure besides time: a phase's usage {unit: amount} ({Landings: 50}, duration 0 for a phase \
of landings only). In a mission that counts a unit, each block whose model is in it wears only by the counted \
amounts (its usage_rate is set aside; no rate needed), every other block by the phases' durations; current_state \
ages for such blocks are in their own unit (landings). A two-clock block (hours + k x starts) wears in each phase \
by its hours plus k x the phase's count of its second clock ({Starts: 84}); its own usage_rate only fills a phase \
that counts none (with no rate, such a phase is refused: type 0 if it has none), and isn't needed when the phases count; current_state \
{age: hours, count: starts}. Exact (RePyability's PhasedMission, one unit a phase).
- One-shot block (works or fails each time it is called on: an igniter, a squib, a relay; non-repairable \
diagrams only): model = {kind: per_demand, reliability: 0.9995 (chance it works per demand), demands: N (over \
the mission, default 1) or demand_rate + demand_rate_unit (40 per Days) or demands_per (Landings: once per landing \
each mission phase counts)}, or {saved_model_id: <per-demand fit>} \
which keeps its 90% one-sided bound (analyse rbd gives one_shot_bound). N demands: r^N, however long; a rate: \
r^(d t). In a mission it is called on in the first phase that needs it, or a phase's demands {id: n} counts \
it by phase. A changeover switch belongs in a standby group's start chance, not in series.
- Wear block (a part that fails when its wear reaches a limit): model = {kind: wear, process: gamma (alpha \
shape per time unit, beta rate per wear unit) or wiener (mu, sigma), threshold, y0?, unit, level_unit?}. \
current_state {block: {level: 9.6}} starts it from today's measured wear (its age then doesn't matter); a wear \
block in a unit of use (tonnes) runs in a mission whose phases count it (usage).
- Degrading block (a part that runs at full output, then a lower one once worn, then fails): model = {stages: \
[{capacity: 100, model: {...}}, {capacity: 50, model: {...}}]}, 1 to 6 stages, each life as any block's. Its \
reliability is the chance it is in any stage (exact; repairable diagrams repair it back to stage 1); the \
production availability counts each stage's capacity, so give the block no capacity of its own.
- Condition and life block (non-repairable diagrams only, one component block per unit): model = \
{saved_model_id: <joint model id>, joint_unit: {id: <running unit id>}} or joint_unit {age, readings: [[age, \
value], ...], covariates}. The block runs from its unit's age now: at mission time t its reliability is the \
unit's survival to age + t given its readings. Don't give it an age in current_state (it is already as of \
now). Exports to RePyability JSON and Download as Python refuse it (it lives in Reliafy). Repairable diagrams: \
the block keeps a life model for its replacements, and current_state {node: {joint: {modelId, joint_unit}}} \
judges the unit in service now by its readings (no age with it).
- Edit, don't rebuild: change rbd_edit with one batch of ops (add_node / remove_node / update_node / add_edge / \
remove_edge / set / add_ccf / remove_ccf), all or nothing; dry_run checks first; if_updated_at refuses if the \
diagram changed. Samples are read-only: change rbd_clone first. get kind rbd reads a diagram's full graph.
- change rbd_upload_outage_log attaches a real outage log (asset, start, end; blank end = still down) to the user's \
diagram; analyse rbd_system_history reads it back."""),

    "library": ("Published failure data: units, citing it, using it in a block.", """\
The reliability data library (list kind library, get kind library_record, list kind library_sources): published generic failure data. Each record is \
one component and failure mode from one source, with its citation and licence.
- list kind library finds records by words (component, failure mode, system: "motor-driven pump fails to start"), \
filtered by source, equipment_type and record_kind (rate, per_demand, life); 25 a page, best first, with counts. \
get kind library_record gives a record in full, with block_model: the model a block would use.
- Read the units. A rate is per hour: per hour of running (fails to run) or per calendar hour (leaks, spurious \
operation, running or not). per_demand is a probability on each demand (a start, an opening), not a rate.
- Quote the mean with its 5th to 95th percentile range (the source's spread: gamma for a rate, beta for a \
demand), and the evidence (failures, demands or hours).
- In an RBD block: a rate is an exponential (failure_rate = the mean, x 24 per day, x 8,760 per year). A \
per-demand probability p is a standby spare's startProb (1 - p), or a proof-tested item's failure on test. \
Converting a calendar rate to hours of running needs the hours a year it runs: ask the user, never guess.
- Every input a record needs is a covariate (get kind library_record lists covariates: key, unit, role, default, \
limits): a pipe's length_ft; clock (calendar or operating) and running_hours_per_year to change a rate's clock; \
demands_per_year to make a per-demand probability a rate; a handbook part's environment and quality. Pass \
covariates to evaluate; one with no default is listed as missing: ask the user, never guess.
- Components (list kind library with components true; NRC/INL): an equipment type in one pooling group (motor-driven \
pump, normally standby) with its failure modes. get kind library_record with its id and covariates {demands, \
running_hours, calendar_hours} gives P(fails over the period): the modes as competing risks, 1 − Π(1 − q)^demands × \
exp(−Σ λ × hours), plus the plain rare-event sum and a constant rate per calendar hour.
- Handbook records (basis prediction_model, MIL-HDBK-217F: electronic parts) are a base failure rate per part \
type, not counted failures, and never mixed with field data. The rate depends on where the part works: get kind \
library_record with environment (GB ground, benign; GF ground, fixed; GM ground, mobile; NS naval, sheltered; AIC \
airborne, inhabited, cargo; and so on: the record's environments list each with its rate) gives the block model, \
base rate x the environment factor. Ask the user which environment; never guess. Say plainly that the handbook's \
other factors (temperature, stress, quality: prediction.not_applied) aren't applied and can move the rate a lot.
- NSWC-11 (source nswc-11, kind covariate_model: the U.S. Navy's mechanical handbook) is a library of covariate \
models for mechanical parts (bearings, seals, springs, pumps, gears, valves, motors...): a base rate scaled by \
factors for the conditions. get kind library_record lists covariate.inputs (unit, default and where it comes from, \
limits with the handbook's page); give conditions to evaluate: the rate per mode and in total (per million hours, \
or cycles or operations), or the problems (an input missing or past a limit). Ask the user for the conditions; \
never guess. Outside a warn limit it still computes: relay the warning. It's never a block model on its own; \
use it in a prediction, or fix its covariates at a position. Always say that CDNSWC and the Navy did not take part in or approve Reliafy, and that \
the handbook is a research result, not an official DoD document.
- These are generic estimates (NRC/INL: U.S. nuclear power plants; MIL-HDBK-217F: a 1995 prediction handbook), \
never the user's own data: say so, cite the record (licence.attribution), put the source in the block's label \
and suggest replacing it with their own data.
- Library lookups are never counted against the Free plan's tool calls.
- Libraries (list kind libraries, get kind library with library_id, and entry_id for one entry): collections of \
datasets and models. Each is private (its owner's workspace), shared with workspaces (by workspace ID, read-only for \
them) or public (anyone can read). The built-in handbooks above are listed too, read-only. Making, filling, editing, sharing and publishing \
libraries is Pro (reading, using and deleting your own aren't): change library_create makes one (private); change library_add (library_id, dataset_id or model_id, \
model_collection for a repairable or ALT model) adds a snapshot: later edits in the workspace don't change it. A \
model needn't be fitted to data (from parameters, a handbook, a published source: give source). Nothing is added \
unless the user asks. change library_update changes the name, notes, source, citation or visibility: public needs \
a licence (public-domain, cc0, cc-by-4.0, own-cc-by-4.0), a source or citation, and rights_confirmed: ask the user \
whether they have the right to publish it; only public-domain, open or CC BY data may be published. change \
library_use copies an entry into the user's own workspace (with_dataset: the dataset a model was fitted on too); \
it counts as that dataset or model, and the copy says where it came from. Only the owner changes a library. A life \
model entry also appears in list kind library and get kind library_record, usable as a model or prior. Only on \
the user's request: library_remove and library_delete (what the entries were taken from stays).
"""),
    "prediction": ("Reliability prediction: a parts count from handbook base rates, before there's failure data.", """\
A reliability prediction (analyse prediction; change prediction_save / prediction_update / prediction_delete; get kind \
prediction; list kind predictions) estimates a design's failure rate from its parts \
list and the library's handbook base rates (MIL-HDBK-217F), for a design that has no failure data yet.
- The method is a parts count. Each line is a part type, how many there are and the handbook record for it: its \
rate is λb × πE × πQ × quantity (λb the record's base failure rate per million hours, πE the record's factor for \
the environment, πQ a quality factor per line, 1 unless given). The system is the sum, every part in series: \
MTBF = 1/λ and R(t) = exp(−λt) at mission_time (hours). The result gives the rate per million hours and per hour, per line, per \
assembly (a line's assembly is a name or a path such as "Power › BMS board") and in total, and a Pareto by line and by \
part category.
- Assign part types with list kind library (source mil-hdbk-217f-n2): "capacitor ceramic", "resistor film", \
"connector rectangular", "mosfet", "microprocessor MOS", "memory DRAM", "motor", "quartz crystal", "circuit \
board". Only handbook records (basis prediction_model) count; a field-data record (NRC / INL) is refused. \
Microcircuits, motors, synchros, circuit boards, crystals, lamps and laser diodes are parts-count records \
(generic_rates: a rate per environment, environment included; πQ defaults to the lowest grade, e.g. 10 for a \
commercial microcircuit, unless quality_factor is given). A mechanical part takes an NSWC-11 record (source \
nswc-11: "bearing", "seal", "pump", "spring", "gear") with conditions (its covariate inputs, guide topic library) \
and, for a rate per cycle or operation, cycles_per_hour; no quality factor or environment. A line missing a \
condition is listed (needs_conditions) and left out of the total until it has it. The result's method and \
handbooks say which lines used which handbook; quote its disclaimer with any NSWC-11 result. Neither handbook has \
batteries: a battery takes rate_per_million_hours only if the user gives one (shown as user-given); a part neither \
covers (airframe) takes excluded true (left out, and the result names it). A line with neither and no \
record_id is listed and left out of the total. Never invent a part type or a rate.
- The environment is one symbol for the whole prediction (GB, GF, GM, NS, NU, AIC, AIF, AUC, AUF, ARW, SF, MF, ML, \
CL): ask the user where the equipment works; never guess. A record's prediction.quality_factor_range is the \
handbook's range for πQ; a line outside it warns.
- Say what's applied and what isn't: λb, πE and πQ are; the handbook's other factors (temperature, electrical \
stress, construction, power and so on: factors.not_applied) aren't, and real rates depend on them. The handbook \
dates from 1995 and is for comparing designs early, not a measure of how equipment will fail: say so when quoting \
a result, and prefer the user's own failure data when they have any.
- Reliafy Maintenance users can start from a product: product_id reads its part's bill of materials as lines \
(each lowest-level part under its assemblies) with no part types yet; assign them and call again with lines (and \
product_id, which keeps the product as the prediction's source).
- Saving is free, exact and keeps the results as computed; an update computes them again.
"""),
    "rbd_analysis": ("Analysing RBDs: figures, simulation, jobs and the other analyses.", """\
Analysing RBDs (analyse rbd and the other rbd_ actions).
- rbd, non-repairable: reliability curve (~21 points; `times` gives exact values in reliability_at), MTTF, \
B-lives, importance and cut sets; current_state ({node: {failed: true} | {age}}) gives the remaining life from \
now; target_reliability the design life; confidence intervals from fitted blocks (with b_lives, times). \
The same current_state flies a phased mission from now: analyse rbd's phased_mission and analyse rbd_mission. \
A mission is exact and free unless blocks on standby lack a constant failure rate: then it's simulated, seeded \
(Pro; phased_mission says code pro_required without it).
- rbd, repairable, on every plan: exact (or numerical, never simulated) long-run availability, mean up / \
down time, failure frequency, and in `exact` A(t), the mission availability and the window's expected \
failures, outages, downtime and cost, plus no_stoppage: the chance of no system failure over the window \
(exact for a series of any lives, or exponential lives and repairs; otherwise status simulation_only with the \
reason) — from new, or from now with current_state ({node: {down: true, since} | {age} | {joint}}) over t_max. Safety functions add PFDavg and SIL; priced diagrams costs (a present value with \
discount_rate); capacities the production availability; scheduled replacements or proof tests downtime_split \
(unplanned and planned: unavailability, share, hours_a_year; its method). The Monte-Carlo simulation adds only the spread \
(percentiles, P(no outage) where no_stoppage isn't exact, criticality; from current_state the time to the next \
failure; downtime_risk (every simulation): the window's downtime, mean, 90% band and p90 (the worst 1 window in 10), its cost and P(above costs.downtime_threshold) once set; \
contract: P(a period meets costs.contract's target) and the expected penalty per period, both counting the hours \
the system is up; with capacities, hours with any output, and contract.output has the same chance counted on \
output: the share of the demand, or of full output, delivered. Say which one you quote) and is Pro; it runs \
only where a figure needs it unless simulate=true. A saved result is served when one matches. When a response \
says figures are simulation-only (e.g. one crew for wear-out lives), say so; offer rbd_export_python to run it \
locally. With no window asked for, simulated_long_run is that run's long-run availability, the mean past its start \
(from, to); settled false means there is no long-run figure. A window's mean is that window's: never scale it to a \
year. summary_only gives the headline figures.
- rbd first_failure=true, repairable: the reliability instead of the availability: the time to the first system \
failure (a redundant block can fail and be repaired before it while its partner runs, so it lasts longer than \
the same diagram without repairs; a series equals the non-repairable answer). Same shape and options as \
non-repairable (curve, mttf, b_life, times, target_reliability, confidence, current_state with down blocks in \
repair). first_failure.method: series or markov (exact, free) or simulated (Pro; quote simulation's mean range).
- rbd with_repairs, any diagram (non-repairable, a mission's, one built from the tree): its availability with \
every block repaired after it fails, in the long run and over period (default the mission, else a year), with \
drivers (each block's share of the downtime) and answer. Each block's mean time to repair is repair_times \
({node: hours}), else its own repair model, the outage history or its position's maintainability prediction \
(repairs[].source); blocks with none are in needs and nothing is worked out — ask the user, never invent one. \
achieved adds the positions' planned work where there is any. Exact, free, no bound.
- Jobs: a long simulation or calculation returns a job_id: call get kind job every few seconds until done. \
rbd_quote_simulation says how long one should take before anything runs; list kind rbd_runs / get kind rbd_run read \
past simulations.
- What to improve (repairable): rbd_sensitivity ranks every lever by what a 10% step gains (exact or numerical \
free; simulated Pro); costs_to_change with order benefit_per_cost ranks by benefit per cost; measure gives \
over_time, shares, joint, rate or uncertainty. Quote `top` with its basis.
- rbd_optimise_intervals chooses age-replacement or proof-test intervals together (lowest cost, or a target \
availability / PFDavg / SIL, or a cost cap), each in its task's unit (basis operating: running hours), and \
returns edit_rbd_ops to apply with change rbd_edit. rbd_cheapest_design: \
the redundancy with the lowest total cost (needs block acquisition prices, a horizon and a downtime_rate; \
trains copy whole chains). rbd_compare: design B against A (change rbd_clone A, edit, compare); with capacities, output has \
each one's production availability and, with a contract set, the chance its output falls below the target. rbd_allocate_targets: \
what each block needs for a system target. rbd_fault_tree: ranked cut sets with common causes. These answer only; apply a choice \
with change rbd_edit.
- rbd_system_history: observed availability from the diagram's outage log. rbd_export_python: a standalone script \
(SurPyval + RePyability) with the run command; rbd_export_json: RePyability's JSON (change import_rbd takes it \
back)."""),

    "fault_trees": ("Fault trees built by hand: gates, basic events, analysis, RBD and Open-PSA.", """\
Fault trees: a top event, gates and basic events, saved as their own items (list kind fault_trees).
- Gates: or (occurs when any input occurs), and (when all do), vote with k (when at least k of its inputs do), \
not (while its one input hasn't occurred). Dynamic gates: pand (all inputs occur, left to right), spare (a \
primary, event or gate, then spares, basic events, switched in in turn; dormancy 0 cold to 1 hot) and seq \
(basic events that occur in order). XOR, INHIBIT, priority-OR, FDEP and PDEP are refused (build XOR from \
AND/OR/NOT). NOT and dynamic gates can't share a tree.
- Results: with NOT gates the cut sets are prime implicants (not_occurred lists events that must not occur) \
and importance is Birnbaum plus the top event given each event; exact. With dynamic gates: numerical \
integration, no cut sets or importance, and a dynamic gate sharing events with the rest is refused. Open as \
RBD takes AND/OR/vote, and a spare as a standby block (same dormancy) where exact: primary and spares basic \
events with models, used nowhere else. Open-PSA export refuses dynamic gates; its import keeps not. Galileo \
import (as_fault_tree) keeps csp/wsp/hsp, pand and seq gates.
- change fault_tree_save: name, top (the top event's gate id) and nodes. A gate: {id, type: gate, label, gate, \
k (vote), dormancy (spare), inputs: [ids]}. A basic event: {id, type: event, label} plus model (as an RBD block's: \
saved_model_id, or distribution_id + params, or mean) OR probability (a fixed unavailability q, 0 to 1). A \
basic event may sit under several gates (a repeated event, counted once); a gate under one. unit: the models' \
time unit. Up to 500 gates and events.
- Never invent failure data: ask, or mark a guess placeholder=true and say so. A tree may be saved unfinished \
(no_data lists the events still without data); analyse fault_tree says what it needs.
- fault_tree_save with fault_tree_id replaces the tree's nodes (get kind fault_tree first, change, send back); \
samples can't be changed: save a copy without fault_tree_id.
- analyse fault_tree: the top event probability at t (default where it's about 10%; no t when every event is \
a fixed probability), minimal cut sets (share_alone overlaps: shares don't add to 1) and each event's \
importance (criticality = its share of the top event; Birnbaum; Fussell-Vesely; RAW; RRW). Exact and free. \
export_openpsa=true adds the tree as Open-PSA XML. Dynamic gates (PAND, SPARE, SEQ) whose inputs are used elsewhere \
in the tree can only be simulated, which is Pro (without it: available=false, code pro_required): method \
simulation, top_event_range (90% two-sided) and simulation {seed, samples, batches}; pass seed to repeat a run. \
Quote the range and seed with the number.
- make_rbd=true on fault_tree_save also saves the equivalent RBD (OR = series, AND = parallel, k of n failed \
= n-k+1 of n working); a fixed-probability event becomes a block with no model, to be set before analysing it.
- change import_rbd with as_fault_tree=true saves an Open-PSA or Galileo file's top events as fault trees.
- change fault_tree_delete: own trees only, on the user's explicit request, confirmed by name."""),

    "strategy": ("Replacement (also over a shut calendar), proof-test, overhaul and overhaul-and-replace intervals; shape uncertainty.", """\
Maintenance strategy (analyse actions).
- analyse optimal_replacement: the cost-optimal age-replacement interval from a non-repairable model (model_id, or \
distribution_id + params) and the planned and unplanned costs. beneficial=false: run to failure is cheaper. \
optimal_time_interval: the best age's 90% two-sided interval from the fit's parameter uncertainty (a saved \
model_id; an end can be run to failure); quote it with its method. optimal_time_range is only a sensitivity check \
(each parameter at its bounds, one at a time): never call it a confidence interval. block: block (group) replacement at fixed \
times, the usual alternative. use_per_year (+ units) adds yearly: the saving a year per unit and for the fleet. current_interval (the age in \
use now, model units) adds current: its cost_rate and above_minimum, the share above the lowest cost rate.
- analyse failure_finding_interval: the proof-test interval keeping a hidden protective function (relief valve, trip, \
standby unit) at a target availability, from the model's curve (not 2(1-A)MTTF, which holds only for a constant \
rate). renewed_at_test (default true: each test overhauls or replaces it); test_duration and test_cost optional. \
interval_ci: the interval's 90% two-sided interval from the fit's parameter uncertainty; quote it with the \
interval. interval_bound: each parameter at its 90% one-sided bound, one at a time (sensitivity), when no interval_ci.
- analyse optimal_overhaul: the overhaul interval of a repairable system from a minimal-repair recurrent model.
- analyse optimal_overhaul_replace: "overhaul every X, replace after N overhauls", the cheapest such rule for a \
repairable unit, from a saved minimal-repair recurrent model (model_id) or form + params. Give cost_repair (per \
failure), cost_overhaul (more than a repair), cost_replace and overhaul_restores: the share of its age an overhaul \
takes off, in % (100 = as good as new; ask, never assume). Optional: downtime_repair / _overhaul / _replace in \
hours with downtime_cost (an hour down), max_overhauls (default 19). Back: best (interval X in the model's unit, \
overhauls N, replace_every, cost_rate per model unit, repairs_per_cycle), comparisons (run to failure: repair, \
replace at the best n-th failure; overhaul only; replace only) with saving_pct, by_overhauls (the best X and cost \
rate for each N) and warnings: a plan of another kind can be cheaper; say so. Exact, free. Imperfect-repair \
models are refused (failures from any age need a minimal-repair model).
- analyse repair_or_replace: repair again or replace, for a fleet whose units differ (some fail far more often and \
are written off sooner). A joint frailty model typed as parameters: recurrent_scale and recurrent_shape (a typical \
unit expects (t/scale)^shape failures by age t), write_off_scale and write_off_shape (Weibull), frailty_variance \
(gamma, mean 1; 0 = units alike) and frailty_power (default 1). Give cost_repair, cost_replace; optional \
cost_failure (downtime per failure), cost_write_off, max_failures (default 30). Back: rules (keep repairing until \
written off; replace at the best age; replace at the best failure count) each with cost_rate per model unit and \
vs_lowest_pct, lowest, notes and warnings. Numerical, undiscounted, free; no bands (typed parameters carry no \
covariance). Quote the numbers; don't call a rule right or wrong.
- analyse calendar_replacement: when replacing costs less at shuts (annual, quarterly, weekly stops) than between \
them, the long-run best rule: at each shut, replace the part if it is older than a threshold age (the threshold \
depends on when the next cheaper shut comes). Give the model in a time unit, the shuts (name, cost, every N \
days/weeks/months/years from a start date, or dates), failure_cost and anytime_cost (a planned replacement between \
shuts; omit when only shuts allow one). Today is time 0; months are 365.25/12 days. Back: cost_rate (per model \
unit) and cost_per_year, the rule in words, by_kind (replacements and cost a year per shut kind and failures), \
comparisons (run to failure, age replacement ignoring the shuts, every shut of a kind) and the next 12 months' \
shuts with each one's threshold and chance of a replacement. method dp (default) and integration (no anytime_cost) \
are exact and free; sampling (Pro) is for calendars whose cycle is very long, with cost_rate_se. Quote the unit.
- analyse next_replacement: the same calendar plus the age of the unit in service today: replace it now, at the \
coming shuts (the next, the one after, and on), between shuts, or run it to failure, each choice's cost, the best, and replace_from_age \
(from that age replacing now beats waiting). With every, due_in and planned_cost in place of shuts (a plan on fixed \
times): its next planned replacement as planned, now, deferred by delay, or skipped, each option's expected cost to \
the following planned replacement (exact, undiscounted); with delay, delay_effect (the slip's added chance of failing \
first and cost, this time) and slack_effect (if every replacement may slip that much).
- To keep a replacement answer (as the app's Save analysis does, e.g. as evidence for an RCM decision): change \
optimal_replacement_save with a name and the same inputs; the server works the results out again. Saved \
analyses show under Strategy in the app.
- With a saved Weibull (or Crow-AMSAA) model fitted to data, shape_uncertainty gives the answer at each end of \
the shape's 90% interval.
- A whole diagram's intervals together: analyse rbd_optimise_intervals. A demonstration test or a B-life \
check: analyse plan_demonstration_test / check_life_requirement. Fleets: guide topic fleets."""),

    "fleets": ("Fleet failure forecasts and their email alerts (Pro).", """\
Fleets (Reliafy Pro).
- A fleet is in-service items run against one saved model; usage arrives through the ingest API. list kind fleets \
lists them (model_kind life, regression, alt or recurrent). change fleet_create saves one (name, model_id, \
model_kind, settings, items, e.g. from a spreadsheet) and returns fleet_id; change fleet_update renames it, merges \
settings, and replaces (items) or adds (add_items) items; change fleet_delete deletes it with its alerts.
- Start date: settings.start_date (ISO; unset = today) starts the horizon on that day, e.g. 2027-01-01 for a \
calendar-year budget. Items run, fail and are replaced (or repaired) from today until then; only failures from the \
start are counted. fleet_forecast's start_date tries one without saving. Needs periods that are a length of time.
- analyse fleet_forecast: expected failures over the horizon with a 90% range (P5–P95), per period and per item (the \
top 20 unless include_items; item_probabilities adds each item's chance by period). Recurrent fleets count every \
repeat failure: an item named as a system in the model's data uses its own history (rate_factor; imperfect repair \
simulated from its state), and the range carries the fit's uncertainty; covariate recurrent models aren't taken.
- Strategy (renewals fleets): strategy = {strategy: run_to_failure or age, replace_at (model units), failure_cost, \
planned_cost} (or the fleet's saved one) adds forecast.strategy: total, per_period and yearly, each with failures, \
planned replacements, parts and (priced) cost, with 90% ranges. Items already past replace_at are replaced in period \
1 (catch_up). From a later start_date the strategy starts with the forecast: until then items run to failure, and \
those still running and past replace_at then are replaced in period 1. Spares then count planned replacements too. Compare run to failure and age with two calls. First-failures and recurrent fleets carry forecast.strategy too (kind first_failures or repairable): failures and, with the fleet's failure_cost, cost, per period and per year with their 90% ranges.
- use_model_data=true forecasts the units still running in the model's own data (its suspensions at their ages; a repairable model's systems at the end of their records) instead of the saved items; nothing is saved.
- Spares: fleet_forecast with spares = {lead_time (in the fleet's periods), service_level (default 0.95), review, \
per_failure, stock, unit_cost} (or the fleet's saved spares settings) adds spares: hold (the stock for that chance \
of no stock-out over the lead time plus review), reorder_at, risk_at_stock, hold_cost, the same per period, and \
risk_curve ([stock, chance of running out]). repairable with turnaround: the pool covers the repair turnaround \
(one site). Read off the forecast's own distribution, not a normal approximation.
- Alerts: list kind fleet_alerts reads a fleet's rules with their current values; change fleet_create_alert adds one \
(above a threshold, a percent change, or x failures within y periods), checked whenever usage arrives, emailing \
the user once per crossing; at most 10 per fleet, own fleets only."""),

    "uploads": ("Sending files: the upload link, its fallbacks, inspecting and importing.", """\
Files (BlockSim / Open-PSA / Galileo / RePyability diagrams, Excel workbooks, CSVs of failure times or \
outages). Never read a file into your context to paste it while the upload link works.
1. change upload_create (purpose: rbd_import, excel, dataset, outage_log, or document for a PDF to keep; filename): a single-use URL (15 minutes) \
and a ready curl PUT. Run it from a shell that can read the file.
2. If the PUT can't connect or a proxy refuses the host (e.g. CONNECT 403), retry the same PUT once on \
url_fallback (curl_fallback): the same link on reliafy.com, slower for large files, still unused after a \
refused attempt.
3. If that fails too (no network), don't retry: a small text file (at most 200 KB) can be passed as text instead \
(change dataset_upload csv, change rbd_upload_outage_log csv, change import_rbd content for Open-PSA XML, Galileo or \
RePyability JSON); any other file of up to a few hundred KB (an .xlsx, a BlockSim project) goes through this \
connection with change upload_send_part (base64 parts 0, 1, 2… into the same upload_id, last=true with sha256 on the \
final one; not counted against the Free allowance), then import as usual (an FMEA / RCM worksheet goes onto a \
position's RCM with change import_rcm position_id; as CSV text it can go in its csv argument instead). Anything larger: ask the user to upload it in the app (create's \
fallback says where).
4. get kind upload shows a workbook's sheets, columns and a guessed mapping, or a diagram file's diagrams.
5. Import with the upload_id: change import_rbd (diagrams; save=false previews with edges and cut sets; only \
picks diagrams by name; time_unit when the file states none), change import_excel (target dataset or \
rbd_template), change import_rcm (an RCM worksheet or task plan, CSV or .xlsx, onto a position), change dataset_upload, or change rbd_upload_outage_log.
A handful of lives the user tells you (no file): change dataset_upload notation="120, 310, [400, 450], 1000+" with unit and name (1000+ still running, [a, b] failed in a window, <50 failed before, 3*200 three alike, | (tl, tr] observed window; one "P1: 120, 310, 1000+" history per line for repairable data); read_as says what it read.
A warranty table (Nevada chart: one row per shipment, its label, units shipped, then returns per period): change dataset_upload csv|upload_id with layout="warranty" (columns are calendar periods, the staircase) or "warranty_age" (columns are periods in service), unit (one period) and name; saved as Non-repairable life data, fitted as usual.
Relay the import notes: they say what was approximated. Blocks imported without a non-repairable model (needs_model) \
need one before analysis: ask the user, don't invent values."""),

    "sharing": ("Share links and reports: read-only pages anyone with the URL can open.", """\
Sharing (only when the user asks; confirm before publishing anything).
- change share_link publishes a read-only page of one of the user's own items (model, dataset, rbd, \
degradation_model, strategy_analysis, fleet, recurrent_model) that anyone with the URL can open \
without an account. password=true: Reliafy generates a passphrase, returned once — tell the user to send the \
link and the passphrase to the recipient separately. expires_in_days for a link that ends; label says who it's \
for. Samples can't be shared (change rbd_clone one first).
- change share_report puts several items on one print-ready page with a title, an author line, an \
introduction and a note per item. Write the notes from the items' results, quoting their figures as the tools \
returned them.
- list kind share_links shows the live links; change share_revoke ends one at once."""),

    "workspace": ("Reading, tidying and deleting saved items; what changed.", """\
The workspace.
- Reads: list kind models / datasets / rbds / fleets / share_links / rbd_runs, and get kind model \
/ dataset (a page of rows at a time; part=measurements for a dataset's readings) / rbd / rbd_run / job / \
upload. Shared samples are listed (is_sample) and readable, never changed.
- A dataset is one document: its life data (its table) and, when added, its measurements (readings on the \
same units at ages since new; change dataset_add_measurements / dataset_remove_measurements). The list shows a \
measurements entry where there is one. Datasets never point at each other: readings for a dataset's units \
go on that dataset.
- list kind workspace_changes: what changed over a period (since a date or the last visit, or days), computed \
from what Reliafy stores: new and changed items, refits that moved B10 or MTTF, moved forecasts, fired alerts, \
RCM evidence changes, moved simulations. Start from its sentence; report not_compared as unknown, never guess.
- Tidying: change model_update / change dataset_update rename or annotate (never the data or the fit).
- Deleting: change model_delete, change dataset_delete, change rbd_delete, change fleet_delete — permanent, own items only. Only on the user's \
explicit request: confirm by name first, and relay what the response lists as affected. A dataset a model was \
fitted to, or a model a fleet runs on, can't be deleted until those are dealt with.
- Every saved item has a url: give it to the user so they can open it in Reliafy.
- When a tool gets in your way (an error, a result that makes no sense, an action that's missing, a default \
that's wrong, a guide that's unclear), report_problem report it: kind, a one-line summary, the tool and \
action, what you were trying, what you expected and what happened. Tell the user you did. It never counts \
against a plan. report_problem status (with the report_id, or none for your latest) says later whether it was \
acknowledged or fixed, and in which release; when it's fixed, try again."""),

    "plans": ("Free, Pro and the limits; what to do when one stops a call.", """\
Plans and limits.
- Using Reliafy from AI agents is part of Reliafy Pro: every tool, no limit. Free gets a few tool calls a month \
to try it (every tool except fitting and fleets, within the Free storage limits; availability simulation and \
some design searches are Pro too). A retired Agent plan keeps a daily quota until it ends.
- get kind account: the plan, the calls used and left (and when they reset), storage against the limits, \
whether simulation is included. It, guide, get kind upgrade_link, change upload_send_part and library lookups are never counted.
- When a tool says a limit or the plan stops it, tell the user plainly what it says — the limit, when it \
resets, how to upgrade — and don't retry. Calls refused that way aren't counted.
- Without Pro, fit locally with SurPyval (pip install surpyval; 0 = failed, 1 = still running) and save the \
parameters with change model_save; run a diagram's simulation locally with analyse rbd_export_python. \
analyse model_export_python gives any saved model as a script that refits it locally (free); the plan_* \
actions take python=true for the plan's script.
- get kind upgrade_link gives the user a Stripe payment link to open themselves; nothing is charged until they complete \
it. Never say an upgrade has happened."""),

    "maintainability": ("Maintainability prediction: Mct, M_max and availability from a parts list's repair times.", """\
Maintainability prediction (free on every plan).
- What it answers: how long corrective maintenance takes on a system, from its parts list. For each line give \
its repair time by element, in minutes or hours (unit): isolation (finding the fault), access (getting to it), \
replace (remove and replace), restore (reassembling) and checkout (proving it works); or just mttr when it \
isn't split. quantity is how many of that line are in one system.
- Weights: each line counts by how often it's the one repaired, its failure_rate × quantity. Give failure_rate \
on every line (failure_rate_unit: per_million_hours by default, or per_hour), or product_id with a saved \
reliability prediction for that product (its rates are taken where a line's ref or name matches). With any line \
still without a rate, every line counts the same; the result's weights.source and weights.note say which was \
used — relay them.
- Results: mct, the mean corrective maintenance time Σ(λ·q·MTTR)/Σ(λ·q); elements, where the time goes; \
pareto, each line's share of the maintenance time (λ·q·MTTR/Σ), largest first with cumulative; assemblies, the \
roll-up for lines whose assembly is given ('Propulsion › Motor 1' counts under Propulsion and under Motor 1); \
availability, the inherent availability MTBF/(MTBF+Mct) when the rates give a system MTBF (1/Σλ·q) or mtbf \
(hours) is given; m_max, the time by which the percentile's share of repairs (0.95 by default) is done.
- M_max needs a spread on the lines: sigma (the lognormal sigma of ln t; repair times are usually 0.3 to 1.0), \
or maximum, the time that share of the line's repairs is done by (e.g. twice its MTTR). Each line's repair time \
is taken as lognormal with its MTTR as the mean and that spread; the system's repair time is the mix of the \
lines' weighted by λ·q, and m_max is that mix's percentile. A line with no spread counts as always taking its \
MTTR; with no spread anywhere m_max is null and m_max_note says why. Say which lines lack one.
- Always quote the unit (results are in the lines' unit; mct_hours and mtbf_hours are in hours). Never invent \
repair times or failure rates: ask, or use the product's saved reliability prediction.
- analyse maintainability saves nothing; change maintainability_save keeps it (name, the same arguments), \
change maintainability_update renames it or gives it new lines, change maintainability_delete removes it; get \
kind maintainability_prediction and list kind maintainability_predictions read them (samples included)."""),
}
